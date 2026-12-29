"""LIBERATOR PURIFY — reduce residual instrumental bleed in an already-separated vocal.

Three candidate methods (evaluated in Experiment 3; only validated ones are enabled by modes):
  secondary_pass         : run a second, different vocal model on the separated vocal.
  spectral_bleed_suppress: soft TF mask that attenuates bins where the residual instrumental dominates
                           and the vocal is weak relative to its own local level.
  gap_expander           : gentle downward expansion between phrases (bleed is most audible there).
All are STFT/gain-domain with exact length, so alignment is preserved.
"""
from __future__ import annotations

import numpy as np
import librosa
from scipy.ndimage import uniform_filter1d
from scipy.signal import fftconvolve

from .separate import separate

N_FFT, HOP = 2048, 512


def secondary_pass(vocal: np.ndarray, sr: int, model: str) -> tuple[np.ndarray, dict]:
    r = separate(vocal, sr, model)
    return r["vocals"], {"applied": True, "model": model, "seconds": r["seconds"]}


def spectral_bleed_suppress(vocal: np.ndarray, inst: np.ndarray, sr: int, strength: float = 1.0,
                            floor_db: float = -12.0) -> tuple[np.ndarray, dict]:
    """Wiener-like post-mask. For each TF bin: m = V^2 / (V^2 + strength * I_leak^2), where I_leak is the
    instrumental magnitude scaled by the measured leakage coupling (median V/I ratio in bins the vocal model
    considered non-vocal). Gains are floored at floor_db (never fully zeroed -> no musical-noise holes)
    and smoothed over 3 frames x 3 bins."""
    V = np.stack([librosa.stft(c, n_fft=N_FFT, hop_length=HOP) for c in vocal])
    I = np.stack([librosa.stft(c, n_fft=N_FFT, hop_length=HOP) for c in inst])
    Vm, Im = np.abs(V).mean(0), np.abs(I).mean(0)
    # leakage coupling: in bins where the instrumental is much stronger than the vocal, how much of it leaks?
    dom = Im > 10 * Vm + 1e-8
    if dom.sum() < 100:
        return vocal, {"applied": False, "reason": "no instrument-dominated bins"}
    coupling = float(np.median(Vm[dom] / (Im[dom] + 1e-9)))
    leak = coupling * Im
    m = Vm**2 / (Vm**2 + strength * leak**2 + 1e-12)
    m = uniform_filter1d(uniform_filter1d(m, 3, axis=0), 3, axis=1)
    g = np.maximum(m, 10 ** (floor_db / 20))
    y = np.stack([librosa.istft(c * g, hop_length=HOP, n_fft=N_FFT, length=vocal.shape[-1]) for c in V]).astype(np.float32)
    return y, {"applied": True, "coupling": round(coupling, 5), "mean_gain_db": round(float(20 * np.log10(g.mean())), 2),
               "strength": strength, "floor_db": floor_db}


def gap_expander(vocal: np.ndarray, sr: int, max_atten_db: float = 10.0, ratio: float = 2.0) -> tuple[np.ndarray, dict]:
    """Downward expander keyed from a 20 ms RMS of the vocal. Threshold sits 6 dB above the measured
    gap floor (10th percentile of active-region frame levels), so breaths (typically 15-30 dB below
    phrase level, well above residual bleed in good separations) are mostly untouched."""
    mono = vocal.mean(0)
    w = int(0.02 * sr)
    lvl = 10 * np.log10(np.maximum(fftconvolve(mono**2, np.ones(w) / w, mode="same"), 0.0) + 1e-12)
    top = np.percentile(lvl, 95)
    floor = np.percentile(lvl, 10)
    if top - floor < 20:
        return vocal, {"applied": False, "reason": "no clear gap floor (dense vocal or heavy bleed)",
                       "range_db": round(float(top - floor), 2)}
    thr = floor + 6
    att = np.clip((thr - lvl) * (ratio - 1), 0, max_atten_db)
    # smooth gain changes with a centred 30 ms Hann window (zero-latency, symmetric attack/release)
    k = int(0.03 * sr)
    att = fftconvolve(att, np.hanning(k) / np.hanning(k).sum(), mode="same")
    y = (vocal * 10 ** (-att / 20)).astype(np.float32)
    return y, {"applied": True, "threshold_db": round(float(thr), 2), "gap_floor_db": round(float(floor), 2),
               "pct_samples_attenuated": round(100 * float((att > 1).mean()), 2)}
