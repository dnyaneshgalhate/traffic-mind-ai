"""Signal state model and safety interlock (host side).

The firmware enforces the same rules independently (firmware/TrafficMindFirmware/tm_core.h).
Approach order everywhere in the system is N, S, E, W.
"""
from __future__ import annotations

from typing import Dict, Optional

APPROACHES = ("N", "S", "E", "W")
AXIS = {"N": "NS", "S": "NS", "E": "EW", "W": "EW"}
OPPOSITE_AXIS = {"NS": "EW", "EW": "NS"}
COLORS = ("R", "A", "G")

SignalState = Dict[str, str]


def all_red() -> SignalState:
    return {a: "R" for a in APPROACHES}


def phase_state(phase: str, color: str = "G") -> SignalState:
    """State where every approach of `phase` ("NS"/"EW") shows `color`, others red."""
    return {a: (color if AXIS[a] == phase else "R") for a in APPROACHES}


def single_state(approach: str, color: str = "G") -> SignalState:
    return {a: (color if a == approach else "R") for a in APPROACHES}


def encode(state: SignalState) -> str:
    return "".join(state[a] for a in APPROACHES)


def decode(text: str) -> SignalState:
    if len(text) != 4 or any(c not in COLORS for c in text):
        raise ValueError(f"invalid signal string {text!r}")
    return {a: c for a, c in zip(APPROACHES, text)}


def conflicting(a: str, b: str) -> bool:
    return AXIS[a] != AXIS[b]


def has_conflict(state: SignalState) -> bool:
    """True if a green/amber on one axis coexists with a green on the crossing axis."""
    for a in APPROACHES:
        if state[a] != "G":
            continue
        for b in APPROACHES:
            if conflicting(a, b) and state[b] in ("G", "A"):
                return True
    return False


def check_transition(prev: SignalState, new: SignalState, *, safe_state: bool = False) -> Optional[str]:
    """Return None if prev->new is allowed, otherwise a reason string.

    Rules (break-before-make):
      * no conflicting green/amber combination in any state
      * per approach: R->G, G->A, A->R, and holds are allowed
      * R->A, A->G and G->R (skipping amber) are rejected
      * R->G on an approach requires every conflicting approach to be R in `prev`
        AND `new` (the all-red dwell time is enforced by the caller/firmware)
    `safe_state=True` is used for emergency-stop / fail-safe transitions to all-red.
    """
    if has_conflict(new):
        return "CONFLICT"
    if safe_state:
        return None
    for a in APPROACHES:
        p, n = prev[a], new[a]
        if p == n:
            continue
        if (p, n) in (("G", "A"), ("A", "R"), ("R", "G")):
            if (p, n) == ("R", "G"):
                for b in APPROACHES:
                    if conflicting(a, b) and (prev[b] != "R" or new[b] != "R"):
                        return "INTERLOCK"
            continue
        return "BAD_TRANSITION"
    return None
