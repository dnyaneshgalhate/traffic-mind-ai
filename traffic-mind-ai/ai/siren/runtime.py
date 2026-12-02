"""Real-time siren detection: audio sources, windowing, smoothing, temporal confirmation, cooldown."""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Dict, List, Optional

import numpy as np

from backend.app.config import SirenConfig

from . import features as F


class ConfirmationFilter:
    """EMA smoothing + N consecutive windows above threshold + cooldown.
    A single noisy window can never trigger an emergency."""

    def __init__(self, threshold: float, alpha: float, confirm_windows: int, cooldown_s: float) -> None:
        self.threshold, self.alpha = threshold, alpha
        self.confirm_windows, self.cooldown_s = confirm_windows, cooldown_s
        self.smoothed: Optional[float] = None
        self.streak = 0
        self.cooldown_until = -1e9

    def reset(self) -> None:
        self.smoothed, self.streak = None, 0

    def update(self, prob: float, t: float) -> dict:
        self.smoothed = prob if self.smoothed is None else self.alpha * prob + (1 - self.alpha) * self.smoothed
        in_cd = t < self.cooldown_until
        confirmed = False
        if self.smoothed >= self.threshold:
            self.streak += 1
        else:
            self.streak = 0
        if self.streak >= self.confirm_windows and not in_cd:
            confirmed = True
            self.cooldown_until = t + self.cooldown_s
            self.streak = 0
        return {"smoothed": self.smoothed, "streak": self.streak, "confirmed": confirmed, "cooldown": in_cd}


class RingBuffer:
    def __init__(self, n: int) -> None:
        self.buf = np.zeros(n, np.float32)
        self.n = n
        self.filled = 0
        self.lock = threading.Lock()

    def push(self, x: np.ndarray) -> None:
        with self.lock:
            x = x[-self.n:]
            self.buf = np.roll(self.buf, -len(x))
            self.buf[-len(x):] = x
            self.filled = min(self.n, self.filled + len(x))

    def latest(self, n: int) -> Optional[np.ndarray]:
        with self.lock:
            if self.filled < n:
                return None
            return self.buf[-n:].copy()


def list_microphones() -> dict:
    try:
        import sounddevice as sd
    except Exception as exc:
        return {"available": False, "devices": [],
                "error": f"sounddevice/PortAudio unavailable: {exc}"}
    try:
        devs = []
        default_in = sd.default.device[0] if sd.default.device else None
        for i, d in enumerate(sd.query_devices()):
            if d.get("max_input_channels", 0) > 0:
                devs.append({"index": i, "name": d["name"], "channels": d["max_input_channels"],
                             "default_sr": int(d["default_samplerate"]), "default": i == default_in})
        return {"available": True, "devices": devs, "error": None if devs else "No input devices found"}
    except Exception as exc:
        return {"available": False, "devices": [], "error": str(exc)}


