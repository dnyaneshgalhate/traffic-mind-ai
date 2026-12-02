"""Deterministic traffic simulation + headless experiments.

No random numbers are used: arrivals follow fixed per-approach rates (veh/min, piecewise-linear
in time for peak-hour) via fractional accumulators with fixed phase offsets, so every run of a
scenario is exactly reproducible and fixed-vs-adaptive comparisons see identical demand.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from backend.app.config import ControlConfig
from backend.app.controller import ControlEngine
from backend.app.demand import Demand
from backend.app.signals import APPROACHES

TRAVEL_TIME = 6.0        # s from spawn to stop line when unobstructed
HEADWAY = 2.0            # s between discharged vehicles at saturation
STARTUP_LOST = 1.0       # s of green before the first vehicle moves
CROSS_TIME = 3.0         # s to clear the intersection after the stop line
STOP_LINE = 0.5          # lane progress where vehicles stop (0 = spawn, 1 = exit)
OFFSETS = {"N": 0.0, "S": 0.37, "E": 0.61, "W": 0.83}


def _pw(points: List[tuple], t: float) -> float:
    if t <= points[0][0]:
        return points[0][1]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return points[-1][1]


def _const(v: float):
    return lambda t: v


SCENARIOS: Dict[str, dict] = {
    "balanced": {
        "label": "Balanced",
        "description": "Equal moderate demand on all four approaches.",
        "rates": {a: _const(8.0) for a in APPROACHES},
        "emergency": [],
    },
    "north_heavy": {
        "label": "North-heavy",
        "description": "Heavy northbound/southbound flow, light cross traffic.",
        "rates": {"N": _const(18.0), "S": _const(12.0), "E": _const(4.0), "W": _const(4.0)},
        "emergency": [],
    },
    "east_heavy": {
        "label": "East-heavy",
        "description": "Heavy eastbound/westbound flow, light cross traffic.",
        "rates": {"E": _const(18.0), "W": _const(12.0), "N": _const(4.0), "S": _const(4.0)},
        "emergency": [],
    },
    "peak_hour": {
        "label": "Peak hour",
        "description": "Demand ramps up with a north-south surge, then an east-west surge.",
        "rates": {
            "N": lambda t: _pw([(0, 6), (90, 20), (240, 20), (330, 8), (600, 6)], t),
            "S": lambda t: _pw([(0, 6), (90, 16), (240, 16), (330, 8), (600, 6)], t),
            "E": lambda t: _pw([(0, 6), (240, 6), (330, 20), (480, 20), (570, 8), (900, 6)], t),
            "W": lambda t: _pw([(0, 6), (240, 6), (330, 16), (480, 16), (570, 8), (900, 6)], t),
        },
        "emergency": [],
    },
    "emergency": {
        "label": "Emergency vehicles",
        "description": "Moderate traffic with emergency vehicles arriving from East (t=45s) and North (t=150s).",
        "rates": {a: _const(10.0) for a in APPROACHES},
        "emergency": [{"t": 45.0, "approach": "E"}, {"t": 150.0, "approach": "N"}],
    },
}


@dataclass
class Vehicle:
    id: int
    approach: str
    arrived_t: float
    p: float = 0.0
    emergency: bool = False
    stopped_t: Optional[float] = None
    crossing: bool = False


@dataclass
class Metrics:
    waits: List[float] = field(default_factory=list)
    departures: int = 0
    queue_sum: float = 0.0
    samples: int = 0
    max_queue: int = 0
    green_total: float = 0.0
    green_used: float = 0.0
    emergency_delays: List[dict] = field(default_factory=list)
    series: List[dict] = field(default_factory=list)


class TrafficSim:
    def __init__(self, scenario: str = "balanced") -> None:
        if scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario {scenario!r}")
        self.name = scenario
        self.sc = SCENARIOS[scenario]
        self.t = 0.0
        self._next_id = 1
        self.acc = {a: OFFSETS[a] for a in APPROACHES}
        self.lanes: Dict[str, List[Vehicle]] = {a: [] for a in APPROACHES}
        self.crossing: List[Vehicle] = []
        self.yield_lane: Dict[str, List[Vehicle]] = {a: [] for a in APPROACHES}
        self.green_age = {a: 0.0 for a in APPROACHES}
        self.discharge_t = {a: 0.0 for a in APPROACHES}
        self.m = Metrics()
        self._emerg_pending = [dict(e, spawned=False, notified=False) for e in self.sc["emergency"]]
        self._siren_lead = 1.5
        self._last_series = -1e9

    def reset(self) -> None:
        self.__init__(self.name)

    # ------------------------------------------------------------------ stepping
    def step(self, dt: float, signals: Dict[str, str]) -> dict:
        self.t += dt
        events: List[dict] = []
        emergency_departed = False
        # arrivals (deterministic accumulators)
        for a in APPROACHES:
            self.acc[a] += self.sc["rates"][a](self.t) / 60.0 * dt
            while self.acc[a] >= 1.0:
                self.acc[a] -= 1.0
                self._spawn(a, False)
        for e in self._emerg_pending:
            if not e["spawned"] and self.t >= e["t"]:
                e["spawned"] = True
                e["vehicle"] = self._spawn(e["approach"], True)
            if e["spawned"] and not e["notified"] and self.t >= e["t"] + self._siren_lead:
                e["notified"] = True
                events.append({"type": "siren", "approach": e["approach"]})
        # movement + discharge
        speed = STOP_LINE / TRAVEL_TIME
        for a in APPROACHES:
            lane = self.lanes[a]
            green = signals[a] == "G"
            self.green_age[a] = self.green_age[a] + dt if green else 0.0
            spacing = min(0.035, 0.44 / max(1, len(lane)))
            for k, v in enumerate(lane):
                slot = STOP_LINE - spacing * k
                if v.p < slot:
                    v.p = min(slot, v.p + speed * dt)
                if v.p >= slot - 1e-6 and v.stopped_t is None:
                    v.stopped_t = self.t
            for ev in list(self.yield_lane[a]):
                if ev.p < STOP_LINE:
                    ev.p = min(STOP_LINE, ev.p + speed * dt)
                if ev.p >= STOP_LINE - 1e-6 and ev.stopped_t is None:
                    ev.stopped_t = self.t
                if green and ev.p >= STOP_LINE - 1e-6:
                    self.yield_lane[a].remove(ev)
                    ev.crossing = True
                    self.crossing.append(ev)
                    wait = self.t - (ev.stopped_t if ev.stopped_t is not None else self.t)
                    self.m.departures += 1
                    emergency_departed = True
                    self.m.emergency_delays.append({"approach": a, "delay_s": round(wait, 2), "t": round(self.t, 1)})
            if green:
                self.m.green_total += dt
                if lane and lane[0].p >= STOP_LINE - 1e-3:
                    self.m.green_used += dt
                self.discharge_t[a] += dt
                if (lane and lane[0].p >= STOP_LINE - 1e-3 and self.green_age[a] >= STARTUP_LOST
                        and self.discharge_t[a] >= HEADWAY):
                    v = lane.pop(0)
                    self.discharge_t[a] = 0.0
                    v.crossing = True
                    self.crossing.append(v)
                    wait = self.t - (v.stopped_t if v.stopped_t is not None else self.t)
                    self.m.waits.append(wait)
                    self.m.departures += 1
                    if v.emergency:
                        emergency_departed = True
                        self.m.emergency_delays.append({"approach": a, "delay_s": round(wait, 2),
                                                        "t": round(self.t, 1)})
            else:
                self.discharge_t[a] = HEADWAY  # first vehicle after green still waits startup lost time
        for v in list(self.crossing):
            v.p += (1.0 - STOP_LINE) / CROSS_TIME * dt
            if v.p >= 1.0:
                self.crossing.remove(v)
        # metrics
        demands = self.demands()
        q_total = sum(d.queue for d in demands.values())
        self.m.queue_sum += q_total * dt
        self.m.samples += 1
        self.m.max_queue = max(self.m.max_queue, q_total)
        if self.t - self._last_series >= 5.0:
            self._last_series = self.t
            waits_now = self._current_waits()
            self.m.series.append({"t": round(self.t, 1), "queue": q_total,
                                  "avg_wait": round(sum(self.m.waits) / len(self.m.waits), 2) if self.m.waits else 0.0,
                                  "max_wait_now": round(max(waits_now), 1) if waits_now else 0.0,
                                  "throughput": self.m.departures})
        return {"demands": demands, "events": events, "emergency_departed": emergency_departed}

    def _spawn(self, a: str, emergency: bool) -> Vehicle:
        v = Vehicle(self._next_id, a, self.t, 0.0, emergency)
        self._next_id += 1
        # Ordinary traffic yields to emergency vehicles, so they travel in a clear lane to the stop
        # line and are held only by the signal.
        (self.yield_lane if emergency else self.lanes)[a].append(v)
        return v

    def _current_waits(self) -> List[float]:
        return [self.t - v.stopped_t for a in APPROACHES for v in self.lanes[a] if v.stopped_t is not None]

    # ------------------------------------------------------------------ views
    def demands(self) -> Dict[str, Demand]:
        out = {}
        for a in APPROACHES:
            lane = self.lanes[a]
            waits = [self.t - v.stopped_t for v in lane if v.stopped_t is not None]
            out[a] = Demand(count=len(lane) + len(self.yield_lane[a]), queue=len(waits), max_wait=max(waits) if waits else 0.0,
                            source="simulation")
        return out

    def vehicles(self) -> List[dict]:
        res = []
        for a in APPROACHES:
            for v in self.lanes[a]:
                res.append({"id": v.id, "a": a, "p": round(v.p, 4), "e": v.emergency})
        for a in APPROACHES:
            for v in self.yield_lane[a]:
                res.append({"id": v.id, "a": a, "p": round(v.p, 4), "e": True})
        for v in self.crossing:
            res.append({"id": v.id, "a": v.approach, "p": round(v.p, 4), "e": v.emergency})
        return res

    def summary(self) -> dict:
        m = self.m
        pending = self._current_waits()
        all_waits = m.waits + pending
        dur = max(self.t, 1e-9)
        unserved_emerg = []
        for e in self._emerg_pending:
            v = e.get("vehicle")
            if v is not None and not v.crossing and v in self.yield_lane[v.approach]:
                unserved_emerg.append({"approach": v.approach, "delay_s": round(self.t - (v.stopped_t or self.t), 2), "unserved": True})
        return {
            "duration_s": round(self.t, 1),
            "avg_wait_s": round(sum(all_waits) / len(all_waits), 2) if all_waits else 0.0,
            "max_wait_s": round(max(all_waits), 2) if all_waits else 0.0,
            "avg_queue": round(m.queue_sum / dur, 2),
            "max_queue": m.max_queue,
            "throughput": m.departures,
            "throughput_per_min": round(m.departures / dur * 60.0, 2),
            "signal_utilization": round(m.green_used / m.green_total, 3) if m.green_total else 0.0,
            "emergency": m.emergency_delays + unserved_emerg,
            "emergency_avg_delay_s": (round(sum(d["delay_s"] for d in m.emergency_delays + unserved_emerg)
                                            / len(m.emergency_delays + unserved_emerg), 2)
                                      if (m.emergency_delays or unserved_emerg) else None),
        }


# ---------------------------------------------------------------------- experiments
def run_experiment(scenario: str, controller: str, duration: float = 600.0, dt: float = 0.1,
                   cfg: Optional[ControlConfig] = None) -> dict:
    base = (cfg or ControlConfig()).model_copy(update={"controller": controller})
    log: List[dict] = []
    engine = ControlEngine(base, emit=log.append, origin="simulated")
    sim = TrafficSim(scenario)
    steps = int(round(duration / dt))
    grace_end: Optional[float] = None
    for _ in range(steps):
        out = sim.step(dt, engine.signals)
        engine.set_demands(out["demands"])
        for ev in out["events"]:
            # Only the adaptive controller listens for sirens; the fixed baseline is a traditional timer.
            if controller == "adaptive" and ev["type"] == "siren":
                engine.trigger_emergency("simulated", 0.95, ev["approach"], "scenario")
        if out["emergency_departed"] and engine.stage.value == "PRIORITY_GREEN":
            grace_end = engine.t + 1.5
        if grace_end is not None and engine.t >= grace_end:
            engine.end_priority()
            grace_end = None
        engine.tick(dt)
    summ = sim.summary()
    summ.update({
        "scenario": scenario, "controller": controller,
        "emergency_events": [e.to_dict() for e in engine.emergency_history],
        "series": sim.m.series,
    })
    return summ


def compare(scenario: str, duration: float = 600.0, cfg: Optional[ControlConfig] = None) -> dict:
    fixed = run_experiment(scenario, "fixed", duration, cfg=cfg)
    adaptive = run_experiment(scenario, "adaptive", duration, cfg=cfg)
    return {"scenario": scenario, "duration_s": duration, "fixed": fixed, "adaptive": adaptive}
