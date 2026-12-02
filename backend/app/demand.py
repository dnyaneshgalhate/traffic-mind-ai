"""Traffic-demand calculation shared by the simulation and the camera pipeline."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict

from .config import ControlConfig
from .signals import APPROACHES, AXIS


@dataclass
class Demand:
    count: int = 0        # vehicles currently in the approach zone (moving + stopped)
    queue: int = 0        # stationary vehicles (queue estimate)
    max_wait: float = 0.0  # longest time (s) any vehicle has been stationary in the zone
    source: str = "none"  # "simulation" | "camera" | "none"

    def to_dict(self) -> dict:
        return asdict(self)


def demand_score(d: Demand, cfg: ControlConfig) -> float:
    """score = w_count*count + w_queue*queue + w_wait*(max_wait/10)

    The wait term is expressed in vehicle-equivalents per 10 s of waiting so that the three
    weights are comparable. Deterministic: depends only on measured inputs."""
    return cfg.w_count * d.count + cfg.w_queue * d.queue + cfg.w_wait * (d.max_wait / 10.0)


def phase_pressure(demands: Dict[str, Demand], phase: str, cfg: ControlConfig) -> float:
    return sum(demand_score(demands[a], cfg) for a in APPROACHES if AXIS[a] == phase)


def phase_vehicles(demands: Dict[str, Demand], phase: str) -> int:
    return sum(demands[a].count for a in APPROACHES if AXIS[a] == phase)


def empty_demands() -> Dict[str, Demand]:
    return {a: Demand() for a in APPROACHES}
