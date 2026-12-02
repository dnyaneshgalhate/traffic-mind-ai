"""Deterministic signal control engine (fixed-timer baseline + adaptive controller),
emergency-priority state machine, manual override and emergency stop.

The engine is clock-agnostic: callers advance it with tick(dt). It is the single authority for
signal state; virtual UI, simulation and physical output all follow engine.signals.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional

from .config import ControlConfig
from .demand import Demand, demand_score, empty_demands, phase_pressure
from .signals import (
    APPROACHES, AXIS, OPPOSITE_AXIS, SignalState, all_red, check_transition, encode,
    phase_state,
)

PHASES = ("NS", "EW")


class Stage(str, Enum):
    GREEN = "GREEN"
    YELLOW = "YELLOW"
    ALL_RED = "ALL_RED"
    PRIORITY_CLEAR = "PRIORITY_CLEAR"
    PRIORITY_ALLRED = "PRIORITY_ALLRED"
    PRIORITY_GREEN = "PRIORITY_GREEN"
    RECOVERY_YELLOW = "RECOVERY_YELLOW"
    RECOVERY_ALLRED = "RECOVERY_ALLRED"
    ESTOP = "ESTOP"


PRIORITY_STAGES = {
    Stage.PRIORITY_CLEAR, Stage.PRIORITY_ALLRED, Stage.PRIORITY_GREEN,
    Stage.RECOVERY_YELLOW, Stage.RECOVERY_ALLRED,
}


@dataclass
class EmergencyEvent:
    id: int
    origin: str                 # "real" | "simulated" | "operator"
    confidence: Optional[float]
    detected_at: float
    approach: Optional[str] = None
    direction_basis: Optional[str] = None   # operator | demo_policy | scenario | sensor
    status: str = "AWAITING_DIRECTION"      # AWAITING_DIRECTION|CLEARING|PRIORITY|RECOVERING|COMPLETED|CANCELLED
    timeline: Dict[str, float] = field(default_factory=dict)
    note: str = ""

    def response_time(self) -> Optional[float]:
        if "priority_green" in self.timeline:
            return self.timeline["priority_green"] - self.detected_at
        return None

    def to_dict(self) -> dict:
        return {
            "id": self.id, "origin": self.origin, "confidence": self.confidence,
            "detected_at": self.detected_at, "approach": self.approach,
            "direction_basis": self.direction_basis, "status": self.status,
            "timeline": dict(self.timeline), "response_time_s": self.response_time(),
            "note": self.note,
        }


class ControlEngine:
    def __init__(self, cfg: ControlConfig, emit: Optional[Callable[[dict], None]] = None,
                 origin: str = "simulated") -> None:
        self.cfg = cfg
        self._emit = emit or (lambda e: None)
        self.origin = origin
        self.t = 0.0
        self.demands: Dict[str, Demand] = empty_demands()
        self.since_green: Dict[str, float] = {a: 0.0 for a in APPROACHES}
        self.signals: SignalState = all_red()
        self.stage = Stage.ALL_RED
        self.stage_elapsed = 0.0
        self.stage_duration: Optional[float] = cfg.all_red
        self.phase: str = "NS"          # phase being served / about to be served
        self.next_phase: Optional[str] = None   # None => choose by demand when the all-red ends
        self.mode = "AUTO"              # AUTO | MANUAL
        self.manual_target: Optional[str] = None
        self.explanation = "Starting up: initial all-red clearance."
        self.decisions: List[dict] = []
        self.emergency: Optional[EmergencyEvent] = None
        self.emergency_history: List[EmergencyEvent] = []
        self._eid = itertools.count(1)
        self._last_emergency_end = -1e9
        self._priority_target: Optional[str] = None
        self._priority_clear: set = set()
        self._priority_target_was_green = False
        self._priority_hold_released = False
        self.estopped = False
        self.data_ok = True             # False => demand data unavailable -> fixed-timer fallback
        self.sig_seq = 0                # increments on every signal change
        self.green_served: Dict[str, float] = {a: 0.0 for a in APPROACHES}
        self.green_time_total = 0.0

    # ------------------------------------------------------------------ inputs
    def set_demand(self, approach: str, d: Demand) -> None:
        self.demands[approach] = d

    def set_demands(self, demands: Dict[str, Demand]) -> None:
        for a, d in demands.items():
            self.demands[a] = d

    def update_config(self, cfg: ControlConfig) -> None:
        self.cfg = cfg

    # ------------------------------------------------------------------ events
    def _event(self, type_: str, message: str, severity: str = "info", **data) -> None:
        self._emit({"t": self.t, "type": type_, "message": message, "severity": severity,
                    "origin": self.origin, "data": data})

    def _decide_log(self, kind: str, text: str) -> None:
        self.explanation = text
        self.decisions.append({"t": round(self.t, 2), "kind": kind, "text": text,
                               "controller": self.cfg.controller})
        del self.decisions[:-200]
        self._event("decision", text, kind=kind, controller=self.cfg.controller)

    # ------------------------------------------------------------------ signals
    def _set_signals(self, new: SignalState, safe: bool = False) -> None:
        reason = check_transition(self.signals, new, safe_state=safe)
        if reason is not None:
            # Defence in depth: the engine must never emit an unsafe transition.
            self._event("interlock", f"Engine refused unsafe transition {encode(self.signals)}->{encode(new)} ({reason}); forcing all-red",
                        "critical", reason=reason)
            self._enter_estop("internal interlock violation")
            return
        if new != self.signals:
            self.signals = dict(new)
            self.sig_seq += 1

    def _enter(self, stage: Stage, duration: Optional[float]) -> None:
        self.stage = stage
        self.stage_elapsed = 0.0
        self.stage_duration = duration

    # ------------------------------------------------------------------ public commands
    def request_manual(self, phase: str) -> dict:
        if phase not in PHASES:
            return {"ok": False, "error": f"unknown phase {phase!r}"}
        if self.estopped:
            return {"ok": False, "error": "emergency stop is latched; reset first"}
        if self.emergency and self.emergency.status in ("CLEARING", "PRIORITY", "RECOVERING"):
            return {"ok": False, "error": "emergency priority is active"}
        self.mode = "MANUAL"
        self.manual_target = phase
        self._event("manual", f"Operator requested {phase} green (safe transition will be applied)", "warning", phase=phase)
        return {"ok": True}

    def release_manual(self) -> dict:
        self.mode = "AUTO"
        self.manual_target = None
        self._event("manual", "Manual override released; automatic control resumed")
        return {"ok": True}

    def estop(self, reason: str = "operator") -> dict:
        self._enter_estop(reason)
        return {"ok": True}

    def _enter_estop(self, reason: str) -> None:
        if self.emergency and self.emergency.status not in ("COMPLETED", "CANCELLED"):
            self.emergency.status = "CANCELLED"
            self.emergency.note = f"aborted by emergency stop ({reason})"
            self.emergency_history.append(self.emergency)
            self.emergency = None
        self.estopped = True
        self.signals = all_red()
        self.sig_seq += 1
        self._enter(Stage.ESTOP, None)
        self.explanation = f"EMERGENCY STOP latched ({reason}). All approaches red."
        self._event("estop", f"Emergency stop: {reason}", "critical", reason=reason)

    def reset_estop(self) -> dict:
        if not self.estopped:
            return {"ok": False, "error": "no emergency stop latched"}
        self.estopped = False
        self.mode = "AUTO"
        self.manual_target = None
        self._enter(Stage.ALL_RED, self.cfg.all_red)
        self.next_phase = self._best_phase()
        self._decide_log("reset", "Emergency stop cleared; full all-red clearance before resuming.")
        return {"ok": True}

    # ------------------------------------------------------------------ emergency API
    def trigger_emergency(self, origin: str, confidence: Optional[float] = None,
                          approach: Optional[str] = None, basis: Optional[str] = None) -> dict:
        if self.estopped:
            return {"ok": False, "error": "emergency stop is latched"}
        if self.emergency is not None:
            return {"ok": False, "error": "an emergency event is already active"}
        if self.t - self._last_emergency_end < self.cfg.emergency_cooldown:
            self._event("emergency_suppressed", "Emergency trigger ignored: cooldown active", "warning")
            return {"ok": False, "error": "cooldown active"}
        ev = EmergencyEvent(id=next(self._eid), origin=origin, confidence=confidence, detected_at=self.t)
        ev.timeline["detected"] = self.t
        self.emergency = ev
        self._event("emergency_detected", f"Emergency #{ev.id} detected ({origin}"
                    + (f", confidence {confidence:.2f}" if confidence is not None else "") + ")",
                    "critical", event_id=ev.id, confidence=confidence)
        if approach is None and self.cfg.emergency_policy == "default_approach":
            approach, basis = self.cfg.emergency_default_approach, "demo_policy"
        if approach is None:
            ev.status = "AWAITING_DIRECTION"
            self._decide_log("emergency", "Siren confirmed but direction is unknown. A single microphone cannot "
                             "locate the vehicle; operator must select the approach. Normal control continues.")
        else:
            self._begin_priority(approach, basis or "operator")
        return {"ok": True, "event": ev.to_dict()}

    def set_emergency_direction(self, approach: str, basis: str = "operator") -> dict:
        ev = self.emergency
        if ev is None or ev.status != "AWAITING_DIRECTION":
            return {"ok": False, "error": "no emergency awaiting direction"}
        if approach not in APPROACHES:
            return {"ok": False, "error": "unknown approach"}
        self._begin_priority(approach, basis)
        return {"ok": True}

    def end_priority(self) -> dict:
        if self.stage != Stage.PRIORITY_GREEN:
            return {"ok": False, "error": "priority green is not active"}
        self._priority_hold_released = True
        return {"ok": True}

    def cancel_emergency(self) -> dict:
        ev = self.emergency
        if ev is None or ev.status != "AWAITING_DIRECTION":
            return {"ok": False, "error": "only an event awaiting direction can be cancelled"}
        ev.status = "CANCELLED"
        ev.note = "cancelled by operator (false alarm)"
        self._finish_emergency(cancelled=True)
        return {"ok": True}

    # ------------------------------------------------------------------ internals: emergency
    def _begin_priority(self, approach: str, basis: str) -> None:
        ev = self.emergency
        assert ev is not None
        ev.approach, ev.direction_basis = approach, basis
        ev.timeline["direction_set"] = self.t
        ev.status = "CLEARING"
        self._priority_target = approach
        self._priority_hold_released = False
        scope = self.cfg.priority_scope
        target_set = {a for a in APPROACHES if AXIS[a] == AXIS[approach]} if scope == "axis" else {approach}
        self._priority_target_set = target_set
        cur = self.signals
        self._priority_target_was_green = all(cur[a] == "G" for a in target_set)
        clear = {a for a in APPROACHES if a not in target_set and cur[a] == "G"}
        self._priority_clear = clear
        self._event("emergency_direction", f"Emergency #{ev.id}: priority approach {approach} ({basis})",
                    "critical", event_id=ev.id, approach=approach, basis=basis)
        self.mode = "AUTO"
        self.manual_target = None
        # Build the safe sequence from whatever the intersection is doing right now.
        if clear:
            new = dict(cur)
            for a in clear:
                new[a] = "A"
            self._set_signals(new)
            self._enter(Stage.PRIORITY_CLEAR, self.cfg.yellow)
            ev.timeline["clear_started"] = self.t
            self._decide_log("emergency", f"Priority for {approach}: conflicting greens {''.join(sorted(clear))} -> amber "
                             f"({self.cfg.yellow:.0f}s), then all-red, then green for {approach}.")
        elif self.stage in (Stage.YELLOW, Stage.RECOVERY_YELLOW):
            remaining = max(0.0, (self.stage_duration or 0) - self.stage_elapsed)
            self._enter(Stage.PRIORITY_CLEAR, remaining)
            ev.timeline["clear_started"] = self.t
            self._decide_log("emergency", f"Priority for {approach}: finishing current amber ({remaining:.1f}s) before all-red.")
        else:
            self._after_clear()

    def _after_clear(self) -> None:
        """Called when conflicting greens/ambers are gone (or never existed)."""
        ev = self.emergency
        assert ev is not None
        target_set = self._priority_target_set
        new = dict(self.signals)
        for a in APPROACHES:
            if a not in target_set and new[a] == "A":
                new[a] = "R"
        if self._priority_target_was_green:
            self._set_signals(new)
            self._start_priority_green()
            return
        # target must make green only after an all-red dwell
        for a in target_set:
            if new[a] == "A":
                new[a] = "R"
        self._set_signals(new)
        remaining = self.cfg.all_red
        if self.stage == Stage.ALL_RED:
            remaining = max(0.0, (self.stage_duration or 0) - self.stage_elapsed)
        self._enter(Stage.PRIORITY_ALLRED, remaining)
        ev.status = "CLEARING"
        self._decide_log("emergency", f"All-red dwell ({remaining:.1f}s) before granting priority green to {self._priority_target}.")

    def _start_priority_green(self) -> None:
        ev = self.emergency
        assert ev is not None
        new = all_red()
        for a in self._priority_target_set:
            new[a] = "G"
        self._set_signals(new)
        self._enter(Stage.PRIORITY_GREEN, self.cfg.emergency_hold)
        ev.status = "PRIORITY"
        ev.timeline["priority_green"] = self.t
        self._event("emergency_priority", f"Priority green for {self._priority_target} "
                    f"(response {ev.response_time():.1f}s)", "critical", event_id=ev.id,
                    response_time_s=ev.response_time())
        self._decide_log("emergency", f"Priority green for {self._priority_target}; holding {self.cfg.emergency_hold:.0f}s "
                         f"(or until operator ends priority).")

    def _end_priority(self) -> None:
        ev = self.emergency
        assert ev is not None
        ev.timeline["priority_end"] = self.t
        ev.status = "RECOVERING"
        new = dict(self.signals)
        for a in self._priority_target_set:
            new[a] = "A"
        self._set_signals(new)
        self._enter(Stage.RECOVERY_YELLOW, self.cfg.yellow)
        self._decide_log("emergency", "Priority ended: amber, then all-red, then adaptive control resumes.")

    def _finish_emergency(self, cancelled: bool = False) -> None:
        ev = self.emergency
        if ev is None:
            return
        if not cancelled:
            ev.status = "COMPLETED"
            ev.timeline["recovered"] = self.t
        self.emergency_history.append(ev)
        del self.emergency_history[:-100]
        self.emergency = None
        self._last_emergency_end = self.t
        self._event("emergency_recovered" if not cancelled else "emergency_cancelled",
                    f"Emergency #{ev.id} {'recovered' if not cancelled else 'cancelled'}", "info", event=ev.to_dict())

    # ------------------------------------------------------------------ internals: normal control
    def _best_phase(self) -> str:
        p = {ph: phase_pressure(self.demands, ph, self.cfg) for ph in PHASES}
        if p["NS"] == p["EW"]:
            # deterministic tie-break: whichever axis has waited longer since green
            wait = {ph: max(self.since_green[a] for a in APPROACHES if AXIS[a] == ph) for ph in PHASES}
            return "NS" if wait["NS"] >= wait["EW"] else "EW"
        return "NS" if p["NS"] > p["EW"] else "EW"

    def _vehicles(self, phase: str) -> int:
        return sum(self.demands[a].count for a in APPROACHES if AXIS[a] == phase)

    def _decide_switch(self) -> tuple[bool, str]:
        """Return (switch_now, explanation) for the currently green phase."""
        cur, oth = self.phase, OPPOSITE_AXIS[self.phase]
        el = self.stage_elapsed
        cfg = self.cfg
        if cfg.controller == "fixed" or not self.data_ok:
            tag = "Fixed timer" if cfg.controller == "fixed" else "No valid demand data - fixed-timer fallback"
            if el >= cfg.fixed_green:
                return True, f"{tag}: {cfg.fixed_green:.0f}s green elapsed; switching to {oth}."
            return False, f"{tag}: {cfg.fixed_green - el:.0f}s of green remaining for {cur}."
        if el < cfg.green_min:
            return False, f"Holding {cur} for minimum green ({cfg.green_min - el:.1f}s left)."
        p_cur = phase_pressure(self.demands, cur, cfg)
        p_oth = phase_pressure(self.demands, oth, cfg)
        v_cur, v_oth = self._vehicles(cur), self._vehicles(oth)
        # Green needed to serve the queue we have: startup lost time + busiest approach x headway.
        busiest = max(self.demands[a].count for a in APPROACHES if AXIS[a] == cur)
        target = min(cfg.green_max, max(cfg.green_min, cfg.startup_lost + cfg.headway * busiest))
        starving = [a for a in APPROACHES if AXIS[a] == oth and self.demands[a].count > 0
                    and self.since_green[a] >= cfg.starvation_limit]
        if v_oth == 0:
            return False, f"No competing demand on {oth}; holding {cur} (demand {p_cur:.1f})."
        if starving:
            return True, (f"Starvation prevention: {starving[0]} has had no green for "
                          f"{self.since_green[starving[0]]:.0f}s (limit {cfg.starvation_limit:.0f}s).")
        if el >= cfg.green_max:
            return True, f"Maximum green {cfg.green_max:.0f}s reached on {cur}; {oth} has {v_oth} vehicle(s) waiting."
        if v_cur == 0:
            return True, f"Gap-out: no vehicles left on {cur}; {oth} has {v_oth} waiting (demand {p_oth:.1f})."
        if el < target:
            return False, (f"Serving {cur} queue: {busiest} vehicle(s) on busiest approach need ~{target:.0f}s green "
                           f"({target - el:.0f}s to go).")
        if p_oth > cfg.hysteresis * p_cur:
            return True, (f"Queue served ({el:.0f}s >= {target:.0f}s); {oth} demand {p_oth:.1f} exceeds "
                          f"{cur} demand {p_cur:.1f} x {cfg.hysteresis:.2f}; switching.")
        return False, f"Keeping {cur}: demand {p_cur:.1f} vs {oth} {p_oth:.1f} (needs > x{cfg.hysteresis:.2f})."

    def _begin_yellow(self, why: str) -> None:
        new = dict(self.signals)
        for a in APPROACHES:
            if new[a] == "G":
                new[a] = "A"
        self._set_signals(new)
        if self.manual_target and self.manual_target != self.phase:
            self.next_phase = self.manual_target
        else:
            self.next_phase = OPPOSITE_AXIS[self.phase]
        self._enter(Stage.YELLOW, self.cfg.yellow)
        self._decide_log("switch", why + f" Amber {self.cfg.yellow:.0f}s, then all-red, then {self.next_phase} green.")

    def _start_green(self, phase: str) -> None:
        self.phase = phase
        self._set_signals(phase_state(phase))
        self.next_phase = OPPOSITE_AXIS[phase]
        if self.cfg.controller == "fixed":
            self._enter(Stage.GREEN, self.cfg.fixed_green)
        else:
            self._enter(Stage.GREEN, None)
        v = self._vehicles(phase)
        self._decide_log("green", f"{phase} green started with {v} vehicle(s) on approach "
                         f"({self.cfg.controller} controller).")

    # ------------------------------------------------------------------ tick
    def tick(self, dt: float) -> None:
        self.t += dt
        self.stage_elapsed += dt
        if self.estopped:
            return
        for a in APPROACHES:
            if self.signals[a] == "G":
                self.since_green[a] = 0.0
                self.green_served[a] += dt
                self.green_time_total += dt
            else:
                self.since_green[a] += dt
        ev = self.emergency
        if ev and ev.status == "AWAITING_DIRECTION":
            if self.t - ev.detected_at >= self.cfg.direction_timeout:
                ev.note = "no direction supplied within timeout; priority NOT granted"
                ev.status = "CANCELLED"
                self._finish_emergency(cancelled=True)
                self._decide_log("emergency", "Emergency timed out waiting for direction; priority not granted (safe default).")
        st = self.stage
        done = self.stage_duration is not None and self.stage_elapsed >= self.stage_duration
        if st == Stage.GREEN:
            self._tick_green()
        elif st == Stage.YELLOW and done:
            self._set_signals(all_red())
            self._enter(Stage.ALL_RED, self.cfg.all_red)
        elif st == Stage.ALL_RED and done:
            nxt = self.next_phase or self._best_phase()
            if self.mode == "MANUAL" and self.manual_target:
                nxt = self.manual_target
            elif self.cfg.controller == "adaptive":
                nxt = self._best_phase() if self.next_phase is None or self._vehicles(self.next_phase) == 0 else self.next_phase
            self._start_green(nxt)
        elif st == Stage.PRIORITY_CLEAR and done:
            self._after_clear()
        elif st == Stage.PRIORITY_ALLRED and done:
            self._start_priority_green()
        elif st == Stage.PRIORITY_GREEN:
            if done or self._priority_hold_released:
                self._end_priority()
        elif st == Stage.RECOVERY_YELLOW and done:
            self._set_signals(all_red())
            self._enter(Stage.RECOVERY_ALLRED, self.cfg.all_red)
        elif st == Stage.RECOVERY_ALLRED and done:
            self._finish_emergency()
            self.next_phase = self._best_phase()
            self._start_green(self.next_phase)

    def _tick_green(self) -> None:
        if self.mode == "MANUAL" and self.manual_target:
            if self.manual_target == self.phase:
                self.explanation = f"Manual hold: {self.phase} green until released."
                return
            if self.stage_elapsed >= self.cfg.green_min:
                self._begin_yellow(f"Operator override to {self.manual_target}.")
            else:
                self.explanation = (f"Override to {self.manual_target} queued; waiting minimum green "
                                    f"({self.cfg.green_min - self.stage_elapsed:.1f}s).")
            return
        switch, why = self._decide_switch()
        if switch:
            self._begin_yellow(why)
        else:
            self.explanation = why

    # ------------------------------------------------------------------ view
    def snapshot(self) -> dict:
        cfg = self.cfg
        remaining = None if self.stage_duration is None else max(0.0, self.stage_duration - self.stage_elapsed)
        min_rem = max(0.0, cfg.green_min - self.stage_elapsed) if self.stage == Stage.GREEN and cfg.controller == "adaptive" else None
        max_rem = max(0.0, cfg.green_max - self.stage_elapsed) if self.stage == Stage.GREEN and cfg.controller == "adaptive" else None
        return {
            "t": round(self.t, 2),
            "signals": dict(self.signals),
            "signal_string": encode(self.signals),
            "sig_seq": self.sig_seq,
            "stage": self.stage.value,
            "phase": self.phase,
            "next_phase": self.next_phase,
            "stage_elapsed": round(self.stage_elapsed, 2),
            "stage_remaining": None if remaining is None else round(remaining, 2),
            "min_green_remaining": None if min_rem is None else round(min_rem, 2),
            "max_green_remaining": None if max_rem is None else round(max_rem, 2),
            "mode": "ESTOP" if self.estopped else self.mode,
            "manual_target": self.manual_target,
            "controller": cfg.controller,
            "explanation": self.explanation,
            "origin": self.origin,
            "demands": {a: self.demands[a].to_dict() for a in APPROACHES},
            "scores": {a: round(demand_score(self.demands[a], cfg), 2) for a in APPROACHES},
            "since_green": {a: round(v, 1) for a, v in self.since_green.items()},
            "emergency": self.emergency.to_dict() if self.emergency else None,
            "estop": self.estopped,
            "data_ok": self.data_ok,
        }
