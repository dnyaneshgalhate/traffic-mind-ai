"""FastAPI application: REST + WebSocket + MJPEG + static frontend."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from ai.siren.runtime import list_microphones
from ai.vehicle.pipeline import list_cameras
from simulation.engine import SCENARIOS, compare

from .config import DATA_DIR, REPORTS_DIR, ROOT, Settings, public_settings
from .runtime import Runtime
from .serial_link import list_serial_ports
from .signals import APPROACHES

logging.basicConfig(level=os.getenv("TM_LOG_LEVEL", "INFO"),
                    format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":%(message)r}')
log = logging.getLogger("trafficmind.api")

UPLOADS = DATA_DIR / "uploads"
FRONTEND_DIST = ROOT / "frontend" / "dist"


class Body(BaseModel):
    model_config = {"extra": "forbid"}


class ManualReq(Body):
    phase: str


class DirReq(Body):
    approach: str


class EmergencyReq(Body):
    approach: Optional[str] = None
    confidence: Optional[float] = None


class ExperimentReq(Body):
    scenario: str
    duration: float = 600.0


class CameraStart(Body):
    index: Optional[int] = None
    file: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None


class MicStart(Body):
    device: Optional[int] = None
    file: Optional[str] = None
    loop: bool = False


class SerialTest(Body):
    port: str


def create_app(runtime: Optional[Runtime] = None) -> FastAPI:
    rt_holder: Dict[str, Runtime] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        rt = runtime or Runtime()
        rt_holder["rt"] = rt
        app.state.rt = rt
        await rt.start()
        yield
        await rt.stop()

    app = FastAPI(title="Traffic Mind AI", version="1.0.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173",
                                                      "http://127.0.0.1:8000", "http://localhost:8000"],
                       allow_methods=["*"], allow_headers=["*"])

    def rt() -> Runtime:
        return rt_holder["rt"]

    def bad(msg: str, code: int = 400):
        raise HTTPException(code, msg)

    # ------------------------------------------------------------------ health / state
    @app.get("/api/health")
    def health():
        r = rt()
        return {"ok": True, "version": "1.0.0", "uptime_s": round(time.time() - r.started, 1),
                "loop": r.tick_stats}

    @app.get("/api/state")
    def state():
        return rt().state_message()

    @app.get("/api/system")
    def system():
        r = rt()
        try:
            import psutil
            proc = psutil.Process()
            sysinfo = {"cpu_percent": psutil.cpu_percent(interval=None), "mem_percent": psutil.virtual_memory().percent,
                       "proc_rss_mb": round(proc.memory_info().rss / 1e6, 1), "cpus": psutil.cpu_count()}
        except Exception:
            sysinfo = {}
        weights = Path(r.settings.vision.weights)
        if not weights.is_absolute():
            weights = ROOT / weights
        return {
            "version": "1.0.0", "python": sys.version.split()[0], "platform": sys.platform,
            "uptime_s": round(time.time() - r.started, 1), "system": sysinfo, "loop": r.tick_stats,
            "vision": {"weights": str(weights), "weights_exist": weights.exists(), **r.vision.stats()},
            "siren": {"model": r.siren.model_status, "running": r.siren.running, "error": r.siren.error},
            "hardware": r.hardware_status(),
            "storage": {"local_db": str(r.storage.path), "events": sum(r.storage.event_counts().values()),
                        "cloud": r.storage.cloud.status()},
            "ws_clients": len(r.hub.clients),
        }

    # ------------------------------------------------------------------ settings
    @app.get("/api/settings")
    def get_settings():
        return public_settings(rt().settings)

    @app.put("/api/settings")
    def put_settings(patch: Dict[str, Any]):
        r = rt()
        cur = r.settings.model_dump()
        patch = dict(patch)
        for k in ("supabase_service_key", "supabase_configured"):
            patch.pop(k, None)

        def merge(a: dict, b: dict) -> dict:
            for k, v in b.items():
                if isinstance(v, dict) and isinstance(a.get(k), dict):
                    merge(a[k], v)
                else:
                    a[k] = v
            return a
        merged = merge(cur, patch)
        merged["supabase_service_key"] = r.settings.supabase_service_key
        try:
            new = Settings.model_validate(merged)
        except ValidationError as exc:
            raise HTTPException(422, [{"field": ".".join(str(x) for x in e["loc"]), "error": e["msg"]} for e in exc.errors()])
        if new.input_source == "camera" and not r.vision.running:
            pass  # allowed: controller falls back to fixed timing until fresh detections exist
        extra = r.update_settings(new)
        return {"ok": True, "settings": public_settings(new), **extra}

    # ------------------------------------------------------------------ control
    @app.post("/api/control/manual")
    def manual(req: ManualReq):
        res = rt().engine.request_manual(req.phase)
        if not res["ok"]:
            bad(res["error"], 409)
        return res

    @app.post("/api/control/release")
    def release():
        return rt().engine.release_manual()

    @app.post("/api/control/estop")
    def estop():
        r = rt()
        res = r.engine.estop("operator")
        r.output.estop()
        r.virtual.estop()
        return res

    @app.post("/api/control/reset")
    def reset():
        r = rt()
        res = r.engine.reset_estop()
        if not res["ok"]:
            bad(res["error"], 409)
        r.output.reset_estop()
        r._last_applied_seq = -1
        return res

    @app.post("/api/control/controller/{kind}")
    def set_controller(kind: str):
        if kind not in ("adaptive", "fixed"):
            bad("controller must be adaptive or fixed", 422)
        return put_settings({"control": {"controller": kind}})

    # ------------------------------------------------------------------ emergency
    @app.post("/api/emergency/trigger")
    def emergency_trigger(req: EmergencyReq):
        r = rt()
        if req.approach is not None and req.approach not in APPROACHES:
            bad("approach must be one of N,S,E,W", 422)
        origin = "simulated" if r.settings.input_source == "simulation" else "operator"
        res = r.engine.trigger_emergency(origin, req.confidence, req.approach, "operator" if req.approach else None)
        if not res["ok"]:
            bad(res["error"], 409)
        return res

    @app.post("/api/emergency/direction")
    def emergency_direction(req: DirReq):
        res = rt().engine.set_emergency_direction(req.approach, "operator")
        if not res["ok"]:
            bad(res["error"], 409)
        return res

    @app.post("/api/emergency/end")
    def emergency_end():
        res = rt().engine.end_priority()
        if not res["ok"]:
            bad(res["error"], 409)
        return res

    @app.post("/api/emergency/cancel")
    def emergency_cancel():
        res = rt().engine.cancel_emergency()
        if not res["ok"]:
            bad(res["error"], 409)
        return res

    @app.get("/api/emergency/history")
    def emergency_history():
        r = rt()
        return {"active": r.engine.emergency.to_dict() if r.engine.emergency else None,
                "history": r.storage.emergencies(100)}

    # ------------------------------------------------------------------ simulation
    @app.get("/api/sim/scenarios")
    def scenarios():
        return [{"id": k, "label": v["label"], "description": v["description"],
                 "emergency": v["emergency"]} for k, v in SCENARIOS.items()]

    @app.post("/api/sim/pause")
    def sim_pause():
        rt().sim_paused = True
        return {"ok": True}

    @app.post("/api/sim/resume")
    def sim_resume():
        rt().sim_paused = False
        return {"ok": True}

    @app.post("/api/sim/restart")
    def sim_restart():
        r = rt()
        r.sim.reset()
        r.sim_paused = False
        r.storage.add_event("scenario", f"Simulation restarted ({r.settings.scenario})", "info", "operator")
        return {"ok": True}

    @app.post("/api/demo/start")
    async def demo_start():
        res = await rt().start_demo()
        if not res["ok"]:
            bad(res["error"], 409)
        return res

    @app.post("/api/demo/stop")
    async def demo_stop():
        return await rt().stop_demo()

    @app.get("/api/demo")
    def demo_state():
        return rt().demo_status()

    # ------------------------------------------------------------------ experiments
    @app.post("/api/experiments/run")
    async def run_exp(req: ExperimentReq):
        if req.scenario not in SCENARIOS:
            bad("unknown scenario", 422)
        if not 60 <= req.duration <= 3600:
            bad("duration must be 60..3600 s", 422)
        r = rt()
        cfg = r.settings.control
        res = await asyncio.get_running_loop().run_in_executor(None, lambda: compare(req.scenario, req.duration, cfg))
        for kind in ("fixed", "adaptive"):
            m = {k: v for k, v in res[kind].items() if k != "series"}
            r.storage.save_experiment(req.scenario, kind, req.duration, cfg.model_dump(), {**m, "series": res[kind]["series"]})
        r.storage.add_event("experiment", f"Experiment run: {req.scenario}, {req.duration:.0f}s", "info", "operator")
        return res

    @app.get("/api/experiments")
    def list_exp(scenario: Optional[str] = None):
        return r_exps(scenario)

    def r_exps(scenario):
        return rt().storage.experiments(scenario, 40)

    # ------------------------------------------------------------------ analytics / events
    @app.get("/api/events")
    def events(limit: int = 200, type: Optional[str] = None, origin: Optional[str] = None,
               severity: Optional[str] = None, before_id: Optional[int] = None):
        return rt().storage.events(limit, type, origin, severity, before_id)

    @app.get("/api/analytics")
    def analytics():
        r = rt()
        return {"series": list(r.series)[-900:], "event_counts": r.storage.event_counts(),
                "green_served": {a: round(v, 1) for a, v in r.engine.green_served.items()},
                "green_total": round(r.engine.green_time_total, 1),
                "emergencies": r.storage.emergencies(20), "sim_summary": r.sim.summary()}

    # ------------------------------------------------------------------ camera
    @app.get("/api/camera/devices")
    async def cam_devices():
        return {"devices": await asyncio.get_running_loop().run_in_executor(None, list_cameras)}

    @app.post("/api/camera/start")
    async def cam_start(req: CameraStart):
        r = rt()
        if req.file:
            p = Path(req.file)
            if not p.is_absolute():
                p = UPLOADS / p.name
            if not p.exists():
                bad(f"video file not found: {p.name}", 404)
            src: Any = str(p)
        elif req.index is not None:
            src = req.index
        else:
            bad("provide a camera index or an uploaded file name", 422)
        await asyncio.get_running_loop().run_in_executor(None, lambda: r.vision.start(src, req.width, req.height))
        await asyncio.sleep(0.8)
        return r.vision.stats()

    @app.post("/api/camera/stop")
    def cam_stop():
        rt().vision.stop()
        return {"ok": True}

    @app.get("/api/camera/status")
    def cam_status():
        return rt().vision.stats()

    @app.post("/api/camera/upload")
    async def cam_upload(file: UploadFile = File(...)):
        name = Path(file.filename or "video").name
        if Path(name).suffix.lower() not in (".mp4", ".avi", ".mov", ".mkv", ".webm"):
            bad("unsupported video type (use mp4/avi/mov/mkv/webm)", 415)
        UPLOADS.mkdir(parents=True, exist_ok=True)
        dest = UPLOADS / name
        with open(dest, "wb") as f:
            shutil.copyfileobj(file.file, f)
        return {"ok": True, "file": name}

    @app.get("/api/camera/stream")
    async def cam_stream():
        r = rt()

        async def gen():
            last = None
            while True:
                jpg = r.vision.latest_jpeg
                if jpg is not None and jpg is not last:
                    last = jpg
                    yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n"
                elif not r.vision.running and last is not None and r.vision.latest_jpeg is None:
                    return
                await asyncio.sleep(0.05)
        return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.get("/api/camera/snapshot")
    def cam_snapshot():
        jpg = rt().vision.latest_jpeg
        if jpg is None:
            bad("no frame available", 404)
        from fastapi.responses import Response
        return Response(jpg, media_type="image/jpeg")

    @app.get("/api/camera/uploads")
    def cam_uploads():
        UPLOADS.mkdir(parents=True, exist_ok=True)
        return [p.name for p in sorted(UPLOADS.iterdir()) if p.suffix.lower() in (".mp4", ".avi", ".mov", ".mkv", ".webm")]

    # ------------------------------------------------------------------ audio
    @app.get("/api/audio/devices")
    async def audio_devices():
        return await asyncio.get_running_loop().run_in_executor(None, list_microphones)

    @app.post("/api/audio/start")
    async def audio_start(req: MicStart):
        r = rt()
        if not r.siren.model_status.get("loaded"):
            r.reload_siren_model()
        if req.file:
            p = UPLOADS / Path(req.file).name
            if not p.exists():
                bad(f"audio file not found: {p.name}", 404)
            await asyncio.get_running_loop().run_in_executor(None, lambda: r.siren.start_file(str(p), req.loop))
        else:
            await asyncio.get_running_loop().run_in_executor(None, lambda: r.siren.start_microphone(req.device))
        return r.siren.status()

    @app.post("/api/audio/stop")
    def audio_stop():
        rt().siren.stop()
        return {"ok": True}

    @app.get("/api/audio/status")
    def audio_status():
        return rt().siren.status()

    @app.post("/api/audio/upload")
    async def audio_upload(file: UploadFile = File(...)):
        name = Path(file.filename or "audio.wav").name
        if Path(name).suffix.lower() != ".wav":
            bad("only .wav files are supported", 415)
        UPLOADS.mkdir(parents=True, exist_ok=True)
        with open(UPLOADS / name, "wb") as f:
            shutil.copyfileobj(file.file, f)
        return {"ok": True, "file": name}

    @app.get("/api/audio/uploads")
    def audio_uploads():
        UPLOADS.mkdir(parents=True, exist_ok=True)
        return [p.name for p in sorted(UPLOADS.iterdir()) if p.suffix.lower() == ".wav"]

    @app.post("/api/audio/reload-model")
    def audio_reload():
        return rt().reload_siren_model()

    @app.get("/api/audio/model")
    def audio_model():
        r = rt()
        reports = {}
        for n in ("siren_cnn_report.json", "siren_baseline_report.json", "siren_baseline_csv_report.json"):
            p = REPORTS_DIR / n
            if p.exists():
                try:
                    reports[n] = json.loads(p.read_text())
                except Exception:
                    pass
        return {"status": r.siren.model_status, "reports": reports,
                "train_command": "python -m training.siren_setup_dataset && python -m training.siren_train_cnn"}

    # ------------------------------------------------------------------ hardware
    @app.get("/api/hardware/ports")
    def hw_ports():
        return {"ports": list_serial_ports()}

    @app.get("/api/hardware/status")
    def hw_status():
        return rt().hardware_status()

    @app.get("/api/hardware/log")
    def hw_log():
        a = rt().arduino
        return {"log": a.recent_log() if a else []}

    @app.post("/api/hardware/connect")
    def hw_connect(req: SerialTest):
        res = put_settings({"serial_port": req.port,
                            "output_mode": rt().settings.output_mode if rt().settings.output_mode != "virtual" else "both"})
        return res

    @app.post("/api/hardware/disconnect")
    def hw_disconnect():
        return put_settings({"output_mode": "virtual"})

    # ------------------------------------------------------------------ websocket
    @app.websocket("/ws")
    async def ws(ws: WebSocket):
        await ws.accept()
        r = rt()
        r.hub.clients.add(ws)
        try:
            await ws.send_text(json.dumps(r.state_message(), default=str))
            await ws.send_text(json.dumps({"type": "history", "events": [e for e in list(r.engine_log)[:60]],
                                           "series": list(r.series)[-300:]}, default=str))
            while True:
                msg = await ws.receive_text()
                if msg == "ping":
                    await ws.send_text('{"type":"pong"}')
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            r.hub.clients.discard(ws)

    # ------------------------------------------------------------------ frontend
    if FRONTEND_DIST.exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404, "not found")
            f = FRONTEND_DIST / path
            if path and f.is_file():
                return FileResponse(f)
            return FileResponse(FRONTEND_DIST / "index.html")
    else:
        @app.get("/")
        def no_frontend():
            return JSONResponse({"message": "Frontend not built. Run scripts/setup or `npm run build` in frontend/. "
                                            "API docs at /docs."})
    return app


app = create_app()
