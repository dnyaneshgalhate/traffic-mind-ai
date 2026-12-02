"""Window extraction with on-disk cache (same preprocessing functions as live inference)."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import List, Tuple

import numpy as np

from ai.siren import features as F


def pick_windows(y: np.ndarray, max_windows: int) -> List[np.ndarray]:
    """Deterministic, evenly spaced 2 s windows (hop 1 s candidates), at most `max_windows`."""
    ws = list(F.windows(y, F.SR, F.WINDOW_S, 1.0))
    if len(ws) <= max_windows:
        return ws
    idx = np.linspace(0, len(ws) - 1, max_windows).round().astype(int)
    return [ws[i] for i in sorted(set(idx.tolist()))]


def build(items: List[dict], kind: str, max_windows: int, cache_dir: Path, tag: str,
          progress: bool = True) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (X, y, clip_index). kind: 'logmel' -> (N,64,126) fp16, 'feat' -> (N,26) fp32."""
    key = hashlib.md5((kind + tag + str(max_windows) + "".join(sorted(i["path"] for i in items))).encode()).hexdigest()[:12]
    cache = Path(cache_dir) / f"{kind}_{key}.npz"
    if cache.exists():
        z = np.load(cache)
        return z["X"], z["y"], z["clip"]
    X, ys, clips = [], [], []
    for n, it in enumerate(items):
        y = F.load_audio(it["path"])
        for w in pick_windows(y, max_windows):
            X.append(F.logmel(w).astype(np.float16) if kind == "logmel" else F.clip_feature_vector(w))
            ys.append(it["label"]); clips.append(n)
        if progress and (n + 1) % 100 == 0:
            print(f"  [{tag}] {n + 1}/{len(items)} clips", flush=True)
    X, ys, clips = np.stack(X), np.array(ys), np.array(clips)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, X=X, y=ys, clip=clips)
    return X, ys, clips


def clip_level(prob: np.ndarray, y: np.ndarray, clip: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Mean window probability per clip."""
    ids = np.unique(clip)
    return (np.array([prob[clip == i].mean() for i in ids]), np.array([y[clip == i][0] for i in ids]))
