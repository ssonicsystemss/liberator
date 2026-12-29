"""Ensembling of time-aligned vocal estimates (all estimates are sample-aligned to the source).

Methods:
  avg_wave   : (weighted) waveform average. Phase-safe because estimates are aligned and in phase.
  max_spec   : per-bin max magnitude, phase of the louder estimate (UVR "Max Spec": fuller, more bleed).
  min_spec   : per-bin min magnitude (less bleed, can sound thin).
  band_split : frequency-dependent selection: estimate A below crossover, B above (zero-phase STFT split).
"""
from __future__ import annotations

import numpy as np
import librosa

N_FFT, HOP = 2048, 512


def _stft(x):
    return np.stack([librosa.stft(c, n_fft=N_FFT, hop_length=HOP) for c in x])


def _istft(X, n):
    return np.stack([librosa.istft(c, hop_length=HOP, n_fft=N_FFT, length=n) for c in X]).astype(np.float32)


def ensemble(ests: list[np.ndarray], method: str = "avg_wave", weights: list[float] | None = None,
             crossover_hz: float = 4000.0, sr: int = 44100) -> np.ndarray:
    n = min(e.shape[-1] for e in ests)
    ests = [e[..., :n] for e in ests]
    w = np.asarray(weights if weights else [1.0] * len(ests), dtype=np.float64)
    w = w / w.sum()
    if method == "avg_wave":
        return sum(wi * e for wi, e in zip(w, ests)).astype(np.float32)
    S = [_stft(e) for e in ests]
    if method in ("max_spec", "min_spec"):
        mags = np.stack([np.abs(s) for s in S])
        idx = np.argmax(mags, 0) if method == "max_spec" else np.argmin(mags, 0)
        out = np.take_along_axis(np.stack(S), idx[None], 0)[0]
        return _istft(out, n)
    if method == "band_split":
        if len(S) != 2:
            raise ValueError("band_split needs exactly two estimates (low, high)")
        f = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
        x = np.clip((f - crossover_hz * 0.8) / (crossover_hz * 0.4), 0, 1)[None, :, None]  # smooth crossfade
        return _istft(S[0] * (1 - x) + S[1] * x, n)
    raise ValueError(method)
