import numpy as np
import pytest
from ai.vehicle.detector import Detection, filter_detections, resize_max_width, VehicleDetector
from ai.vehicle.tracker import IoUTracker, iou
from ai.vehicle.zones import assign_approach, point_in_polygon, zone_demand
from backend.app.config import VisionConfig, SirenConfig
from tests.support.synth import siren_clip, road_clip, make_dataset, SR


# ------------------------------------------------------------------ vehicle
def test_filter_keeps_only_vehicle_classes_above_threshold():
    boxes = [[0, 0, 10, 10]] * 5
    out = filter_detections(boxes, [0.9, 0.9, 0.2, 0.8, 0.9], [2, 0, 3, 5, 7], 0.3)
    assert [d.cls for d in out] == ["car", "bus", "truck"]      # person(0) and low-confidence motorcycle dropped


def test_resize_preserves_aspect_and_small_frames_untouched():
    big = np.zeros((1080, 1920, 3), np.uint8)
    r = resize_max_width(big, 960)
    assert r.shape[:2] == (540, 960)
    small = np.zeros((100, 200, 3), np.uint8)
    assert resize_max_width(small, 960) is small


def test_iou_and_tracker_keeps_ids_and_detects_stationary():
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0 and iou((0, 0, 1, 1), (5, 5, 6, 6)) == 0.0
    tk = IoUTracker(min_hits=2, stationary_px=4)
    ids = set()
    tr = []
    for i in range(30):
        t = i * 0.1
        tr = tk.update([Detection(300, 40, 340, 90, .9, "car"), Detection(100 + i * 8, 200, 140 + i * 8, 240, .9, "car")], t)
        ids |= {x.id for x in tr}
    assert len(ids) == 2
    by_x = sorted(tr, key=lambda x: x.det.x1)
    static = [x for x in tr if x.det.x1 == 300][0]
    moving = [x for x in tr if x.det.x1 != 300][0]
    assert static.stationary_for(2.9) > 1.5 and moving.stationary_for(2.9) == 0.0


def test_tracker_drops_lost_tracks():
    tk = IoUTracker(max_age=0.5)
    tk.update([Detection(0, 0, 10, 10, .9, "car")], 0.0)
    tk.update([], 2.0)
    assert not tk.tracks


def test_point_in_polygon_and_zone_assignment():
    z = VisionConfig().zones
    assert point_in_polygon(0.5, 0.2, z["N"]) and not point_in_polygon(0.5, 0.8, z["N"])
    assert assign_approach(320, 100, 640, 480, z) == "N"
    assert assign_approach(320, 400, 640, 480, z) == "S"
    assert assign_approach(560, 240, 640, 480, z) == "E" and assign_approach(80, 240, 640, 480, z) == "W"
    assert assign_approach(320, 240, 640, 480, z) is None


def test_zone_demand_counts_and_queue():
    tk = IoUTracker(stationary_px=4)
    tr = []
    for i in range(30):
        tr = tk.update([Detection(300, 40, 340, 90, .9, "car"), Detection(100 + i * 4, 230, 140 + i * 4, 260, .9, "bus")], i * 0.1)
    d = zone_demand(tr, 2.9, 640, 480, VisionConfig().zones)
    assert d["N"].count == 1 and d["N"].queue == 1 and d["N"].source == "camera"


def test_detector_reports_missing_weights_honestly(tmp_path):
    det = VehicleDetector(str(tmp_path / "nope.pt"))
    st = det.status()
    assert st["loaded"] is False and st["weights_exist"] is False
    assert det.load() is False and "not found" in det.error
    with pytest.raises(RuntimeError):
        det.detect(np.zeros((64, 64, 3), np.uint8))


