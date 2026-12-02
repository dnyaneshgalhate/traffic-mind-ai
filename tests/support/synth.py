"""Synthetic audio for PIPELINE tests only (NOT used for any reported metric)."""
from pathlib import Path
import numpy as np
import soundfile as sf

SR = 16000

def siren_clip(seconds=3.0, f0=700, depth=400, rate=0.7, noise=0.05, seed=0):
    rs = np.random.RandomState(seed)
    t = np.arange(int(SR * seconds)) / SR
    phase = 2 * np.pi * np.cumsum(f0 + depth * np.sin(2 * np.pi * rate * t)) / SR
    return (0.5 * np.sin(phase) + noise * rs.randn(len(t))).astype(np.float32)

def road_clip(seconds=3.0, seed=0):
    rs = np.random.RandomState(seed)
    n = int(SR * seconds)
    x = rs.randn(n).astype(np.float32)
    x = np.convolve(x, np.ones(8) / 8, mode="same") * 0.3  # low-passed rumble
    return x.astype(np.float32)

def make_dataset(dest: Path, n_each=24):
    for i in range(n_each):
        for sub, clip in (("siren", siren_clip(3 + (i % 3), 600 + 20 * i, 300 + 5 * i, 0.5 + 0.02 * i, seed=i)),
                          ("road", road_clip(3 + (i % 3), seed=100 + i))):
            p = Path(dest) / "audio" / sub
            p.mkdir(parents=True, exist_ok=True)
            sf.write(p / f"{sub}_{i:03d}.wav", clip, SR)
