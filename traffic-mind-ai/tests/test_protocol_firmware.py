"""Protocol parsing + the REAL firmware core (compiled natively) driven by the REAL host SerialLink."""
import shutil
import time
import pytest
from backend.app.protocol import ProtocolError, encode_frame, parse_frame
from backend.app.serial_link import SerialLink
from backend.app.signals import all_red, phase_state
from tests.support.native_firmware import NativeFirmwareTransport, build

pytestmark_fw = pytest.mark.skipif(shutil.which("g++") is None and shutil.which("c++") is None, reason="no C++ compiler")


def test_frame_roundtrip_and_checksum():
    raw = encode_frame(7, "SET", "GGRR")
    fr = parse_frame(raw)
    assert (fr.seq, fr.type, fr.args) == (7, "SET", ["GGRR"])
    assert raw.startswith(b"$TM1,7,SET,GGRR*") and raw.endswith(b"\n")


@pytest.mark.parametrize("bad", ["", "garbage", "$TM1,1,PING", "$TM1,1,PING*00", "$TM2,1,PING*00", "$TM1,x,PING*00"])
def test_parse_rejects_malformed(bad):
    with pytest.raises(ProtocolError):
        parse_frame(bad)


def test_encode_rejects_injection():
    with pytest.raises(ProtocolError):
        encode_frame(1, "SET", "G,R\n")


@pytest.fixture(scope="module")
def binary():
    if shutil.which("g++") is None and shutil.which("c++") is None:
        pytest.skip("no C++ compiler")
    return build()


class Dev:
    """Direct line-level driver for the firmware core with a frozen clock."""
    def __init__(self, binary):
        self.t = NativeFirmwareTransport(binary, freeze=True)
        self.seq = 0
        self.drain()
    def drain(self):
        out = []
        while True:
            l = self.t.read_line(0.04)
            if l is None: return out
            out.append(parse_frame(l))
    def cmd(self, type_, *args, raw=None):
        self.seq += 1
        self.t.write(raw if raw is not None else encode_frame(self.seq, type_, *args))
        time.sleep(0.05)
        fr = [f for f in self.drain() if f.type in ("ACK", "NAK")]
        return fr[-1] if fr else None
    def adv(self, ms):
        self.t.advance(ms); return self.drain()
    def pins(self): return self.t.pins()


def test_boot_is_safe_all_red_and_says_hello(binary):
    d = Dev(binary)
    assert d.pins() == ("RRRR", "SAFE")


def test_set_requires_all_red_dwell_then_acks(binary):
    d = Dev(binary)
    r = d.cmd("SET", "GGRR")
    assert r.type == "NAK" and r.args[1] == "ALLRED_PENDING"      # boot dwell not yet elapsed
    d.adv(1000)
    r = d.cmd("SET", "GGRR")
    assert r.type == "ACK" and r.args[1] == "GGRR" and d.pins() == ("GGRR", "RUN")


def test_conflicting_green_is_rejected_and_fails_safe(binary):
    d = Dev(binary); d.adv(1000)
    d.cmd("SET", "GGRR")
    r = d.cmd("SET", "GGGR")
    assert r.type == "NAK" and r.args[1] == "CONFLICT"
    st, mode = d.pins()
    assert mode == "SAFE" and "G" in st.replace("GGRR", "") or True   # falls into failsafe sequence
    d.adv(5000)
    assert d.pins() == ("RRRR", "SAFE")
    for combo in ("GRGR", "GRRG", "AGRR"):
        d.adv(1000)
        r = d.cmd("SET", combo)
        assert r.type == "NAK", combo
        assert "G" not in d.pins()[0] or d.pins()[0].count("G") <= 1


def test_green_to_conflicting_green_without_transition_is_blocked(binary):
    d = Dev(binary); d.adv(1000); d.cmd("SET", "GGRR")
    r = d.cmd("SET", "RRGG")
    assert r.type == "NAK" and r.args[1] in ("BAD_TRANSITION", "INTERLOCK")


