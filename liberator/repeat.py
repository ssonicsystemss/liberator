"""Repeating-sound suppression for an isolated vocal (REPET-style; Rafii & Pardo 2013, adapted).

Use case (owner report 2026-11-26): a short FX/chop/breath that sits on the lead vocal and repeats every bar.
Separation models correctly keep it (it is part of the vocal production), so removal is a separate, opt-in tool.

Method
1. Bar period P from the full mix (autocorrelation of its onset envelope, 1.2-6 s).
2. For each neighbour bar k = +-1..+-K, a fine alignment (+-3 frames around k*P) that maximises the
   correlation of the vocal's high-band onset envelope; this keeps the comparison sample-accurate even
   when P is not an exact multiple of the STFT hop.
3. Repeating model R = median over the neighbour bars of the vocal magnitude at the same bar position.
   Singing changes from bar to bar and drops out of the median; a sound that repeats every bar stays in it.
4. Soft mask: the fraction of each time-frequency bin explained by R, sharpened (power p) so partial matches
   are left alone; attenuation capped at max_atten_db and smoothed. Exact-length ISTFT keeps alignment.
"""
from __future__ import annotations

import numpy as np
import librosa
from scipy.ndimage import uniform_filter

N_FFT, HOP = 2048, 512


def _onset_env(x: np.ndarray, sr: int, lo: float = 30, hi: float = 16000) -> np.ndarray:
    S = np.abs(librosa.stft(x, n_fft=N_FFT, hop_length=HOP))
    f = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    band = np.log1p(100 * S[(f >= lo) & (f < hi)])
    return np.concatenate([[0.0], np.maximum(0, np.diff(band, axis=1)).sum(0)])


