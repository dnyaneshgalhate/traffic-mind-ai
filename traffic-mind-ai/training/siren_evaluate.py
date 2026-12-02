"""Re-evaluate a saved siren model on the (deterministic) test split."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from ai.siren.classifier import BaselineClassifier, CNNClassifier

from .common import ROOT, classification_metrics, write_json
from .siren_data import build_manifest, drop_duplicates, split_groups
from .siren_prep import clip_level


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", choices=["cnn", "baseline"], default="cnn")
    ap.add_argument("--dest", default=str(ROOT / "data" / "siren"))
    ap.add_argument("--models-dir", default=str(ROOT / "models"))
    ap.add_argument("--reports-dir", default=str(ROOT / "reports"))
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--max-windows", type=int, default=6)
    a = ap.parse_args(argv)
    d = Path(a.models_dir) / "siren"
    clf = CNNClassifier(d / "cnn.pt") if a.model == "cnn" else BaselineClassifier(d / "baseline.joblib")
    items, _ = drop_duplicates(build_manifest(Path(a.dest)))
    parts = split_groups(items, a.seed)
    cache = Path(a.dest) / "cache"
    from ai.siren import features as F
    from .siren_prep import pick_windows
    probs, ys, clips = [], [], []
    for n, it in enumerate(parts["test"]):
        for w in pick_windows(F.load_audio(it["path"]), a.max_windows):
            probs.append(clf.predict_window(w)); ys.append(it["label"]); clips.append(n)
    probs, ys, clips = np.array(probs), np.array(ys), np.array(clips)
    cp, cy = clip_level(probs, ys, clips)
    rep = {"model": a.model, "window_level": classification_metrics(ys, probs), "clip_level": classification_metrics(cy, cp)}
    write_json(Path(a.reports_dir) / f"siren_{a.model}_evaluation.json", rep)
    m = rep["clip_level"]
    print(f"clip-level: acc={m['accuracy']:.4f} prec={m['precision']:.4f} rec={m['recall']:.4f} f1={m['f1']:.4f} auc={m['roc_auc']} FPR={m['false_positive_rate']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