class SirenRuntime:
    def __init__(self, cfg: SirenConfig, classifier=None, model_status: Optional[dict] = None,
                 on_result: Optional[Callable[[dict], None]] = None,
                 on_confirmed: Optional[Callable[[dict], None]] = None) -> None:
        self.cfg = cfg
        self.classifier = classifier
        self.model_status = model_status or {"loaded": False, "message": "no model"}
        self.on_result, self.on_confirmed = on_result, on_confirmed
        self.filter = ConfirmationFilter(cfg.threshold, cfg.ema_alpha, cfg.confirm_windows, cfg.cooldown_s)
        self.ring = RingBuffer(int(F.SR * 10))
        self._stop = threading.Event()
        self._threads: List[threading.Thread] = []
        self._stream = None
        self.running = False
        self.error: Optional[str] = None
        self.source_desc: Optional[str] = None
        self.last: Dict = {}
        self.history: deque = deque(maxlen=300)   # (t, prob)
        self.events: deque = deque(maxlen=100)
        self.inference_ms: Optional[float] = None
        self._file_done = False

    def set_classifier(self, clf, status: dict) -> None:
        self.classifier, self.model_status = clf, status

    def apply_config(self, cfg: SirenConfig) -> None:
        self.cfg = cfg
        self.filter = ConfirmationFilter(cfg.threshold, cfg.ema_alpha, cfg.confirm_windows, cfg.cooldown_s)

    # ------------------------------------------------------------ sources
    def start_microphone(self, device: Optional[int] = None) -> None:
        self.stop()
        try:
            import sounddevice as sd
        except Exception as exc:
            self.error = f"Microphone capture unavailable (sounddevice/PortAudio): {exc}"
            return
        self.error = None
        try:
            def cb(indata, frames, time_info, status):
                self.ring.push(indata[:, 0].astype(np.float32).copy())
            self._stream = sd.InputStream(samplerate=F.SR, channels=1, dtype="float32", device=device,
                                          blocksize=1024, callback=cb)
            self._stream.start()
        except Exception as exc:
            self.error = (f"Cannot open microphone: {exc}. Check that it is connected, not used by another "
                          f"app, and that microphone permission is granted.")
            self._stream = None
            return
        self.source_desc = f"microphone {device if device is not None else 'default'}"
        self._start_loop()

    def start_file(self, path: str, loop: bool = False) -> None:
        self.stop()
        try:
            y = F.load_audio(path)
        except Exception as exc:
            self.error = f"Cannot read audio file: {exc}"
            return
        self.error = None
        self.source_desc = f"file {path.split('/')[-1].split(chr(92))[-1]}"
        self._file_done = False
        t = threading.Thread(target=self._feed_file, args=(y, loop), name="tm-audio-file", daemon=True)
        self._threads.append(t)
        t.start()
        self._start_loop()

    def _feed_file(self, y: np.ndarray, loop: bool) -> None:
        chunk = 1024
        pos = 0
        t0 = time.monotonic()
        sent = 0
        while not self._stop.is_set():
            target = int((time.monotonic() - t0) * F.SR)
            while sent < target and not self._stop.is_set():
                piece = y[pos:pos + chunk]
                if len(piece) == 0:
                    if loop:
                        pos = 0
                        continue
                    self._file_done = True
                    return
                self.ring.push(piece)
                pos += len(piece)
                sent += len(piece)
            time.sleep(0.01)

    def _start_loop(self) -> None:
        self._stop.clear()
        self.filter.reset()
        self.running = True
        t = threading.Thread(target=self._loop, name="tm-audio", daemon=True)
        self._threads.append(t)
        t.start()

    def stop(self) -> None:
        self._stop.set()
        if self._stream is not None:
            try:
                self._stream.stop(); self._stream.close()
            except Exception:
                pass
            self._stream = None
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout=2)
        self._threads = []
        self.running = False
        self.ring = RingBuffer(int(F.SR * 10))

    # ------------------------------------------------------------ processing
    def process_window(self, y: np.ndarray, t: float) -> dict:
        """Compute visualisation data and (if a model is loaded) the siren probability."""
        n = int(F.WINDOW_S * F.SR)
        y = F.fix_length(y, n)
        mel = F.logmel(y)
        mf = F.mfcc(y[-F.SR // 2:], F.SR, 13).mean(axis=1)
        step = max(1, len(y) // 240)
        seg = y[: (len(y) // step) * step].reshape(-1, step)
        wave = {"min": seg.min(axis=1).round(3).tolist(), "max": seg.max(axis=1).round(3).tolist()}
        prob = None
        smoothed = None
        info = {"smoothed": None, "streak": 0, "confirmed": False, "cooldown": False}
        if self.classifier is not None:
            t0 = time.perf_counter()
            prob = float(self.classifier.predict_window(y))
            self.inference_ms = (time.perf_counter() - t0) * 1000.0
            info = self.filter.update(prob, t)
            smoothed = info["smoothed"]
            self.history.append((round(t, 2), round(prob, 3)))
        res = {
            "t": t, "rms": float(np.sqrt(np.mean(y[-F.SR // 2:] ** 2))),
            "wave": wave, "mel_new": mel[:, -max(1, min(mel.shape[1], int(round(self.cfg.hop_s * F.SR / F.HOP)))):][:, ::2].round(2).T.tolist(),
            "mfcc": mf.round(2).tolist(),
            "siren_prob": None if prob is None else round(prob, 4),
            "noise_prob": None if prob is None else round(1 - prob, 4),
            "smoothed": None if smoothed is None else round(smoothed, 4),
            "streak": info["streak"], "need": self.cfg.confirm_windows, "cooldown": info["cooldown"],
            "confirmed": info["confirmed"], "model_loaded": self.classifier is not None,
            "inference_ms": None if self.inference_ms is None else round(self.inference_ms, 1),
        }
        if info["confirmed"]:
            ev = {"t": t, "confidence": res["smoothed"], "wall": time.time()}
            self.events.appendleft(ev)
            if self.on_confirmed:
                self.on_confirmed(ev)
        self.last = res
        if self.on_result:
            self.on_result(res)
        return res

    def _loop(self) -> None:
        n = int(F.WINDOW_S * F.SR)
        t0 = time.monotonic()
        next_t = t0
        while not self._stop.is_set():
            now = time.monotonic()
            if now < next_t:
                time.sleep(min(0.05, next_t - now))
                continue
            next_t += self.cfg.hop_s
            y = self.ring.latest(n)
            if y is None:
                continue
            try:
                self.process_window(y, now - t0)
            except Exception as exc:
                self.error = f"audio processing error: {exc}"
            if self._file_done and self.ring.latest(n) is not None and now - t0 > 0 and self._stop.is_set():
                break
        self.running = False

    def status(self) -> dict:
        return {"running": self.running, "source": self.source_desc, "error": self.error,
                "model": self.model_status, "config": self.cfg.model_dump(),
                "last": self.last, "events": list(self.events)[:20], "file_done": self._file_done,
                "history": list(self.history)[-120:]}