def bar_period(mix: np.ndarray, sr: int, lo_s: float = 1.2, hi_s: float = 6.0) -> tuple[float, float]:
    """Returns (period_seconds, confidence 0..1) from the autocorrelation of the mix onset envelope."""
    e = _onset_env(mix.mean(0), sr)
    e = e - e.mean()
    ac = np.correlate(e, e, mode="full")[len(e) - 1:]
    ac /= ac[0] + 1e-12
    fr = HOP / sr
    lo, hi = int(lo_s / fr), min(int(hi_s / fr), len(ac) // 3)
    if hi <= lo:
        return 0.0, 0.0
    k = lo + int(np.argmax(ac[lo:hi]))
    # parabolic refinement to sub-frame precision
    if 0 < k < len(ac) - 1:
        a, b, c = ac[k - 1], ac[k], ac[k + 1]
        k = k + 0.5 * (a - c) / (a - 2 * b + c + 1e-12)
    return float(k * fr), float(ac[int(round(k))])


def fftconvolve_same(x: np.ndarray, n: int) -> np.ndarray:
    """Moving average (length n) with same-length output; used to remove slow loudness trends."""
    from scipy.signal import fftconvolve
    return fftconvolve(x, np.ones(n) / n, mode="same")


def _fold_z(env: np.ndarray, pf: float) -> float:
    """How strongly env repeats with period pf frames: peak z-score of its bar-folded average profile."""
    n = int(round(pf))
    if n < 4 or len(env) < 3 * n:
        return 0.0
    ph = (np.round(np.arange(len(env)) % pf)).astype(int) % n
    prof = np.bincount(ph, weights=env, minlength=n) / np.maximum(np.bincount(ph, minlength=n), 1)
    return float((prof.max() - prof.mean()) / (prof.std() + 1e-9))


def repeat_suppress(vocal: np.ndarray, mix: np.ndarray, sr: int, neighbours: int = 4, power: float = 2.0,
                    max_atten_db: float = 18.0, min_confidence: float = 0.25, sustain_s: float = 0.4,
                    min_fold_z: float = 2.5, strength: float = 1.0) -> tuple[np.ndarray, dict]:
    P0, conf = bar_period(mix, sr)
    if P0 <= 0 or conf < min_confidence:
        return vocal, {"applied": False, "reason": f"no clear repeating bar found (confidence {conf:.2f})"}
    X = np.stack([librosa.stft(c, n_fft=N_FFT, hop_length=HOP) for c in vocal])
    V = np.abs(X).mean(0)                     # [bins, frames]
    T = V.shape[1]
    # Split into sustained (held notes, > sustain_s) and short components; only short sounds may be removed.
    k_sus = max(3, int(sustain_s * sr / HOP) | 1)
    from scipy.ndimage import median_filter
    Vs = np.minimum(median_filter(V, size=(1, k_sus), mode="nearest"), V)
    Vt = V - Vs
    # Choose the repetition period from the vocal's own short sounds among multiples of the mix period.
    env_t = np.log1p(100 * Vt).sum(0)
    env_t = env_t - fftconvolve_same(env_t, 400)
    cands = [P0 * m for m in (0.5, 1, 2, 4) if 1.0 <= P0 * m <= 8.0]
    scored = [(_fold_z(env_t, P * sr / HOP), P) for P in cands]
    z, P = max(scored)
    if z < min_fold_z:
        return vocal, {"applied": False, "reason": f"no sound repeats consistently in the vocal (fold z {z:.1f})",
                       "candidates": {round(p, 3): round(s, 2) for s, p in scored}}
    pf = P * sr / HOP                         # period in frames (fractional)
    hi_env = np.log1p(100 * Vt).sum(0)
    lags = []
    for k in [j for j in range(-neighbours, neighbours + 1) if j]:
        base = int(round(k * pf))
        best, bestc = base, -np.inf
        for d in range(-3, 4):
            L = base + d
            if abs(L) >= T // 2:
                continue
            a, b = (hi_env[L:], hi_env[:T - L]) if L > 0 else (hi_env[:T + L], hi_env[-L:])
            c = float(np.corrcoef(a, b)[0, 1]) if len(a) > 10 else -np.inf
            if c > bestc:
                best, bestc = L, c
        lags.append(best)
    if len(lags) < 4:
        return vocal, {"applied": False, "reason": "song too short for the bar length"}
    # repeating model of the SHORT component, computed in blocks to bound memory
    R = np.empty_like(Vt)
    block = 1500
    for s in range(0, T, block):
        e = min(T, s + block)
        stack = np.full((len(lags), V.shape[0], e - s), np.nan, dtype=np.float32)
        for i, L in enumerate(lags):
            src = np.arange(s, e) + L
            ok = (src >= 0) & (src < T)
            stack[i][:, ok] = Vt[:, src[ok]]
        valid = np.sum(~np.isnan(stack[:, 0, :]), axis=0)
        med = np.nanmedian(stack, axis=0)
        med[:, valid < 3] = 0.0                # too few neighbours (song edges): don't touch
        R[:, s:e] = med
    W = np.clip(strength * R / (Vt + 1e-9), 0.0, 1.0) ** power
    W = uniform_filter(W, size=(3, 3), mode="nearest")
    # keep the sustained part untouched; remove the repeating share of the short part
    G = (Vs + Vt * (1.0 - W)) / (V + 1e-9)
    G = np.clip(G, 10 ** (-max_atten_db / 20), 1.0)
    y = np.stack([librosa.istft(c * G, hop_length=HOP, n_fft=N_FFT, length=vocal.shape[-1]) for c in X]).astype(np.float32)
    att = -20 * np.log10(G + 1e-9)
    removed = 10 * np.log10((np.sum((V * (1 - G)) ** 2) + 1e-12) / (np.sum(V ** 2) + 1e-12))
    return y, {"applied": True, "bar_period_s": round(P, 4), "bar_confidence": round(conf, 2), "fold_z": round(z, 2),
               "neighbour_lags_frames": lags, "removed_energy_db": round(float(removed), 2),
               "bins_attenuated_over_6db_pct": round(100 * float((att > 6).mean()), 2)}