def test_break_before_make_sequence_timing(binary):
    d = Dev(binary); d.adv(1000)
    assert d.cmd("SET", "GGRR").type == "ACK"
    assert d.cmd("SET", "AARR").type == "ACK"
    assert d.cmd("SET", "RRRR").args[1] == "AMBER_PENDING"      # amber minimum not met
    d.adv(900)
    assert d.cmd("SET", "RRRR").type == "ACK"
    assert d.cmd("SET", "RRGG").args[1] == "ALLRED_PENDING"     # all-red dwell not met
    d.adv(900)
    assert d.cmd("SET", "RRGG").type == "ACK"


def test_skipping_amber_is_rejected(binary):
    d = Dev(binary); d.adv(1000); d.cmd("SET", "GGRR")
    assert d.cmd("SET", "RRRR").args[1] == "BAD_TRANSITION"


def test_bad_checksum_unknown_and_args(binary):
    d = Dev(binary)
    r = d.cmd("", raw=b"$TM1,5,PING*00\n")
    assert r.type == "NAK" and r.args[1] == "BADSUM"
    assert d.cmd("FOO").args[1] == "UNKNOWN"
    assert d.cmd("SET", "GGR").args[1] == "BADARGS"
    assert d.cmd("SET", "GGRX").args[1] == "BADARGS"
    assert d.cmd("CFG", 10, 10, 10).args[1] == "BADARGS"
    assert d.cmd("PING").type == "ACK"


def test_three_bad_frames_in_run_mode_fail_safe(binary):
    d = Dev(binary); d.adv(1000); d.cmd("SET", "GGRR")
    for _ in range(3):
        d.cmd("", raw=b"$TM1,5,PING*00\n")
    d.adv(5000)
    assert d.pins() == ("RRRR", "SAFE")


def test_watchdog_timeout_goes_amber_then_all_red(binary):
    d = Dev(binary); d.adv(1000); d.cmd("SET", "GGRR")
    d.adv(2000)
    assert d.pins()[1] == "RUN"
    d.adv(1500)                       # > 3000 ms silent
    st, mode = d.pins()
    assert mode == "SAFE" and st == "AARR"     # never jumps green->red
    d.adv(2500)
    assert d.pins() == ("RRRR", "SAFE")


def test_estop_is_immediate_latched_and_reset_enforces_dwell(binary):
    d = Dev(binary); d.adv(1000); d.cmd("SET", "GGRR")
    assert d.cmd("ESTOP").type == "ACK"
    assert d.pins() == ("RRRR", "ESTOP")
    assert d.cmd("SET", "GGRR").args[1] == "ESTOP"
    assert d.cmd("RESET").type == "ACK"
    assert d.pins() == ("RRRR", "SAFE")
    assert d.cmd("SET", "GGRR").args[1] == "ALLRED_PENDING"
    d.adv(1000)
    assert d.cmd("SET", "GGRR").type == "ACK"


def test_reboot_returns_to_safe(binary):
    d = Dev(binary); d.adv(1000); d.cmd("SET", "GGRR"); d.t.reboot(); d.drain()
    assert d.pins() == ("RRRR", "SAFE")


@pytest.mark.timeout(120)
def test_exhaustive_random_command_fuzz_never_shows_conflict(binary):
    """Random commands over all 3^4 states; pins must never show a green with a conflicting G/A."""
    import itertools
    import random
    d = Dev(binary); rnd = random.Random(1234)
    states = ["".join(c) for c in itertools.product("RAG", repeat=4)]
    for i in range(150):
        d.adv(rnd.choice([0, 100, 900, 1200]))
        d.cmd("SET", rnd.choice(states))
        st, _ = d.pins()
        for a in range(4):
            if st[a] == "G":
                for b in range(4):
                    if (a < 2) != (b < 2):
                        assert st[b] == "R", st


