"""Validated configuration. Environment (.env) provides defaults; runtime changes made in the
Settings page are validated and persisted to data/runtime_config.json."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE lines). Real environment variables win."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")
DATA_DIR = Path(os.getenv("TM_DATA_DIR", ROOT / "data"))
MODELS_DIR = Path(os.getenv("TM_MODELS_DIR", ROOT / "models"))
REPORTS_DIR = Path(os.getenv("TM_REPORTS_DIR", ROOT / "reports"))
RUNTIME_CONFIG = DATA_DIR / "runtime_config.json"


class ControlConfig(BaseModel):
    green_min: float = Field(6.0, ge=2, le=120)
    green_max: float = Field(30.0, ge=4, le=300)
    yellow: float = Field(3.0, ge=1, le=10)
    all_red: float = Field(2.0, ge=1, le=10)
    fixed_green: float = Field(15.0, ge=3, le=120)
    w_count: float = Field(1.0, ge=0, le=20)
    w_queue: float = Field(1.5, ge=0, le=20)
    w_wait: float = Field(0.8, ge=0, le=20)
    hysteresis: float = Field(1.25, ge=1.0, le=5.0)
    startup_lost: float = Field(1.0, ge=0, le=10)
    headway: float = Field(2.0, ge=0.5, le=10)
    starvation_limit: float = Field(45.0, ge=10, le=600)
    emergency_hold: float = Field(12.0, ge=3, le=120)
    emergency_cooldown: float = Field(10.0, ge=0, le=300)
    emergency_policy: Literal["require_operator", "default_approach"] = "require_operator"
    emergency_default_approach: Literal["N", "S", "E", "W"] = "N"
    direction_timeout: float = Field(20.0, ge=3, le=120)
    priority_scope: Literal["approach", "axis"] = "approach"
    controller: Literal["adaptive", "fixed"] = "adaptive"

    @model_validator(mode="after")
    def _check(self) -> "ControlConfig":
        if self.green_max < self.green_min:
            raise ValueError("green_max must be >= green_min")
        return self


class SirenConfig(BaseModel):
    sample_rate: int = 16000
    window_s: float = Field(2.0, ge=0.5, le=10)
    hop_s: float = Field(0.5, ge=0.1, le=5)
    threshold: float = Field(0.80, ge=0.5, le=0.999)
    ema_alpha: float = Field(0.5, ge=0.05, le=1.0)
    confirm_windows: int = Field(3, ge=1, le=20)
    cooldown_s: float = Field(15.0, ge=0, le=600)


class VisionConfig(BaseModel):
    weights: str = "models/vehicle/yolov8n.pt"
    imgsz: int = Field(640, ge=160, le=1280)
    conf: float = Field(0.30, ge=0.05, le=0.95)
    iou: float = Field(0.5, ge=0.1, le=0.95)
    target_fps: float = Field(10.0, ge=1, le=60)
    stationary_px: float = Field(6.0, ge=0.5, le=100)
    queue_min_stationary_s: float = Field(1.5, ge=0.2, le=30)
    # zones: normalized polygons per approach, [[x,y],...] in 0..1 image coords
    zones: dict = Field(default_factory=lambda: {
        "N": [[0.30, 0.00], [0.70, 0.00], [0.55, 0.42], [0.45, 0.42]],
        "S": [[0.45, 0.58], [0.55, 0.58], [0.70, 1.00], [0.30, 1.00]],
        "E": [[0.58, 0.45], [1.00, 0.30], [1.00, 0.70], [0.58, 0.55]],
        "W": [[0.00, 0.30], [0.42, 0.45], [0.42, 0.55], [0.00, 0.70]],
    })


class Settings(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(8000, ge=1, le=65535)
    serial_port: Optional[str] = None
    serial_baud: int = 115200
    output_mode: Literal["virtual", "arduino", "both"] = "virtual"
    input_source: Literal["simulation", "camera"] = "simulation"
    scenario: Literal["balanced", "north_heavy", "east_heavy", "peak_hour", "emergency"] = "balanced"
    sim_speed: float = Field(1.0, ge=0.25, le=20)
    supabase_url: Optional[str] = None
    supabase_service_key: Optional[str] = None
    supabase_anon_key: Optional[str] = None
    control: ControlConfig = Field(default_factory=ControlConfig)
    siren: SirenConfig = Field(default_factory=SirenConfig)
    vision: VisionConfig = Field(default_factory=VisionConfig)


def _env_overrides() -> dict:
    out: dict = {}
    mapping = {
        "TM_HOST": "host", "TM_PORT": "port", "TM_SERIAL_PORT": "serial_port",
        "TM_SERIAL_BAUD": "serial_baud", "TM_OUTPUT_MODE": "output_mode",
        "TM_INPUT_SOURCE": "input_source", "SUPABASE_URL": "supabase_url",
        "SUPABASE_SERVICE_KEY": "supabase_service_key", "SUPABASE_ANON_KEY": "supabase_anon_key",
    }
    for env, key in mapping.items():
        val = os.getenv(env)
        if val not in (None, ""):
            out[key] = val
    return out


def load_settings() -> Settings:
    data: dict = _env_overrides()
    if RUNTIME_CONFIG.exists():
        try:
            stored = json.loads(RUNTIME_CONFIG.read_text())
            # secrets are never persisted from the UI; env remains authoritative for them
            for k in ("supabase_service_key",):
                stored.pop(k, None)
            for k, v in stored.items():
                if k not in data:
                    data[k] = v
        except (OSError, json.JSONDecodeError):
            pass
    return Settings.model_validate(data)


def save_settings(s: Settings) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = s.model_dump(exclude={"supabase_service_key"})
    RUNTIME_CONFIG.write_text(json.dumps(payload, indent=2))


def public_settings(s: Settings) -> dict:
    d = s.model_dump()
    d["supabase_service_key"] = None  # never leaves the backend
    d["supabase_configured"] = bool(s.supabase_url and s.supabase_service_key)
    return d
