"""Traffic Mind serial protocol, version TM1 (host <-> Arduino).

Frame:   $TM1,<seq>,<TYPE>[,<arg>...]*<CS>\\n
CS:      two uppercase hex digits, XOR of every byte between '$' and '*' (exclusive).

Host -> device commands
    PING                    liveness; device replies ACK
    SET,<NSEW>              set signal state: 4 chars (R/A/G) in order N,S,E,W, e.g. SET,GGRR
    CFG,<timeout_ms>,<min_amber_ms>,<min_allred_ms>
    ESTOP                   immediate all-red, latched until RESET
    RESET                   clear latched e-stop, return to SAFE
    STAT                    request status; device replies ACK with current state
Device -> host
    ACK,<CMD>,<state>,<mode>
    NAK,<CMD>,<reason>
    HB,<state>,<mode>,<uptime_s>          unsolicited heartbeat (seq 0)
    HELLO,<fw_version>,<proto>,<mode>     sent on boot (seq 0)
Modes: SAFE (all-red failsafe), RUN, ESTOP
NAK reasons: BADFRAME BADSUM BADVER UNKNOWN BADARGS CONFLICT INTERLOCK BAD_TRANSITION
             ALLRED_PENDING AMBER_PENDING ESTOP
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

PROTO = "TM1"
COMMANDS = {"PING", "SET", "CFG", "ESTOP", "RESET", "STAT"}
NAK_REASONS = {
    "BADFRAME", "BADSUM", "BADVER", "UNKNOWN", "BADARGS", "CONFLICT", "INTERLOCK",
    "BAD_TRANSITION", "ALLRED_PENDING", "AMBER_PENDING", "ESTOP",
}


class ProtocolError(ValueError):
    pass


@dataclass
class Frame:
    seq: int
    type: str
    args: List[str] = field(default_factory=list)


def checksum(body: str) -> str:
    cs = 0
    for ch in body.encode("ascii"):
        cs ^= ch
    return f"{cs:02X}"


def encode_frame(seq: int, type_: str, *args: object) -> bytes:
    if seq < 0 or seq > 65535:
        raise ProtocolError("seq out of range")
    parts = [PROTO, str(seq), type_, *[str(a) for a in args]]
    for p in parts:
        if any(c in p for c in "$*\n\r,"):
            raise ProtocolError(f"illegal character in field {p!r}")
    body = ",".join(parts)
    return f"${body}*{checksum(body)}\n".encode("ascii")


def parse_frame(line: str | bytes) -> Frame:
    if isinstance(line, bytes):
        try:
            line = line.decode("ascii")
        except UnicodeDecodeError as exc:
            raise ProtocolError("BADFRAME: non-ascii") from exc
    line = line.strip()
    if not line.startswith("$") or "*" not in line:
        raise ProtocolError("BADFRAME")
    body, _, cs = line[1:].rpartition("*")
    if len(cs) != 2 or checksum(body) != cs.upper():
        raise ProtocolError("BADSUM")
    parts = body.split(",")
    if len(parts) < 3:
        raise ProtocolError("BADFRAME")
    if parts[0] != PROTO:
        raise ProtocolError("BADVER")
    try:
        seq = int(parts[1])
    except ValueError as exc:
        raise ProtocolError("BADFRAME: seq") from exc
    return Frame(seq=seq, type=parts[2], args=parts[3:])
