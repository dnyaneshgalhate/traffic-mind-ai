# Serial protocol TM1 (115200 baud, 8N1)

Frame: `$TM1,<seq>,<TYPE>,<args...>*<CS>\n`
`CS` = two hex digits, XOR of every byte between `$` and `*`. Lines over 72 characters or with a bad checksum are rejected.

Host → device
| Command | Args | Meaning |
|---------|------|---------|
| `PING` / `STAT` | – | liveness / state query |
| `SET` | `NSEW` lamp string e.g. `GGRR` | request lamp state (chars R/A/G in order N,S,E,W) |
| `CFG` | `timeoutMs,minAmberMs,minAllRedMs` | watchdog 500–30000, amber 300–10000, all-red 300–10000 |
| `ESTOP` | – | all red, latch emergency stop |
| `RESET` | – | leave ESTOP into SAFE (fresh all-red dwell enforced) |

Device → host
| Frame | Args | Meaning |
|-------|------|---------|
| `ACK` | `cmd,state,mode` | command accepted; `state` is the **physical** lamp state, `mode` SAFE/RUN/ESTOP |
| `NAK` | `cmd,reason` | rejected. Reasons: `BADSUM BADFRAME BADVER BADARGS UNKNOWN CONFLICT INTERLOCK BAD_TRANSITION AMBER_PENDING ALLRED_PENDING ESTOP` |
| `HELLO` | `fwVersion,TM1,mode` | sent at boot |
| `HB` | state/mode | heartbeat, about once a second |

Device safety rules
- Allowed per-head transitions: R→G, G→A, A→R, hold. Anything else is `BAD_TRANSITION`.
- Conflicting greens/ambers on crossing axes → `CONFLICT`; R→G with the crossing axis not already all-red → `INTERLOCK`.
  Both are safety violations: the device enters fail-safe.
- `AMBER_PENDING` / `ALLRED_PENDING` are *not* violations: the minimum dwell has not elapsed; the host retries.
- No valid frame for the watchdog timeout (default 3 s) → fail-safe: amber for 2 s (safe-amber time), then all red in SAFE.
- Three consecutive bad frames while running → fail-safe.
- In SAFE the first valid `SET` moves to RUN.

The host (`backend/app/serial_link.py`) sends SETs one at a time, waits for the ACK, retries on the pending NAKs,
detects heartbeat loss, reconnects, and re-synchronises on connect. What the dashboard shows as "physical state"
is only ever what the device reported.
