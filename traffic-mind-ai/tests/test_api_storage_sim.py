import time
import pytest
from fastapi.testclient import TestClient
from backend.app.config import Settings, ControlConfig, public_settings
from backend.app.hal import VirtualOutput, CombinedOutput
from backend.app.main import create_app
from backend.app.runtime import Runtime
from backend.app.signals import check_transition
from backend.app.storage import Storage
from simulation.engine import SCENARIOS, TrafficSim, compare, run_experiment


@pytest.fixture
def client(tmp_path):
    rt = Runtime(Settings(sim_speed=10), Storage(tmp_path / "t.db"))
    with TestClient(create_app(rt)) as c:
        time.sleep(0.6)
        c.rt = rt
        yield c


# ------------------------------------------------------------------ simulation
def test_simulation_is_deterministic():
    a, b = run_experiment("peak_hour", "adaptive", 200), run_experiment("peak_hour", "adaptive", 200)
    assert {k: v for k, v in a.items() if k != "series"} == {k: v for k, v in b.items() if k != "series"}


@pytest.mark.parametrize("sc", list(SCENARIOS))
def test_scenarios_run_and_report_measured_metrics(sc):
    r = compare(sc, 300)
    for kind in ("fixed", "adaptive"):
        m = r[kind]
        assert m["throughput"] > 0 and 0 <= m["signal_utilization"] <= 1 and m["max_wait_s"] >= m["avg_wait_s"]


def test_adaptive_beats_fixed_on_unbalanced_demand():
    r = compare("north_heavy", 600)
    assert r["adaptive"]["avg_wait_s"] < r["fixed"]["avg_wait_s"]
    assert r["adaptive"]["max_wait_s"] < r["fixed"]["max_wait_s"]
    assert r["adaptive"]["throughput"] >= r["fixed"]["throughput"]


def test_emergency_scenario_adaptive_gives_fast_priority():
    r = compare("emergency", 300)
    a = r["adaptive"]
    assert len(a["emergency_events"]) == 2 and all(e["status"] == "COMPLETED" for e in a["emergency_events"])
    assert all(e["response_time_s"] <= 12 for e in a["emergency_events"])
    assert a["emergency_avg_delay_s"] <= r["fixed"]["emergency_avg_delay_s"]


def test_engine_and_sim_never_emit_unsafe_transitions():
    from backend.app.controller import ControlEngine
    for sc in SCENARIOS:
        e = ControlEngine(ControlConfig()); s = TrafficSim(sc); prev = dict(e.signals)
        for _ in range(3000):
            out = s.step(0.1, e.signals); e.set_demands(out["demands"])
            for ev in out["events"]: e.trigger_emergency("simulated", .9, ev["approach"], "scenario")
            if out["emergency_departed"]: e.end_priority()
            e.tick(0.1)
            assert check_transition(prev, e.signals) is None; prev = dict(e.signals)
        assert not e.estopped


def test_virtual_and_combined_outputs_follow_engine_state(client):
    rt = client.rt
    time.sleep(1.0)
    st = client.get("/api/state").json()
    assert st["virtual"]["state"] == st["engine"]["signal_string"] or st["virtual"]["seq"] <= st["engine"]["sig_seq"]
    # direct HAL check
    v1, v2 = VirtualOutput(), VirtualOutput(); c = CombinedOutput([v1, v2])
    c.apply({"N": "G", "S": "G", "E": "R", "W": "R"}, 5)
    assert v1.status()["state"] == v2.status()["state"] == "GGRR"
    c.estop(); assert v1.status()["state"] == "RRRR"


# ------------------------------------------------------------------ API
def test_health_state_and_modes(client):
    assert client.get("/api/health").json()["ok"] is True
    s = client.get("/api/state").json()
    assert s["modes"]["output_mode"] == "virtual" and s["hardware"]["connected"] is False
    assert s["engine"]["explanation"] and s["input"]["source"] == "simulation"


