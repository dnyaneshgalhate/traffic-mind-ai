"""Application runtime: owns the engine, simulation, outputs, vision/audio pipelines and the WS hub.

Everything that mutates the control engine runs on the asyncio loop thread; worker threads (audio,
serial, vision) hand work over with loop.call_soon_threadsafe, so the engine needs no locks.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from typing import Any, Dict, List, Optional, Set

from ai.siren import classifier as siren_classifier
from ai.siren.runtime import SirenRuntime
from ai.vehicle.pipeline import VisionPipeline
from simulation.engine import SCENARIOS, TrafficSim

from .config import MODELS_DIR, Settings, load_settings, save_settings
from .controller import ControlEngine, Stage
from .demand import empty_demands
from .hal import ArduinoOutput, CombinedOutput, SignalOutput, VirtualOutput
from .signals import APPROACHES
from .storage import CloudSync, Storage

log = logging.getLogger("trafficmind")
TICK = 0.05


class Hub:
    """WebSocket fan-out; broadcast() is safe to call from any thread."""

    def __init__(self) -> None:
        self.clients: Set[Any] = set()
        self.loop: Optional[asyncio.AbstractEventLoop] = None

    def broadcast(self, msg: dict) -> None:
        if self.loop is None or not self.clients:
            return
        data = json.dumps(msg, default=str)
        self.loop.call_soon_threadsafe(self._fanout, data)

    def _fanout(self, data: str) -> None:
        for ws in list(self.clients):
            asyncio.ensure_future(self._send(ws, data))

    async def _send(self, ws, data: str) -> None:
        try:
            await asyncio.wait_for(ws.send_text(data), timeout=1.0)
        except Exception:
            self.clients.discard(ws)


class Runtime:
    def __init__(self, settings: Optional[Settings] = None, storage: Optional[Storage] = None,
                 autostart_hardware: bool = True) -> None:
        self.settings = settings or load_settings()
        cloud = CloudSync(self.settings.supabase_url, self.settings.supabase_service_key)
        self.storage = storage or Storage(cloud=cloud)
        self.storage.cloud.start()
        self.hub = Hub()
        self.started = time.time()
        self.engine = ControlEngine(self.settings.control, emit=self._on_engine_event,
                                    origin="simulated" if self.settings.input_source == "simulation" else "real")
        self.sim = TrafficSim(self.settings.scenario)
        self.sim_paused = False
        self.output: SignalOutput = VirtualOutput()
        self.virtual = VirtualOutput()
        self._last_applied_seq = -1
        self._grace_end: Optional[float] = None
        self._budget = 0.0
        self.series: deque = deque(maxlen=1800)
        self._last_sample = 0.0
        self._sim_summary: dict = {}
        self._tick_count = 0
        self.tick_stats = {"hz": 0.0, "max_lag_ms": 0.0, "last_lag_ms": 0.0}
        self._task: Optional[asyncio.Task] = None
        self._stop = False
        self.demo: Dict[str, Any] = {"running": False, "step": 0, "total": 0, "caption": "", "log": []}
        self._demo_task: Optional[asyncio.Task] = None
        self._saved_before_demo: Optional[dict] = None
        # vision / audio
        self.vision = VisionPipeline(self.settings.vision)
        clf, status = siren_classifier.load_best(MODELS_DIR)
        self.siren = SirenRuntime(self.settings.siren, clf, status, on_result=self._on_audio_result,
                                  on_confirmed=self._on_siren_confirmed)
        self.audio_events: deque = deque(maxlen=100)
        self.autostart_hardware = autostart_hardware
        self.engine_log: deque = deque(maxlen=400)

    # ------------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        self.hub.loop = loop
        self._loop = loop
        self._apply_output_mode(initial=True)
        self._task = asyncio.create_task(self._control_loop(), name="control-loop")
        self.storage.add_event("system", "Traffic Mind AI started", "info", "system")

    async def stop(self) -> None:
        self._stop = True
        if self._task:
            self._task.cancel()
        if self._demo_task:
            self._demo_task.cancel()
        self.vision.stop()
        self.siren.stop()
        if hasattr(self.output, "stop"):
            self.output.stop()
        self.storage.add_event("system", "Traffic Mind AI stopped", "info", "system")
        self.storage.close()

    # ------------------------------------------------------------------ events
    def _on_engine_event(self, e: dict) -> None:
        self.storage.add_event(e["type"], e["message"], e["severity"], e["origin"], e["t"], e.get("data"))
        self.engine_log.appendleft(e)
        self.hub.broadcast({"type": "event", "event": {**e, "ts": time.time()}})
        if e["type"] in ("emergency_recovered", "emergency_cancelled"):
            rec = (e.get("data") or {}).get("event")
            if rec:
                self.storage.add_emergency(rec)

    def _hw_event(self, type_: str, message: str, severity: str, data: dict) -> None:
        self.storage.add_event(type_, message, severity, "hardware", self.engine.t, data)
        self.hub.broadcast({"type": "event", "event": {"t": self.engine.t, "type": type_, "message": message,
                                                      "severity": severity, "origin": "hardware", "data": data,
                                                      "ts": time.time()}})

    def _on_audio_result(self, res: dict) -> None:
        self.hub.broadcast({"type": "audio", "audio": res})

    def _on_siren_confirmed(self, ev: dict) -> None:
        def go() -> None:
            self.storage.add_event("siren_confirmed", f"Siren confirmed by temporal filter (smoothed {ev['confidence']:.2f})",
                                   "warning", "real", self.engine.t, ev)
            self.engine.origin = "real"
            r = self.engine.trigger_emergency("real", ev["confidence"], None, None)
            if not r.get("ok"):
                self.storage.add_event("emergency_not_started", f"Siren confirmed but not acted on: {r.get('error')}",
                                       "warning", "real", self.engine.t, {})
        self._loop.call_soon_threadsafe(go)

    # ------------------------------------------------------------------ outputs
    def _apply_output_mode(self, initial: bool = False) -> dict:
        s = self.settings
        old = self.output
        try:
            if hasattr(old, "stop"):
                old.stop()
        except Exception:
            pass
        outs: List[SignalOutput] = []
        self.virtual = VirtualOutput()
        warning = None
        if s.output_mode in ("virtual", "both"):
            outs.append(self.virtual)
        if s.output_mode in ("arduino", "both"):
            if s.serial_port:
                ard = ArduinoOutput.from_port(s.serial_port, s.serial_baud, self._hw_event)
                ard.link.set_state_getter(lambda: dict(self.engine.signals))
                outs.append(ard)
            else:
                warning = "Arduino output selected but no serial port is configured (Hardware Setup)."
                if s.output_mode == "arduino":
                    outs.append(self.virtual)   # keep simulation running; hardware shows as not connected
        self.output = outs[0] if len(outs) == 1 else CombinedOutput(outs)
        self.output.start()
        self._last_applied_seq = -1
        if warning:
            self.storage.add_event("hardware", warning, "warning", "system")
        return {"warning": warning}

    @property
    def arduino(self) -> Optional[ArduinoOutput]:
        outs = self.output.outputs if isinstance(self.output, CombinedOutput) else [self.output]
        for o in outs:
            if isinstance(o, ArduinoOutput):
                return o
        return None

    def hardware_status(self) -> dict:
        a = self.arduino
        if a is None:
            return {"kind": "none", "connected": False, "configured": False,
                    "error": "No Arduino output selected" if self.settings.output_mode == "virtual"
                    else "No serial port configured", "physical_state": None, "in_sync": False,
                    "port": self.settings.serial_port}
        st = a.status()
        st["port"] = self.settings.serial_port
        st["configured"] = True
        return st

    # ------------------------------------------------------------------ control loop
    def effective_speed(self) -> float:
        if self.settings.output_mode != "virtual" or self.settings.input_source != "simulation":
            return 1.0   # physical hardware / camera always run in real time
        return self.settings.sim_speed

    async def _control_loop(self) -> None:
        last = time.monotonic()
        next_t = last
        hz_t, hz_n = last, 0
        while not self._stop:
            now = time.monotonic()
            lag = max(0.0, now - next_t) * 1000.0
            self.tick_stats["last_lag_ms"] = round(lag, 1)
            self.tick_stats["max_lag_ms"] = max(self.tick_stats["max_lag_ms"] * 0.995, round(lag, 1))
            dt_real = min(0.25, now - last)
            last = now
            try:
                self._step(dt_real)
            except Exception:
                log.exception("control step failed")
                self.engine.estop("internal error in control loop")
                self.output.estop()
            hz_n += 1
            if now - hz_t >= 2.0:
                self.tick_stats["hz"] = round(hz_n / (now - hz_t), 1)
                hz_t, hz_n = now, 0
            next_t += TICK
            if next_t < time.monotonic() - 0.5:
                next_t = time.monotonic()
            await asyncio.sleep(max(0.0, next_t - time.monotonic()))

    def _step(self, dt_real: float) -> None:
        s, eng = self.settings, self.engine
        # --- inputs
        if s.input_source == "simulation":
            eng.origin = "simulated"
            eng.data_ok = True
            if not self.sim_paused:
                self._budget += dt_real * self.effective_speed()
                n = 0
                while self._budget >= TICK and n < 400:
                    self._budget -= TICK
                    n += 1
                    out = self.sim.step(TICK, eng.signals)
                    eng.set_demands(out["demands"])
                    for ev in out["events"]:
                        if ev["type"] == "siren" and eng.cfg.controller == "adaptive":
                            eng.trigger_emergency("simulated", 0.95, ev["approach"], "scenario")
                    if out["emergency_departed"] and eng.stage == Stage.PRIORITY_GREEN:
                        self._grace_end = eng.t + 1.5
                    if self._grace_end is not None and eng.t >= self._grace_end:
                        eng.end_priority()
                        self._grace_end = None
                    eng.tick(TICK)
                    self._after_tick()
            self._sim_summary = self.sim.summary() if self._tick_count % 20 == 0 else self._sim_summary
        else:
            eng.origin = "real"
            fresh = self.vision.data_fresh()
            eng.data_ok = fresh
            if fresh:
                eng.set_demands(self.vision.demands)
            else:
                eng.set_demands(empty_demands())
            self._budget += dt_real
            while self._budget >= TICK:
                self._budget -= TICK
                eng.tick(TICK)
                self._after_tick()
        self._tick_count += 1
        # --- outputs
        if eng.sig_seq != self._last_applied_seq and not eng.estopped:
            self.output.apply(eng.signals, eng.sig_seq)
            self._last_applied_seq = eng.sig_seq
        # --- broadcast
        if self._tick_count % 2 == 0:
            self.hub.broadcast(self.state_message())
        now = time.time()
        if now - self._last_sample >= 1.0:
            self._last_sample = now
            pt = self._sample()
            self.series.append(pt)
            self.hub.broadcast({"type": "sample", "sample": pt})
        if self._tick_count % 10 == 0 and (self.vision.running or self.vision.error):
            self.hub.broadcast({"type": "vision", "vision": self.vision.stats()})

    def _after_tick(self) -> None:
        pass

    def _sample(self) -> dict:
        e = self.engine
        return {"ts": round(time.time(), 1), "t": round(e.t, 1),
                "queue": {a: e.demands[a].queue for a in APPROACHES},
                "count": {a: e.demands[a].count for a in APPROACHES},
                "score": {a: round(v, 2) for a, v in e.snapshot()["scores"].items()},
                "stage": e.stage.value, "phase": e.phase, "signals": e.snapshot()["signal_string"]}

    # ------------------------------------------------------------------ state
    def input_status(self) -> dict:
        s = self.settings
        if s.input_source == "simulation":
            return {"source": "simulation", "ok": True, "label": f"Simulation - {SCENARIOS[s.scenario]['label']}"}
        return {"source": "camera", "ok": self.vision.data_fresh(), "label": "Camera detections",
                "error": None if self.vision.data_fresh() else (self.vision.error or "no fresh detections")}

    def state_message(self) -> dict:
        s = self.settings
        return {
            "type": "state", "ts": time.time(),
            "engine": self.engine.snapshot(),
            "sim": {"scenario": s.scenario, "speed": self.effective_speed(), "requested_speed": s.sim_speed,
                    "paused": self.sim_paused, "t": round(self.sim.t, 1), "vehicles": self.sim.vehicles(),
                    "summary": self._sim_summary},
            "hardware": self.hardware_status(),
            "virtual": self.virtual.status(),
            "modes": {"output_mode": s.output_mode, "input_source": s.input_source,
                      "controller": self.engine.cfg.controller, "emergency_policy": self.engine.cfg.emergency_policy},
            "input": self.input_status(),
            "demo": {k: v for k, v in self.demo.items() if k != "log"},
            "tick": self.tick_stats,
        }

    def update_settings(self, new: Settings) -> dict:
        old = self.settings
        self.settings = new
        self.engine.update_config(new.control)
        self.siren.apply_config(new.siren)
        self.vision.cfg = new.vision
        self.vision.detector.imgsz, self.vision.detector.conf, self.vision.detector.iou = new.vision.imgsz, new.vision.conf, new.vision.iou
        if new.vision.weights != old.vision.weights:
            self.vision.detector.weights = new.vision.weights
            self.vision.detector._model = None
        if new.scenario != old.scenario:
            self.sim = TrafficSim(new.scenario)
            self.storage.add_event("scenario", f"Scenario changed to {new.scenario}", "info", "operator")
        extra: dict = {}
        if (new.output_mode, new.serial_port, new.serial_baud) != (old.output_mode, old.serial_port, old.serial_baud):
            extra = self._apply_output_mode()
        try:
            save_settings(new)
        except OSError as exc:
            extra["save_error"] = str(exc)
        return extra

    def reload_siren_model(self) -> dict:
        clf, status = siren_classifier.load_best(MODELS_DIR)
        self.siren.set_classifier(clf, status)
        return status

    # ------------------------------------------------------------------ demo
    def demo_status(self) -> dict:
        return dict(self.demo)

    async def start_demo(self) -> dict:
        if self.demo["running"]:
            return {"ok": False, "error": "demo already running"}
        if self.engine.estopped:
            return {"ok": False, "error": "emergency stop is latched; reset first"}
        self._demo_task = asyncio.create_task(self._run_demo(), name="demo")
        return {"ok": True}

    async def stop_demo(self) -> dict:
        if self._demo_task and not self._demo_task.done():
            self._demo_task.cancel()
            try:
                await self._demo_task
            except asyncio.CancelledError:
                pass
        return {"ok": True}

    def _demo_note(self, i: int, total: int, caption: str) -> None:
        self.demo.update(step=i, total=total, caption=caption)
        self.demo["log"].append({"t": round(time.time(), 1), "caption": caption})
        self.storage.add_event("demo_step", caption, "info", "simulated", self.engine.t, {"step": i})
        self.hub.broadcast({"type": "demo", "demo": {k: v for k, v in self.demo.items() if k != "log"}})

    async def _run_demo(self) -> None:
        s = self.settings
        self._saved_before_demo = {"input": s.input_source, "scenario": s.scenario, "speed": s.sim_speed,
                                   "controller": s.control.controller}
        self.demo = {"running": True, "step": 0, "total": 6, "caption": "", "log": []}
        total = 6
        try:
            new = s.model_copy(deep=True)
            new.input_source, new.scenario, new.sim_speed = "simulation", "balanced", 1.0
            new.control.emergency_policy = "require_operator"
            new.control.controller = "adaptive"
            self.update_settings(new)
            self.sim = TrafficSim("balanced")
            self.sim_paused = False
            self._demo_note(1, total, "Normal traffic: balanced demand on all approaches, adaptive timing active.")
            await asyncio.sleep(18)
            new = self.settings.model_copy(deep=True); new.scenario = "north_heavy"; self.update_settings(new)
            self._demo_note(2, total, "Congestion: heavy demand builds on North/South; the controller serves queues and extends NS green.")
            await asyncio.sleep(24)
            self._demo_note(3, total, "Adaptive timing: green time follows measured queues; every decision is explained live.")
            await asyncio.sleep(10)
            self._demo_note(4, total, "SIMULATED siren confirmed (3 consecutive windows). Direction is not measurable by one microphone: "
                                       "approach East is taken from the labelled demo scenario.")
            self.engine.origin = "simulated"
            r = self.engine.trigger_emergency("simulated", 0.96, "E", "scenario")
            if not r.get("ok"):
                self._demo_note(4, total, f"Emergency could not start: {r.get('error')}")
            for _ in range(60):
                await asyncio.sleep(1)
                if self.engine.stage == Stage.PRIORITY_GREEN:
                    break
            self._demo_note(5, total, "Safe transition complete: amber, all-red, then priority green for East.")
            for _ in range(60):
                await asyncio.sleep(1)
                if self.engine.emergency is None:
                    break
            self._demo_note(6, total, "Recovery: priority ended safely, adaptive control resumed.")
            await asyncio.sleep(10)
            self.demo["caption"] = "Demo complete."
        except asyncio.CancelledError:
            self.demo["caption"] = "Demo stopped."
            raise
        finally:
            self.demo["running"] = False
            if self._saved_before_demo:
                new = self.settings.model_copy(deep=True)
                new.sim_speed = self._saved_before_demo["speed"]
                self.update_settings(new)
            self.hub.broadcast({"type": "demo", "demo": {k: v for k, v in self.demo.items() if k != "log"}})
