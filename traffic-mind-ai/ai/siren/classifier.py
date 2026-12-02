"""Model loading with honest status. Classes: index 1 == siren, index 0 == road noise."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Tuple

import numpy as np

from . import features as F

SIREN_IDX = 1


class CNNClassifier:
    kind = "cnn"

    def __init__(self, path: Path) -> None:
        import torch
        from .model import SirenCNN
        ck = torch.load(str(path), map_location="cpu", weights_only=False)
        self.params = ck.get("params", F.PARAMS)
        if {k: self.params.get(k) for k in ("sr", "n_fft", "hop", "n_mels", "fmin", "fmax")} != \
                {k: F.PARAMS[k] for k in ("sr", "n_fft", "hop", "n_mels", "fmin", "fmax")}:
            raise RuntimeError("checkpoint preprocessing parameters differ from ai/siren/features.py; retrain the model")
        self.model = SirenCNN(F.N_MELS)
        self.model.load_state_dict(ck["state_dict"])
        self.model.eval()
        self._torch = torch

    def predict_window(self, y: np.ndarray) -> float:
        y = F.fix_length(y, int(F.WINDOW_S * F.SR))
        x = self._torch.from_numpy(F.logmel(y))[None, None]
        with self._torch.no_grad():
            p = self._torch.softmax(self.model(x), dim=1)[0, SIREN_IDX].item()
        return float(p)


class BaselineClassifier:
    kind = "baseline"

    def __init__(self, path: Path) -> None:
        import joblib
        bundle = joblib.load(path)
        self.model = bundle["model"]
        self.feature_source = bundle.get("feature_source", "unknown")
        if self.feature_source != "recomputed":
            raise RuntimeError("baseline was trained on the supplied CSV features, whose extraction settings are "
                               "not verified to match live preprocessing. Retrain with --features recomputed.")

    def predict_window(self, y: np.ndarray) -> float:
        y = F.fix_length(y, int(F.WINDOW_S * F.SR))
        v = F.clip_feature_vector(y)[None]
        return float(self.model.predict_proba(v)[0, SIREN_IDX])


def _meta(path: Path) -> Optional[dict]:
    p = path.with_suffix(".json")
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            return {"error": "metadata file unreadable"}
    return None


def load_best(models_dir: Path) -> Tuple[Optional[object], dict]:
    """Return (classifier|None, status). A model that is missing is never reported as loaded."""
    d = Path(models_dir) / "siren"
    status = {"loaded": False, "kind": None, "path": None, "metrics": None, "trained_by_user": None,
              "message": "", "candidates": {}}
    cnn, base = d / "cnn.pt", d / "baseline.joblib"
    status["candidates"] = {"cnn": cnn.exists(), "baseline": base.exists()}
    errors = []
    for cls, p in ((CNNClassifier, cnn), (BaselineClassifier, base)):
        if not p.exists():
            continue
        try:
            clf = cls(p)
            meta = _meta(p) or {}
            status.update(loaded=True, kind=clf.kind, path=str(p), metrics=meta.get("metrics"),
                          trained_by_user=True, message=f"{clf.kind} model loaded", meta=meta)
            return clf, status
        except Exception as exc:
            errors.append(f"{p.name}: {exc}")
    status["message"] = ("No siren model loaded. " + ("; ".join(errors) if errors else
                         "Run the siren setup/training workflow (see README, section 'Siren model')."))
    return None, status