def test_settings_validation_and_secret_not_exposed(client):
    r = client.put("/api/settings", json={"control": {"green_min": 50, "green_max": 10}})
    assert r.status_code == 422
    assert client.put("/api/settings", json={"control": {"yellow": 99}}).status_code == 422
    ok = client.put("/api/settings", json={"control": {"green_max": 40}, "supabase_service_key": "SECRET"})
    assert ok.status_code == 200 and client.get("/api/settings").json()["control"]["green_max"] == 40
    assert client.get("/api/settings").json()["supabase_service_key"] is None
    assert "SECRET" not in client.get("/api/settings").text and "SECRET" not in client.get("/api/system").text


def test_manual_override_estop_reset_flow(client):
    assert client.post("/api/control/manual", json={"phase": "bogus"}).status_code == 409
    assert client.post("/api/control/manual", json={"phase": "EW"}).status_code == 200
    assert client.post("/api/control/release").status_code == 200
    assert client.post("/api/control/estop").status_code == 200
    s = client.get("/api/state").json()["engine"]
    assert s["estop"] and s["signal_string"] == "RRRR" and s["mode"] == "ESTOP"
    assert client.post("/api/control/manual", json={"phase": "NS"}).status_code == 409
    assert client.post("/api/emergency/trigger", json={"approach": "N"}).status_code == 409
    assert client.post("/api/control/reset").status_code == 200
    assert client.post("/api/control/reset").status_code == 409


def test_emergency_api_direction_flow(client):
    assert client.post("/api/emergency/trigger", json={"approach": "Q"}).status_code == 422
    assert client.post("/api/emergency/direction", json={"approach": "N"}).status_code == 409   # nothing pending
    r = client.post("/api/emergency/trigger", json={"confidence": 0.9})
    assert r.status_code == 200 and r.json()["event"]["status"] == "AWAITING_DIRECTION"
    assert client.post("/api/emergency/direction", json={"approach": "W"}).status_code == 200
    deadline = time.time() + 12
    while time.time() < deadline:
        if client.get("/api/emergency/history").json()["active"] is None: break
        time.sleep(0.3)
    hist = client.get("/api/emergency/history").json()["history"]
    assert hist and hist[0]["approach"] == "W" and hist[0]["status"] == "COMPLETED"


def test_unknown_fields_rejected(client):
    assert client.post("/api/control/manual", json={"phase": "NS", "evil": 1}).status_code == 422


def test_experiment_api_persists_and_validates(client):
    assert client.post("/api/experiments/run", json={"scenario": "nope", "duration": 100}).status_code == 422
    assert client.post("/api/experiments/run", json={"scenario": "balanced", "duration": 5}).status_code == 422
    r = client.post("/api/experiments/run", json={"scenario": "balanced", "duration": 120}).json()
    assert r["fixed"]["controller"] == "fixed" and r["adaptive"]["controller"] == "adaptive"
    assert len(client.get("/api/experiments").json()) == 2


def test_websocket_streams_state_and_events(client):
    with client.websocket_connect("/ws") as ws:
        first = ws.receive_json()
        assert first["type"] == "state" and "engine" in first and "hardware" in first
        types = {ws.receive_json()["type"] for _ in range(8)}
        assert "state" in types
        client.post("/api/control/estop")
        seen = False
        for _ in range(40):
            m = ws.receive_json()
            if m["type"] == "event" and m["event"]["type"] == "estop": seen = True; break
        assert seen


def test_camera_and_audio_errors_are_explicit(client):
    r = client.post("/api/camera/start", json={"file": "missing.mp4"})
    assert r.status_code == 404
    assert client.post("/api/camera/start", json={}).status_code == 422
    assert client.post("/api/audio/start", json={"file": "missing.wav"}).status_code == 404
    st = client.get("/api/audio/status").json()
    assert st["model"]["loaded"] is False                       # never presented as loaded
    assert client.post("/api/camera/upload", files={"file": ("x.exe", b"abc")}).status_code == 415
    assert client.post("/api/audio/upload", files={"file": ("x.mp3", b"abc")}).status_code == 415


