"""Audio preprocessing shared by training AND live inference (single source of truth)."""
from __future__ import annotations

from typing import Iterator, List

import numpy as np

SR = 16000
N_FFT = 1024
HOP = 256
N_MELS = 64
FMIN = 50
FMAX = 8000
WINDOW_S = 2.0
DB_RANGE = 80.0
N_MFCC_FEATURES = 21

FEATURE_NAMES: List[str] = [f"mfcc{i + 1}" for i in range(N_MFCC_FEATURES)] + [
    "chroma_stft", "spectral_centroid", "spectral_bandwidth", "spectral_rolloff", "zero_crossing_rate"]

PARAMS = {"sr": SR, "n_fft": N_FFT, "hop": HOP, "n_mels": N_MELS, "fmin": FMIN, "fmax": FMAX,
          "window_s": WINDOW_S, "db_range": DB_RANGE}


def load_audio(path: str, sr: int = SR) -> np.ndarray:
    """Load any WAV as mono float32 at `sr`."""
    import soundfile as sf
    y, file_sr = sf.read(path, dtype="float32", always_2d=True)
    y = y.mean(axis=1)
    if file_sr != sr:
        import librosa
        y = librosa.resample(y, orig_sr=file_sr, target_sr=sr)
    return np.ascontiguousarray(y, dtype=np.float32)


def fix_length(y: np.ndarray, n: int) -> np.ndarray:
    if len(y) >= n:
        return y[:n]
    return np.pad(y, (0, n - len(y)))


def logmel(y: np.ndarray, sr: int = SR) -> np.ndarray:
    """Log-Mel spectrogram scaled to [0, 1] with a FIXED dB range (no per-clip statistics, so
    training and streaming inference see identical scaling). Shape: (N_MELS, frames)."""
    import librosa
    mel = librosa.feature.melspectrogram(y=y, sr=sr, n_fft=N_FFT, hop_length=HOP, n_mels=N_MELS,
                                         fmin=FMIN, fmax=FMAX, power=2.0)
    db = librosa.power_to_db(mel, ref=1.0, amin=1e-10, top_db=None)
    db = np.clip(db, -DB_RANGE, 0.0)
    return ((db + DB_RANGE) / DB_RANGE).astype(np.float32)


def mfcc(y: np.ndarray, sr: int = SR, n: int = 13) -> np.ndarray:
    import librosa
    return librosa.feature.mfcc(y=y, sr=sr, n_mfcc=n, n_fft=N_FFT, hop_length=HOP, n_mels=N_MELS,
                                fmin=FMIN, fmax=FMAX)


def clip_feature_vector(y: np.ndarray, sr: int = SR) -> np.ndarray:
    """26 clip-level features mirroring the supplied dataset CSV *schema* (21 MFCC, chroma,
    centroid, bandwidth, roll-off, ZCR; means over time). Computed by us so inference matches training."""
    import librosa
    m = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=N_MFCC_FEATURES, n_fft=N_FFT, hop_length=HOP).mean(axis=1)
    chroma = librosa.feature.chroma_stft(y=y, sr=sr, n_fft=N_FFT, hop_length=HOP).mean()
    cent = librosa.feature.spectral_centroid(y=y, sr=sr, n_fft=N_FFT, hop_length=HOP).mean()
    bw = librosa.feature.spectral_bandwidth(y=y, sr=sr, n_fft=N_FFT, hop_length=HOP).mean()
    roll = librosa.feature.spectral_rolloff(y=y, sr=sr, n_fft=N_FFT, hop_length=HOP).mean()
    zcr = librosa.feature.zero_crossing_rate(y, frame_length=N_FFT, hop_length=HOP).mean()
    return np.concatenate([m, [chroma, cent, bw, roll, zcr]]).astype(np.float32)


def windows(y: np.ndarray, sr: int = SR, window_s: float = WINDOW_S, hop_s: float = 1.0) -> Iterator[np.ndarray]:
    """Fixed-length windows (clips shorter than a window are zero-padded to one window)."""
    n, h = int(window_s * sr), int(hop_s * sr)
    if len(y) <= n:
        yield fix_length(y, n)
        return
    for start in range(0, len(y) - n + 1, h):
        yield y[start:start + n]
