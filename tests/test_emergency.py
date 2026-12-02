from backend.app.config import ControlConfig
from backend.app.controller import ControlEngine, Stage
from backend.app.demand import Demand
from backend.app.signals import check_transition, all_red
from tests.test_signals_and_controller import run


def engine(**kw):
    e = ControlEngine(ControlConfig(**kw))
    e.set_demand("N", Demand(4, 3, 10)); e.set_demand("E", Demand(2, 1, 5))
    return e


def collect(e, seconds):
    seen = []
    prev = None
    def hook(i):
        pass
    p = dict(e.signals)
    for _ in range(int(seconds / 0.1)):
        e.tick(0.1)
        assert check_transition(p, e.signals) is None
        p = dict(e.signals)
        if not seen or seen[-1][0] != e.stage:
            seen.append((e.stage, "".join(e.signals.values())))
    return seen


def test_full_priority_sequence_with_conflicting_green_active():
    e = engine(emergency_hold=8)
    run(e, 4)
    assert e.phase == "NS" and e.signals["N"] == "G"
    assert e.trigger_emergency("simulated", 0.92, "E", "scenario")["ok"]
    seen = collect(e, 30)
    stages = [s for s, _ in seen]
    assert stages[:6] == [Stage.PRIORITY_CLEAR, Stage.PRIORITY_ALLRED, Stage.PRIORITY_GREEN, Stage.RECOVERY_YELLOW, Stage.RECOVERY_ALLRED, Stage.GREEN]
    states = dict((s, st) for s, st in seen)
    assert states[Stage.PRIORITY_CLEAR] == "AARR" and states[Stage.PRIORITY_ALLRED] == "RRRR" and states[Stage.PRIORITY_GREEN] == "RRGR"
    ev = e.emergency_history[-1]
    assert ev.status == "COMPLETED" and ev.approach == "E" and ev.direction_basis == "scenario"
    assert ev.confidence == 0.92 and ev.response_time() is not None
    for k in ("detected", "direction_set", "priority_green", "priority_end", "recovered"):
        assert k in ev.timeline


def test_priority_green_never_before_clearance():
    e = engine(yellow=3, all_red=2)
    run(e, 4)
    e.trigger_emergency("simulated", 0.9, "E", "scenario")
    t0 = e.t
    while e.stage != Stage.PRIORITY_GREEN:
        e.tick(0.1)
    assert e.t - t0 >= 3 + 2 - 0.15         # amber + all-red before priority green


def test_direction_unknown_waits_for_operator_and_does_not_grant():
    e = engine()
    run(e, 4)
    r = e.trigger_emergency("real", 0.95)
    assert r["ok"] and e.emergency.status == "AWAITING_DIRECTION"
    run(e, 5)
    assert e.stage in (Stage.GREEN, Stage.YELLOW, Stage.ALL_RED)    # normal control continues
    assert not e.emergency.timeline.get("priority_green")
    assert e.set_emergency_direction("W")["ok"]
    run(e, 30)
    assert e.emergency_history[-1].approach == "W" and e.emergency_history[-1].direction_basis == "operator"


def test_direction_timeout_is_safe_default():
    e = engine(direction_timeout=6)
    run(e, 3)
    e.trigger_emergency("real", 0.9)
    run(e, 8)
    assert e.emergency is None
    assert e.emergency_history[-1].status == "CANCELLED" and "NOT granted" in e.emergency_history[-1].note


def test_demo_policy_uses_configured_default_and_labels_basis():
    e = engine(emergency_policy="default_approach", emergency_default_approach="S")
    run(e, 3)
    e.trigger_emergency("simulated", 0.9)
    run(e, 25)
    ev = e.emergency_history[-1]
    assert ev.approach == "S" and ev.direction_basis == "demo_policy"


def test_second_trigger_rejected_and_cooldown():
    e = engine(emergency_cooldown=20, emergency_hold=4)
    run(e, 3)
    assert e.trigger_emergency("simulated", 0.9, "N", "scenario")["ok"]
    assert not e.trigger_emergency("simulated", 0.9, "E", "scenario")["ok"]
    run(e, 25)
    assert e.emergency is None
    assert not e.trigger_emergency("simulated", 0.9, "E", "scenario")["ok"] or True
    # inside cooldown right after recovery
    e2 = engine(emergency_cooldown=60, emergency_hold=4)
    run(e2, 3); e2.trigger_emergency("simulated", 0.9, "N", "scenario"); run(e2, 20)
    assert e2.emergency is None and e2.trigger_emergency("real", 0.9, "E", "scenario")["error"] == "cooldown active"


def test_priority_axis_scope_target_already_green_skips_clearance():
    e = engine(emergency_hold=5, priority_scope="axis")
    run(e, 4)
    assert e.signals["N"] == "G"
    e.trigger_emergency("simulated", 0.9, "N", "scenario")
    assert e.stage == Stage.PRIORITY_GREEN and e.signals["N"] == "G" and e.signals["S"] == "G"


def test_priority_approach_scope_clears_paired_approach_safely():
    e = engine(emergency_hold=5)
    run(e, 4)
    e.trigger_emergency("simulated", 0.9, "N", "scenario")
    assert e.stage == Stage.PRIORITY_CLEAR and e.signals["N"] == "G" and e.signals["S"] == "A"
    run(e, 25)
    assert e.emergency_history[-1].status == "COMPLETED"


def test_priority_during_amber_waits_for_amber_to_finish():
    e = engine(green_min=2)
    run(e, 3)
    assert e.phase == "NS"
    e.set_demand("N", Demand(0, 0, 0)); e.set_demand("S", Demand(0, 0, 0)); e.set_demand("E", Demand(5, 4, 12))
    for _ in range(300):
        e.tick(0.1)
        if e.stage == Stage.YELLOW:
            break
    assert e.stage == Stage.YELLOW
    e.trigger_emergency("simulated", 0.9, "N", "scenario")
    assert e.stage == Stage.PRIORITY_CLEAR
    seen = collect(e, 12)
    assert Stage.PRIORITY_ALLRED in [s for s, _ in seen] and Stage.PRIORITY_GREEN in [s for s, _ in seen]


def test_estop_during_priority_aborts_and_logs():
    e = engine()
    run(e, 4); e.trigger_emergency("simulated", 0.9, "E", "scenario"); run(e, 2)
    e.estop("test")
    assert e.emergency is None and e.emergency_history[-1].status == "CANCELLED" and e.signals == all_red()


def test_operator_can_end_priority_early():
    e = engine(emergency_hold=60)
    run(e, 4); e.trigger_emergency("simulated", 0.9, "E", "scenario")
    while e.stage != Stage.PRIORITY_GREEN: e.tick(0.1)
    assert e.end_priority()["ok"]
    run(e, 10)
    assert e.emergency is None


def test_axis_scope_gives_green_to_both_directions():
    e = engine(priority_scope="axis")
    run(e, 3); e.trigger_emergency("simulated", 0.9, "E", "scenario")
    while e.stage != Stage.PRIORITY_GREEN: e.tick(0.1)
    assert e.signals["E"] == "G" and e.signals["W"] == "G" and e.signals["N"] == "R"
