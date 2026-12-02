"""Host side of the TM1 serial protocol.

* Every SET is queued in FIFO order (a state is never skipped) and sent only after the previous
  command was acknowledged. A command is never assumed to have succeeded without an ACK.
* `physical_state` reflects what the DEVICE reported (ACK/heartbeat), not what we asked for.
* Disconnects are detected by heartbeat/ACK silence; the link reconnects automatically and
  re-synchronises (device always restarts in SAFE all-red).
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Deque, Optional, Protocol

from .protocol import Frame, ProtocolError, encode_frame, parse_frame
from .signals import APPROACHES, SignalState, encode

EventCb = Callable[[str, str, str, dict], None]  # type, message, severity, data


class Transport(Protocol):
    def read_line(self, timeout: float) -> Optional[bytes]: ...
    def write(self, data: bytes) -> None: ...
    def close(self) -> None: ...


class PySerialTransport:
    def __init__(self, port: str, baud: int = 115200) -> None:
        import serial  # type: ignore
        self._s = serial.Serial(port, baud, timeout=0.05, write_timeout=1.0)
        self._buf = bytearray()

    def read_line(self, timeout: float) -> Optional[bytes]:
        deadline = time.monotonic() + timeout
        while True:
            chunk = self._s.read(64)
            if chunk:
                self._buf.extend(chunk)
            if b"\n" in self._buf:
                line, _, rest = bytes(self._buf).partition(b"\n")
                self._buf = bytearray(rest)
                return line
            if time.monotonic() >= deadline:
                return None

    def write(self, data: bytes) -> None:
        self._s.write(data)
        self._s.flush()

    def close(self) -> None:
        try:
            self._s.close()
        except Exception:
            pass


def list_serial_ports() -> list[dict]:
    try:
        from serial.tools import list_ports  # type: ignore
    except Exception:
        return []
    out = []
    for p in list_ports.comports():
        arduino_like = (p.vid in (0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4)) or "arduino" in (p.description or "").lower()
        out.append({"port": p.device, "description": p.description, "hwid": p.hwid, "arduino_like": bool(arduino_like)})
    return out


class SerialLink:
    RETRYABLE = {"ALLRED_PENDING", "AMBER_PENDING"}

    def __init__(self, transport_factory: Callable[[], Transport], on_event: Optional[EventCb] = None,
                 hb_timeout: float = 2.5, ack_timeout: float = 0.6, ping_interval: float = 0.5,
                 reconnect_interval: float = 2.0, max_queue: int = 32) -> None:
        self._factory = transport_factory
        self._on_event = on_event or (lambda *a: None)
        self.hb_timeout, self.ack_timeout = hb_timeout, ack_timeout
        self.ping_interval, self.reconnect_interval = ping_interval, reconnect_interval
        self.max_queue = max_queue
        self._lock = threading.RLock()
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._t: Optional[Transport] = None
        self._seq = 0
        self._queue: Deque[SignalState] = deque()
        self._pending: Optional[dict] = None   # {seq, cmd, args, sent, tries, state}
        self._ctrl_pending: Optional[dict] = None  # ESTOP / RESET / CFG awaiting ACK
        self._last_ping = 0.0
        self._last_attempt = 0.0
        self._retry_at = 0.0
        # status
        self.connected = False
        self.error: Optional[str] = "not started"
        self.fw_version: Optional[str] = None
        self.device_mode: Optional[str] = None
        self.device_state: Optional[str] = None
        self.last_rx = 0.0
        self.last_ack_at: Optional[float] = None
        self.desired: Optional[str] = None
        self.last_nak: Optional[dict] = None
        self.stats = {"acks": 0, "naks": 0, "bad_frames": 0, "ack_timeouts": 0, "reconnects": 0, "tx": 0, "rx": 0}
        self._estop_wanted = False
        self.needs_resync = False
        self.log: Deque[dict] = deque(maxlen=150)   # recent frames for the Hardware diagnostics view
        self.rtt_ms: Optional[float] = None
        self._engine_state_getter: Optional[Callable[[], SignalState]] = None

    # ----------------------------------------------------------------- lifecycle
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="tm-serial", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._close_transport()

    def set_state_getter(self, fn: Callable[[], SignalState]) -> None:
        self._engine_state_getter = fn

    def _event(self, type_: str, msg: str, sev: str = "info", **data) -> None:
        try:
            self._on_event(type_, msg, sev, data)
        except Exception:
            pass

    def _close_transport(self) -> None:
        with self._lock:
            if self._t is not None:
                self._t.close()
            self._t = None

    # ----------------------------------------------------------------- public API
    def enqueue_state(self, state: SignalState) -> None:
        with self._lock:
            self.desired = encode(state)
            if len(self._queue) >= self.max_queue:
                self._event("hardware", "Serial command queue overflow; waiting for device to catch up", "error")
                self.needs_resync = True
                self._queue.clear()
            self._queue.append(dict(state))

    def estop(self) -> None:
        with self._lock:
            self._queue.clear()
            self._pending = None
            self._estop_wanted = True
            self._send_ctrl("ESTOP")

    def reset_estop(self) -> None:
        with self._lock:
            self._estop_wanted = False
            self._queue.clear()
            self._pending = None
            self._send_ctrl("RESET")
            self.needs_resync = True

    def recent_log(self) -> list:
        with self._lock:
            return list(self.log)

    def configure(self, timeout_ms: int, min_amber_ms: int, min_allred_ms: int) -> None:
        with self._lock:
            self._send_ctrl("CFG", timeout_ms, min_amber_ms, min_allred_ms)

    def status(self) -> dict:
        with self._lock:
            now = time.monotonic()
            in_sync = bool(self.connected and self.device_state is not None and self.desired is not None
                           and self.device_state == self.desired and not self._queue and self._pending is None)
            return {
                "kind": "arduino",
                "connected": self.connected,
                "error": self.error,
                "fw_version": self.fw_version,
                "device_mode": self.device_mode,
                "physical_state": self.device_state if self.connected else None,
                "commanded_state": self.desired,
                "in_sync": in_sync,
                "queue_depth": len(self._queue),
                "last_rx_age_s": None if not self.last_rx else round(now - self.last_rx, 2),
                "last_ack_age_s": None if self.last_ack_at is None else round(now - self.last_ack_at, 2),
                "last_nak": self.last_nak,
                "stats": dict(self.stats),
                "rtt_ms": self.rtt_ms,
            }

    # ----------------------------------------------------------------- internals
    def _next_seq(self) -> int:
        self._seq = self._seq % 65000 + 1
        return self._seq

    def _write(self, seq: int, cmd: str, *args) -> bool:
        if self._t is None:
            return False
        try:
            data = encode_frame(seq, cmd, *args)
            self._t.write(data)
            self.stats["tx"] += 1
            self.log.append({"dir": "tx", "t": round(time.time(), 3), "line": data.decode().strip()})
            return True
        except Exception as exc:  # serial write failure == disconnect
            self._mark_disconnected(f"write failed: {exc}")
            return False

    def _send_ctrl(self, cmd: str, *args) -> None:
        seq = self._next_seq()
        self._ctrl_pending = {"seq": seq, "cmd": cmd, "args": args, "sent": time.monotonic(), "tries": 1}
        self._write(seq, cmd, *args)

    def _mark_disconnected(self, why: str) -> None:
        with self._lock:
            was = self.connected
            self.connected = False
            self.error = why
            self._pending = None
            self._ctrl_pending = None
            self.device_state = None
            self.device_mode = None
            self._close_transport()
            self._last_attempt = time.monotonic()
        if was:
            self._event("hardware_disconnected", f"Arduino disconnected: {why}", "error")

    def _open(self) -> None:
        now = time.monotonic()
        if now - self._last_attempt < self.reconnect_interval:
            return
        self._last_attempt = now
        try:
            t = self._factory()
        except Exception as exc:
            with self._lock:
                self.error = f"cannot open port: {exc}"
            return
        with self._lock:
            self._t = t
            self.error = "waiting for device"
            self.last_rx = now
            self._last_ping = 0.0
            self._queue.clear()
            self._pending = None
            self.needs_resync = True
            self._connect_started = now

    def _run(self) -> None:
        while not self._stop.is_set():
            if self._t is None:
                self._open()
                if self._t is None:
                    time.sleep(0.1)
                    continue
            try:
                line = self._t.read_line(0.05)
            except Exception as exc:
                self._mark_disconnected(f"read failed: {exc}")
                continue
            now = time.monotonic()
            if line:
                self._handle_line(line, now)
            self._service(now)

    def _handle_line(self, line: bytes, now: float) -> None:
        self.log.append({"dir": "rx", "t": round(time.time(), 3), "line": line.decode(errors="replace").strip()})
        try:
            fr = parse_frame(line)
        except ProtocolError:
            self.stats["bad_frames"] += 1
            return
        with self._lock:
            self.stats["rx"] += 1
            self.last_rx = now
            t = fr.type
            if t == "HELLO":
                self.fw_version = fr.args[0] if fr.args else None
                self.device_mode = fr.args[2] if len(fr.args) > 2 else None
                self.device_state = "RRRR"
                if not self.connected:
                    self._mark_connected()
                self.needs_resync = True
            elif t == "HB":
                if len(fr.args) >= 2:
                    self.device_state, self.device_mode = fr.args[0], fr.args[1]
                if not self.connected:
                    self._mark_connected()
            elif t in ("ACK", "NAK"):
                self._handle_reply(fr, now)

    def _mark_connected(self) -> None:
        self.connected = True
        self.error = None
        self.stats["reconnects"] += 1
        self._event("hardware_connected", f"Arduino connected (firmware {self.fw_version or '?'})", "info")

    def _handle_reply(self, fr: Frame, now: float) -> None:
        cmd = fr.args[0] if fr.args else ""
        pend = None
        for slot in ("_pending", "_ctrl_pending"):
            p = getattr(self, slot)
            if p and p["seq"] == fr.seq:
                pend = p
                setattr(self, slot, None)
                break
        if pend is None:
            return  # stale / unsolicited
        if not self.connected:
            self._mark_connected()
        if fr.type == "ACK":
            if cmd == "PING":
                self.rtt_ms = round((now - pend["sent"]) * 1000.0, 1)
            self.stats["acks"] += 1
            self.last_ack_at = now
            if len(fr.args) >= 3:
                self.device_state, self.device_mode = fr.args[1], fr.args[2]
        else:
            self.stats["naks"] += 1
            reason = fr.args[1] if len(fr.args) > 1 else "?"
            self.last_nak = {"cmd": cmd, "reason": reason, "age": 0}
            if cmd == "SET" and reason in self.RETRYABLE and pend["tries"] < 8:
                self._queue.appendleft(pend["state"])
                self._retry_at = now + 0.25
            else:
                sev = "error" if cmd == "SET" else "warning"
                self._event("hardware_nak", f"Arduino rejected {cmd}: {reason}", sev, cmd=cmd, reason=reason)
                if cmd == "SET":
                    self._queue.clear()
                    self.needs_resync = True

    def _service(self, now: float) -> None:
        with self._lock:
            if self._t is None:
                return
            # disconnect detection
            if now - self.last_rx > self.hb_timeout:
                self._mark_disconnected("no heartbeat/ACK from device")
                return
            # ack timeouts
            for slot in ("_pending", "_ctrl_pending"):
                p = getattr(self, slot)
                if p and now - p["sent"] > self.ack_timeout:
                    self.stats["ack_timeouts"] += 1
                    if p["tries"] >= 3:
                        setattr(self, slot, None)
                        self._event("hardware_timeout", f"No ACK for {p['cmd']} after 3 attempts", "error")
                        if slot == "_pending":
                            self._queue.clear()
                            self.needs_resync = True
                    else:
                        p["tries"] += 1
                        p["sent"] = now
                        self._write(p["seq"], p["cmd"], *p["args"])
            # keep-alive
            if now - self._last_ping >= self.ping_interval and self._ctrl_pending is None and self._pending is None:
                self._last_ping = now
                seq = self._next_seq()
                self._ctrl_pending = {"seq": seq, "cmd": "PING", "args": (), "sent": now, "tries": 2}
                self._write(seq, "PING")
            # resync after (re)connect / NAK: send the engine's current state, with amber shown as red
            if self.needs_resync and self.connected and not self._estop_wanted and self._engine_state_getter:
                cur = self._engine_state_getter()
                safe = {a: ("R" if cur[a] == "A" else cur[a]) for a in APPROACHES}
                self._queue.clear()
                self._queue.append(safe)
                self.needs_resync = False
                self.desired = encode(safe)
            # next SET
            if self._pending is None and self._queue and now >= self._retry_at and self.connected and not self._estop_wanted:
                st = self._queue.popleft()
                seq = self._next_seq()
                self._pending = {"seq": seq, "cmd": "SET", "args": (encode(st),), "sent": now, "tries": 1, "state": st}
                self._write(seq, "SET", encode(st))