def test_hardware_endpoints_without_arduino(client):
    hw = client.get("/api/hardware/status").json()
    assert hw["connected"] is False and hw["physical_state"] is None
    assert "ports" in client.get("/api/hardware/ports").json()


def test_camera_mode_without_detections_falls_back_to_fixed_timer(client):
    client.put("/api/settings", json={"input_source": "camera"})
    time.sleep(1.2)
    s = client.get("/api/state").json()
    assert s["engine"]["data_ok"] is False and s["input"]["ok"] is False and s["input"]["source"] == "camera"


def test_demo_start_stop(client):
    assert client.post("/api/demo/start").status_code == 200
    time.sleep(0.5)
    assert client.get("/api/demo").json()["running"] is True
    assert client.post("/api/demo/start").status_code == 409
    assert client.post("/api/demo/stop").status_code == 200
    assert client.get("/api/demo").json()["running"] is False


def test_arduino_selected_without_port_keeps_simulation_and_shows_disconnected(tmp_path):
    rt = Runtime(Settings(output_mode="arduino"), Storage(tmp_path / "t.db"))
    with TestClient(create_app(rt)) as c:
        time.sleep(0.5)
        s = c.get("/api/state").json()
        assert s["hardware"]["connected"] is False and s["engine"]["stage"] in ("ALL_RED", "GREEN")


def test_arduino_missing_port_is_reported_not_faked(tmp_path):
    rt = Runtime(Settings(output_mode="both", serial_port="/dev/does-not-exist"), Storage(tmp_path / "t.db"))
    with TestClient(create_app(rt)) as c:
        time.sleep(1.2)
        h = c.get("/api/hardware/status").json()
        assert h["connected"] is False and h["physical_state"] is None and h["error"]


# ------------------------------------------------------------------ storage / config
def test_storage_roundtrip_and_filters(tmp_path):
    s = Storage(tmp_path / "e.db")
    s.add_event("a", "one", "info", "real"); s.add_event("b", "two", "critical", "simulated", data={"k": 1})
    assert [e["type"] for e in s.events()] == ["b", "a"]
    assert s.events(origin="real")[0]["message"] == "one" and s.events(severity="critical")[0]["data"] == {"k": 1}
    assert s.event_counts() == {"a": 1, "b": 1}
    s.add_emergency({"origin": "real", "approach": "N"}); assert s.emergencies()[0]["approach"] == "N"
    s.save_experiment("balanced", "fixed", 60, {}, {"x": 1}); assert s.experiments("balanced")[0]["metrics"] == {"x": 1}
    s.close()
    s2 = Storage(tmp_path / "e.db"); assert len(s2.events()) == 2            # persisted across restart


def test_cloud_sync_disabled_without_credentials_and_never_blocks(tmp_path):
    s = Storage(tmp_path / "c.db")
    assert s.cloud.status()["enabled"] is False
    t0 = time.time(); [s.add_event("x", "y") for _ in range(200)]
    assert time.time() - t0 < 5


def test_runtime_config_persistence_excludes_secret(tmp_path, monkeypatch):
    import backend.app.config as C
    monkeypatch.setattr(C, "DATA_DIR", tmp_path); monkeypatch.setattr(C, "RUNTIME_CONFIG", tmp_path / "rc.json")
    st = Settings(supabase_service_key="TOPSECRET", scenario="peak_hour")
    C.save_settings(st)
    assert "TOPSECRET" not in (tmp_path / "rc.json").read_text()
    assert C.load_settings().scenario == "peak_hour"
    assert public_settings(st)["supabase_service_key"] is None


def test_env_overrides(monkeypatch, tmp_path):
    import backend.app.config as C
    monkeypatch.setattr(C, "RUNTIME_CONFIG", tmp_path / "none.json")
    monkeypatch.setenv("TM_PORT", "9123"); monkeypatch.setenv("TM_OUTPUT_MODE", "both")
    s = C.load_settings(); assert s.port == 9123 and s.output_mode == "both"
    monkeypatch.setenv("TM_OUTPUT_MODE", "bogus")
    with pytest.raises(Exception): C.load_settings()
