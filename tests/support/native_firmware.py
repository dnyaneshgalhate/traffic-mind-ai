"""Transport that connects the REAL host SerialLink to the REAL firmware core
(firmware/TrafficMindFirmware/tm_core.h compiled natively). Device time follows wall-clock
unless `freeze=True`, in which case tests advance it explicitly with advance()."""
from __future__ import annotations

import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "firmware" / "native" / "tm_native.cpp"
BIN = Path("/tmp") / "tm_native_test_bin"


def build() -> Optional[Path]:
    gxx = shutil.which("g++") or shutil.which("c++")
    if not gxx:
        return None
    hdr = ROOT / "firmware" / "TrafficMindFirmware" / "tm_core.h"
    if BIN.exists() and BIN.stat().st_mtime > max(SRC.stat().st_mtime, hdr.stat().st_mtime):
        return BIN
    r = subprocess.run([gxx, "-std=c++11", "-Wall", "-Wextra", "-O1", "-o", str(BIN), str(SRC)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr)
    return BIN


class NativeFirmwareTransport:
    def __init__(self, binary: Path, freeze: bool = False, speed: float = 1.0) -> None:
        self._p = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   text=True, bufsize=1)
        self._q: "queue.Queue[str]" = queue.Queue()
        self._lock = threading.Lock()
        self.freeze, self.speed = freeze, speed
        self._clock_ms = 0.0
        self._last = time.monotonic()
        self.cut = False         # simulate unplugged cable: drop everything both ways
        self.mute_replies = False
        self._pins_waiters: "queue.Queue[str]" = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        for line in self._p.stdout:  # type: ignore[union-attr]
            line = line.strip()
            if line.startswith("#PINS"):
                self._pins_waiters.put(line)
            elif not self.cut and not self.mute_replies:
                self._q.put(line)

    def _send(self, s: str) -> None:
        try:
            self._p.stdin.write(s + "\n")  # type: ignore[union-attr]
            self._p.stdin.flush()  # type: ignore[union-attr]
        except (BrokenPipeError, ValueError):
            pass

    def _sync_clock(self) -> None:
        if self.freeze:
            return
        now = time.monotonic()
        self._clock_ms += (now - self._last) * 1000.0 * self.speed
        self._last = now
        with self._lock:
            self._send(f"!T {int(self._clock_ms)}")

    def advance(self, ms: int) -> None:
        self._clock_ms += ms
        self._send(f"!T {int(self._clock_ms)}")
        time.sleep(0.05)

    def pins(self) -> tuple[str, str]:
        self._send("!PINS")
        line = self._pins_waiters.get(timeout=2)
        _, st, mode = line.split()
        return st, mode

    def reboot(self) -> None:
        self._send("!BOOT")

    def config(self, timeout_ms: int, amber_ms: int, allred_ms: int) -> None:
        self._send(f"!CFG {timeout_ms} {amber_ms} {allred_ms}")

    # ---- Transport protocol
    def read_line(self, timeout: float) -> Optional[bytes]:
        self._sync_clock()
        try:
            return self._q.get(timeout=timeout).encode()
        except queue.Empty:
            return None

    def write(self, data: bytes) -> None:
        if self.cut:
            raise OSError("cable unplugged")
        self._send(data.decode().strip())

    def close(self) -> None:
        try:
            self._p.stdin.close()  # type: ignore[union-attr]
            self._p.terminate()
        except Exception:
            pass
