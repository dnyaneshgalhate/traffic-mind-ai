"""Experiment A - baseline classifier on the 26 clip-level audio features (scikit-learn).

--features recomputed (default): features are computed by OUR code (ai/siren/features.py) from the WAVs
   on 2 s windows - identical to live inference, so the resulting model is usable by the application.
--features csv: trains on the dataset's supplied CSV features for reporting/comparison only. The CSV's
   extraction settings are not verified to match live preprocessing, so this model is NOT loaded at runtime.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ai.siren import features as F

from .common import ROOT, classification_metrics, now_iso, save_confusion_png, seed_everything, write_json
from .siren_data import build_manifest, drop_duplicates, split_groups
from .siren_prep import build, clip_level


def load_csv_features(dest: Path):
    X, y = [], []
    for fname, label in (("Ambulance_final.csv", 1), ("Road_final.csv", 0)):
        p = dest / "raw" / fname
        if not p.exists():
            raise SystemExit(f"{p} not found - run siren_setup_dataset first")
        with open(p, newline="", encoding="utf-8-sig") as f:
            rd = csv.reader(f)
            header = next(rd)
            rows = [r for r in rd if len(r) == len(header)]
        num = []
        for i in range(len(header)):
            try:
                [float(r[i]) for r in rows]; num.append(i)
            except ValueError:
                pass
        print(f"  {fname}: {len(rows)} rows, numeric columns = {len(num)}")
        X.append(np.array([[float(r[i]) for i in num] for r in rows], dtype=np.float32)); y += [label] * len(rows)
    n = {x.shape[1] for x in X}
    if len(n) != 1:
        raise SystemExit(f"CSV files have different numeric column counts: {[x.shape[1] for x in X]}; inspect them manually")
    return np.concatenate(X), np.array(y)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", default=str(ROOT / "data" / "siren"))
    ap.add_argument("--models-dir", default=str(ROOT / "models"))
    ap.add_argument("--reports-dir", default=str(ROOT / "reports"))
    ap.add_argument("--features", choices=["recomputed", "csv"], default="recomputed")
    ap.add_argument("--max-windows", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--trees", type=int, default=300)
    ap.add_argument("--group-regex")
    a = ap.parse_args(argv)
    seed_everything(a.seed)
    dest, reports = Path(a.dest), Path(a.reports_dir)
    t0 = time.time()
    split_info: dict = {}
    if a.features == "csv":
        print("Training on supplied CSV features (row-level split; no source IDs available)")
        X, y = load_csv_features(dest)
        from sklearn.model_selection import train_test_split
        Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=a.seed)
        clip_te = None
        split_info = {"level": "row", "train": len(ytr), "test": len(yte)}
    else:
        items = build_manifest(dest, a.group_regex)
        if not items:
            raise SystemExit(f"No audio under {dest}/audio - run siren_setup_dataset first")
        items, dups = drop_duplicates(items)
        parts = split_groups(items, a.seed)
        split_info = {"level": "clip/group", "duplicates_removed": len(dups), **{k: len(v) for k, v in parts.items()}}
        cache = dest / "cache"
        print("Extracting window features (cached) ...")
        Xtr, ytr, _ = build(parts["train"], "feat", a.max_windows, cache, "train")
        Xva, yva, _ = build(parts["val"], "feat", a.max_windows, cache, "val")
        Xte, yte, clip_te = build(parts["test"], "feat", a.max_windows, cache, "test")
        Xtr, ytr = np.concatenate([Xtr, Xva]), np.concatenate([ytr, yva])  # val folded in for the final fit (no early stopping here)
    model = make_pipeline(StandardScaler(), RandomForestClassifier(n_estimators=a.trees, n_jobs=-1, random_state=a.seed,
                                                                    class_weight="balanced"))
    model.fit(Xtr, ytr)
    prob = model.predict_proba(Xte)[:, 1]
    win = classification_metrics(yte, prob)
    clip = None
    if clip_te is not None:
        cp, cy = clip_level(prob, yte, clip_te)
        clip = classification_metrics(cy, cp)
    # latency: feature extraction + prediction for one 2 s window (what the live pipeline does)
    latency = None
    if a.features == "recomputed":
        y0 = np.random.RandomState(0).randn(int(F.SR * F.WINDOW_S)).astype(np.float32) * 0.1
        F.clip_feature_vector(y0)
        ts = []
        for _ in range(20):
            s = time.perf_counter(); model.predict_proba(F.clip_feature_vector(y0)[None]); ts.append((time.perf_counter() - s) * 1000)
        latency = {"median_ms_per_window": float(np.median(ts)), "includes": "feature extraction + prediction"}
    models_dir = Path(a.models_dir) / "siren"
    models_dir.mkdir(parents=True, exist_ok=True)
    name = "baseline" if a.features == "recomputed" else "baseline_csv"
    joblib.dump({"model": model, "feature_source": a.features, "feature_names": F.FEATURE_NAMES}, models_dir / f"{name}.joblib")
    report = {"experiment": "A-baseline", "features": a.features, "trained_at": now_iso(), "seed": a.seed,
              "split": split_info, "test_window_level": win, "test_clip_level": clip, "latency": latency,
              "model": f"StandardScaler + RandomForest({a.trees}, balanced)", "train_seconds": round(time.time() - t0, 1),
              "runtime_usable": a.features == "recomputed",
              "caveats": ["No recording-source IDs in the dataset: clip-level split only."] +
                         (["CSV extraction settings unverified vs live preprocessing: report only, not loaded by the app."]
                          if a.features == "csv" else [])}
    write_json(models_dir / f"{name}.json", {"metrics": clip or win, **{k: report[k] for k in ("trained_at", "seed", "features", "split")}})
    write_json(reports / f"siren_{name}_report.json", report)
    save_confusion_png((clip or win)["confusion_matrix"]["matrix"], reports / f"siren_{name}_confusion.png", f"{name} (test)")
    best = clip or win
    print(f"\nTEST  acc={best['accuracy']:.4f}  prec={best['precision']:.4f}  rec={best['recall']:.4f}  "
          f"f1={best['f1']:.4f}  auc={best['roc_auc']}  FPR={best['false_positive_rate']}")
    print(f"Saved {models_dir / (name + '.joblib')}  report: {reports / ('siren_' + name + '_report.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