# ------------------------------------------------------------------ siren
def test_logmel_shape_range_and_fixed_scaling():
    from ai.siren import features as F
    y = siren_clip(2.0)
    m = F.logmel(y)
    assert m.shape == (F.N_MELS, 1 + len(y) // F.HOP) and 0.0 <= m.min() and m.max() <= 1.0
    # fixed scaling: quieter signal must produce lower values (no per-clip normalisation)
    assert F.logmel(y * 0.01).mean() < m.mean()


def test_feature_vector_has_26_named_features():
    from ai.siren import features as F
    v = F.clip_feature_vector(siren_clip(2.0))
    assert v.shape == (26,) and len(F.FEATURE_NAMES) == 26 and np.isfinite(v).all()


def test_windows_cover_and_pad_short_clips():
    from ai.siren import features as F
    ws = list(F.windows(np.zeros(SR * 5, np.float32)))
    assert len(ws) == 4 and all(len(w) == SR * 2 for w in ws)
    short = list(F.windows(np.ones(SR // 2, np.float32)))
    assert len(short) == 1 and len(short[0]) == SR * 2


def test_confirmation_filter_needs_consecutive_windows_and_cooldown():
    from ai.siren.runtime import ConfirmationFilter
    f = ConfirmationFilter(0.8, 1.0, 3, 10.0)
    assert [f.update(p, i * .5)["confirmed"] for i, p in enumerate([.99, .99, .1, .99, .99])] == [False] * 5   # streak broken
    f = ConfirmationFilter(0.8, 1.0, 3, 10.0)
    res = [f.update(.95, i * .5)["confirmed"] for i in range(5)]
    assert res == [False, False, True, False, False]            # fires once; streak reset
    assert f.update(.95, 3.0)["cooldown"] is True
    f2 = ConfirmationFilter(0.8, 1.0, 1, 10.0)
    assert f2.update(.99, 0)["confirmed"] and not f2.update(.99, 1)["confirmed"] and f2.update(.99, 11)["confirmed"]


def test_single_noisy_spike_never_triggers_with_default_config():
    from ai.siren.runtime import ConfirmationFilter
    c = SirenConfig()
    f = ConfirmationFilter(c.threshold, c.ema_alpha, c.confirm_windows, c.cooldown_s)
    probs = [0.02] * 10 + [1.0] + [0.02] * 10
    assert not any(f.update(p, i * c.hop_s)["confirmed"] for i, p in enumerate(probs))


def test_model_status_is_honest_when_missing(tmp_path):
    from ai.siren.classifier import load_best
    clf, st = load_best(tmp_path)
    assert clf is None and st["loaded"] is False and "No siren model loaded" in st["message"]


def test_runtime_without_model_never_reports_probability(tmp_path):
    from ai.siren.runtime import SirenRuntime
    rt = SirenRuntime(SirenConfig(), None, {"loaded": False})
    res = rt.process_window(siren_clip(2.0), 0.0)
    assert res["siren_prob"] is None and res["model_loaded"] is False and res["confirmed"] is False


def test_train_split_has_no_leakage_and_dedups(tmp_path):
    from training.siren_data import build_manifest, drop_duplicates, split_groups, assert_no_leakage
    import shutil
    make_dataset(tmp_path, 20)
    shutil.copy(tmp_path / "audio/siren/siren_000.wav", tmp_path / "audio/siren/siren_dup.wav")
    items = build_manifest(tmp_path)
    items, dups = drop_duplicates(items)
    assert len(dups) == 1
    parts = split_groups(items, seed=1)
    assert sum(len(v) for v in parts.values()) == len(items)
    assert_no_leakage(parts)
    for k in ("train", "val", "test"):
        assert {i["label"] for i in parts[k]} == {0, 1}
    # deterministic
    assert [i["path"] for i in split_groups(items, seed=1)["test"]] == [i["path"] for i in parts["test"]]
    # leakage detector actually fires
    parts["val"].append(dict(parts["train"][0]))
    with pytest.raises(AssertionError):
        assert_no_leakage(parts)


def test_metrics_are_computed_not_invented():
    from training.common import classification_metrics
    m = classification_metrics([1, 1, 0, 0], [0.9, 0.4, 0.2, 0.6])
    assert m["confusion_matrix"]["matrix"] == [[1, 1], [1, 1]] and m["accuracy"] == 0.5
    assert m["false_positive_rate"] == 0.5 and m["roc_auc"] == 0.75
    assert classification_metrics([1, 1], [0.9, 0.8])["roc_auc"] is None      # undefined, not faked


def test_training_scripts_run_end_to_end_on_synthetic_data(tmp_path):
    """Pipeline smoke test only - synthetic tones prove the code path, NOT model quality."""
    from training import siren_train_baseline, siren_train_cnn
    from ai.siren.classifier import load_best
    make_dataset(tmp_path / "d", 14)
    m, r = tmp_path / "m", tmp_path / "r"
    assert siren_train_baseline.main(["--dest", str(tmp_path / "d"), "--models-dir", str(m), "--reports-dir", str(r), "--max-windows", "1", "--trees", "20"]) == 0
    assert siren_train_cnn.main(["--dest", str(tmp_path / "d"), "--models-dir", str(m), "--reports-dir", str(r), "--epochs", "2", "--max-windows", "1"]) == 0
    clf, st = load_best(m)
    assert st["loaded"] and st["kind"] == "cnn"
    p_s, p_r = clf.predict_window(siren_clip(2)), clf.predict_window(road_clip(2))
    assert 0 <= p_s <= 1 and 0 <= p_r <= 1
    assert (r / "siren_cnn_report.json").exists() and (r / "siren_baseline_confusion.png").exists()


def test_baseline_trained_on_csv_features_is_refused_at_runtime(tmp_path):
    import joblib
    from ai.siren.classifier import BaselineClassifier
    joblib.dump({"model": object(), "feature_source": "csv"}, tmp_path / "baseline.joblib")
    with pytest.raises(RuntimeError):
        BaselineClassifier(tmp_path / "baseline.joblib")