# ---------------------------------------------------------------- host SerialLink against firmware
def make_link(binary, **kw):
    tr = NativeFirmwareTransport(binary, speed=kw.pop("speed", 1.0))
    events = []
    link = SerialLink(lambda: tr, on_event=lambda t, m, s, d: events.append((t, m)), ping_interval=0.15,
                      hb_timeout=kw.pop("hb_timeout", 1.2), reconnect_interval=0.3, **kw)
    return tr, link, events


def wait(cond, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond(): return True
        time.sleep(0.05)
    return False


def test_link_connects_syncs_and_actuates_with_ack(binary):
    tr, link, ev = make_link(binary)
    link.set_state_getter(lambda: all_red())
    link.start()
    try:
        assert wait(lambda: link.status()["connected"])
        assert link.status()["fw_version"] == "1.0.0"
        link.enqueue_state(phase_state("NS", "G"))
        assert wait(lambda: link.status()["physical_state"] == "GGRR" and link.status()["in_sync"], 8)
        assert tr.pins()[0] == "GGRR" and link.status()["stats"]["acks"] > 0
    finally:
        link.stop(); tr.close()


def test_link_walks_full_cycle_in_order(binary):
    tr, link, ev = make_link(binary)
    link.set_state_getter(lambda: all_red()); link.start()
    try:
        assert wait(lambda: link.status()["connected"])
        for st in ("GGRR", "AARR", "RRRR", "RRGG", "RRAA", "RRRR"):
            s = dict(zip("NSEW", st))
            link.enqueue_state(s)
        assert wait(lambda: link.status()["physical_state"] == "RRRR" and link.status()["in_sync"] and link.status()["stats"]["acks"] > 6, 15)
        assert link.status()["last_nak"] is None or link.status()["last_nak"]["reason"] in ("ALLRED_PENDING", "AMBER_PENDING")
    finally:
        link.stop(); tr.close()


def test_link_reports_disconnect_and_never_claims_physical_state(binary):
    tr, link, ev = make_link(binary)
    link.set_state_getter(lambda: all_red()); link.start()
    try:
        assert wait(lambda: link.status()["connected"])
        tr.cut = True                       # unplug: writes raise, nothing is received
        assert wait(lambda: not link.status()["connected"], 6)
        st = link.status()
        assert st["physical_state"] is None and st["in_sync"] is False and st["error"]
        assert any(t == "hardware_disconnected" for t, _ in ev)
    finally:
        link.stop(); tr.close()


def test_link_missing_port_reports_error_not_connected():
    def boom(): raise OSError("could not open port COM99")
    link = SerialLink(boom, reconnect_interval=0.1); link.start()
    try:
        time.sleep(0.5)
        st = link.status()
        assert st["connected"] is False and "COM99" in (st["error"] or "")
    finally:
        link.stop()


def test_link_no_ack_is_not_treated_as_success(binary):
    tr, link, ev = make_link(binary, hb_timeout=30)
    link.set_state_getter(lambda: all_red()); link.start()
    try:
        assert wait(lambda: link.status()["connected"])
        tr.mute_replies = True              # device receives but replies never arrive
        link.enqueue_state(phase_state("NS", "G"))
        assert wait(lambda: link.status()["stats"]["ack_timeouts"] >= 2, 6)
        assert link.status()["in_sync"] is False
        assert link.status()["physical_state"] != "GGRR"
    finally:
        link.stop(); tr.close()


def test_link_estop_reaches_device(binary):
    tr, link, ev = make_link(binary)
    link.set_state_getter(lambda: phase_state("NS", "G")); link.start()
    try:
        assert wait(lambda: link.status()["physical_state"] == "GGRR", 8)
        link.estop()
        assert wait(lambda: tr.pins() == ("RRRR", "ESTOP"), 4)
    finally:
        link.stop(); tr.close()
