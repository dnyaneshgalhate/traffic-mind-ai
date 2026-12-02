import itertools
import pytest
from backend.app.config import ControlConfig, Settings
from backend.app.controller import ControlEngine, Stage
from backend.app.demand import Demand, demand_score, phase_pressure
from backend.app.signals import APPROACHES, check_transition, has_conflict, phase_state, all_red


def run(engine, seconds, dt=0.1, hook=None):
    prev = dict(engine.signals)
    for i in range(int(seconds / dt)):
        if hook: hook(i)
        engine.tick(dt)
        if not engine.estopped:
            assert check_transition(prev, engine.signals) is None, (prev, engine.signals, engine.stage)
        prev = dict(engine.signals)


def test_no_conflicting_state_is_ever_representable():
    for combo in itertools.product("RAG", repeat=4):
        st = dict(zip(APPROACHES, combo))
        if has_conflict(st):
            assert check_transition(all_red(), st) == "CONFLICT"


def test_transition_rules():
    assert check_transition(phase_state("NS", "G"), phase_state("EW", "G")) == "BAD_TRANSITION"
    assert check_transition(all_red(), {"N": "G", "S": "R", "E": "G", "W": "R"}) == "CONFLICT"
    assert check_transition(phase_state("NS", "G"), all_red()) == "BAD_TRANSITION"      # G->R skips amber
    assert check_transition(phase_state("NS", "A"), all_red()) is None
    assert check_transition(all_red(), phase_state("NS", "G")) is None
    assert check_transition(phase_state("NS", "A"), phase_state("EW", "G")) is not None  # no direct switch
    assert check_transition(phase_state("NS", "G"), all_red(), safe_state=True) is None  # e-stop path


def test_demand_score_weights_and_determinism():
    cfg = ControlConfig(w_count=1, w_queue=2, w_wait=1)
    d = Demand(count=3, queue=2, max_wait=20)
    assert demand_score(d, cfg) == 3 + 4 + 2
    dem = {a: Demand(count=1) for a in APPROACHES}
    assert phase_pressure(dem, "NS", cfg) == 2


def test_fixed_controller_cycles_on_timer():
    cfg = ControlConfig(controller="fixed", fixed_green=10, yellow=3, all_red=2)
    e = ControlEngine(cfg)
    greens = []
    prev = None
    for i in range(1200):
        e.tick(0.1)
        if e.stage == Stage.GREEN and e.stage != prev:
            greens.append((round(e.t, 1), e.phase))
        prev = e.stage
    assert [g[1] for g in greens[:4]] == ["NS", "EW", "NS", "EW"]
    gaps = [b[0] - a[0] for a, b in zip(greens, greens[1:])]
    assert all(abs(g - 15.0) < 0.3 for g in gaps)  # 10 green + 3 amber + 2 all-red


def test_adaptive_prefers_heavier_axis_and_respects_min_max():
    cfg = ControlConfig(green_min=6, green_max=20, yellow=3, all_red=2)
    e = ControlEngine(cfg)
    e.set_demand("E", Demand(10, 8, 30)); e.set_demand("W", Demand(8, 6, 25)); e.set_demand("N", Demand(1, 0, 0))
    run(e, 3)
    assert e.stage == Stage.GREEN and e.phase == "EW"
    # constant demand on both axes: must switch no later than green_max
    e.set_demand("N", Demand(4, 3, 20))
    t0 = e.t
    run(e, 60)
    first_switch = next(d for d in e.decisions if d["kind"] == "switch")
    assert first_switch["t"] - t0 + 3 >= cfg.green_min - 0.2
    assert first_switch["t"] - t0 <= cfg.green_max + 3.5


def test_adaptive_gap_out_when_phase_empty_and_other_waits():
    e = ControlEngine(ControlConfig(green_min=5))
    e.set_demand("N", Demand(5, 3, 10))
    run(e, 3)
    assert e.phase == "NS"
    e.set_demand("N", Demand(0, 0, 0)); e.set_demand("E", Demand(3, 2, 8))
    run(e, 8)
    assert any("Gap-out" in d["text"] for d in e.decisions)


def test_starvation_prevention():
    cfg = ControlConfig(green_min=5, green_max=120, starvation_limit=25, hysteresis=5.0)
    e = ControlEngine(cfg)
    e.set_demand("N", Demand(20, 15, 60)); e.set_demand("S", Demand(20, 15, 60)); e.set_demand("E", Demand(1, 1, 5))
    run(e, 60)
    assert any(d["kind"] == "switch" and "Starvation" in d["text"] for d in e.decisions)


def test_every_decision_has_explanation():
    e = ControlEngine(ControlConfig())
    e.set_demand("N", Demand(3, 2, 5)); e.set_demand("E", Demand(3, 2, 5))
    run(e, 60)
    assert e.decisions and all(d["text"].strip() for d in e.decisions)
    assert e.explanation


def test_no_data_falls_back_to_fixed_timer():
    e = ControlEngine(ControlConfig(green_min=4, fixed_green=9))
    e.data_ok = False
    e.set_demand("N", Demand(30, 20, 99))
    run(e, 30)
    assert any("fixed-timer fallback" in d["text"] for d in e.decisions) or "fallback" in e.explanation


def test_manual_override_goes_through_safe_transition():
    e = ControlEngine(ControlConfig(green_min=4))
    run(e, 3)
    assert e.phase == "NS"
    assert e.request_manual("EW")["ok"]
    run(e, 15)
    assert e.stage == Stage.GREEN and e.phase == "EW" and e.mode == "MANUAL"
    assert not e.request_manual("ZZ")["ok"]


def test_estop_latches_and_reset_requires_all_red_dwell():
    e = ControlEngine(ControlConfig())
    run(e, 5)
    e.estop("test")
    assert e.signals == all_red() and e.estopped
    e.tick(5)
    assert e.signals == all_red()           # stays red while latched
    assert not e.request_manual("NS")["ok"]
    assert not e.trigger_emergency("real", 0.9, "N")["ok"]
    assert e.reset_estop()["ok"]
    assert e.signals == all_red() and e.stage == Stage.ALL_RED
    run(e, 6)
    assert e.stage in (Stage.GREEN, Stage.YELLOW)


def test_config_validation():
    with pytest.raises(Exception):
        ControlConfig(green_min=40, green_max=10)
    with pytest.raises(Exception):
        ControlConfig(yellow=0)
    with pytest.raises(Exception):
        Settings(port=70000)
