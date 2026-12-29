"""Objective metrics for the lab (reference-based) and for VERIFY (reference-free proxies).

Reference-based:
  usdr       : utterance-level SDR used by the MDX'23 challenge / MVSEP: 10log10(|s|^2 / |s - s_hat|^2).
  si_sdr     : scale-invariant SDR (Le Roux et al. 2019).
  bleed_db   : energy the estimate has in excess of the reference (mel-domain), relative to reference energy.
               Lower = less instrumental bleed. LIBERATOR's own definition, inspired by MVSEP's "bleedless".
  missing_db : energy the reference has that the estimate lacks (mel-domain). Lower = fuller vocal.
               Inspired by MVSEP's "fullness". Not numerically comparable to MVSEP's numbers.
"""
from __future__ import annotations

import numpy as np
import librosa


def usdr(ref: np.ndarray, est: np.ndarray) -> float:
    num = np.sum(ref.astype(np.float64) ** 2)
    den = np.sum((ref.astype(np.float64) - est) ** 2)
    return float(10 * np.log10((num + 1e-10) / (den + 1e-10)))


def si_sdr(ref: np.ndarray, est: np.ndarray) -> float:
    r, e = ref.mean(0).astype(np.float64), est.mean(0).astype(np.float64)
    r, e = r - r.mean(), e - e.mean()
    a = np.dot(e, r) / (np.dot(r, r) + 1e-10)
    t = a * r
    return float(10 * np.log10((np.dot(t, t) + 1e-10) / (np.dot(e - t, e - t) + 1e-10)))


def _mel(x: np.ndarray, sr: int) -> np.ndarray:
    return librosa.feature.melspectrogram(y=x.mean(0), sr=sr, n_fft=2048, hop_length=512, n_mels=128, power=2.0)


def bleed_and_missing(ref: np.ndarray, est: np.ndarray, sr: int) -> tuple[float, float]:
    R, E = _mel(ref, sr), _mel(est, sr)
    total = R.sum() + 1e-10
    excess = np.clip(E - R, 0, None).sum()
    missing = np.clip(R - E, 0, None).sum()
    return float(10 * np.log10(excess / total + 1e-10)), float(10 * np.log10(missing / total + 1e-10))


def evaluate(ref: np.ndarray, est: np.ndarray, sr: int) -> dict:
    n = min(ref.shape[-1], est.shape[-1])
    ref, est = ref[..., :n], est[..., :n]
    b, m = bleed_and_missing(ref, est, sr)
    return {"usdr": round(usdr(ref, est), 3), "si_sdr": round(si_sdr(ref, est), 3),
            "bleed_db": round(b, 2), "missing_db": round(m, 2)}


# ---------- reference-free proxies used by VERIFY ----------

def residual_correlation(vocal: np.ndarray, instrumental: np.ndarray, sr: int) -> float:
    """Mean per-frame cosine similarity between vocal and instrumental magnitude spectra.
    Higher means the vocal still contains spectral content that matches the instrumental (bleed proxy)."""
    V = np.abs(librosa.stft(vocal.mean(0), n_fft=2048, hop_length=1024))
    I = np.abs(librosa.stft(instrumental.mean(0), n_fft=2048, hop_length=1024))
    n = min(V.shape[1], I.shape[1])
    V, I = V[:, :n], I[:, :n]
    num = (V * I).sum(0)
    den = np.linalg.norm(V, axis=0) * np.linalg.norm(I, axis=0) + 1e-10
    w = np.linalg.norm(V, axis=0)
    return float((num / den * w).sum() / (w.sum() + 1e-10))


def gap_floor_db(vocal: np.ndarray, sr: int) -> float:
    """Level of the quietest 10% of 50 ms frames relative to the loudest 10%.
    In between phrases a clean vocal should be near silent; residual bleed raises this floor."""
    hop = int(sr * 0.05)
    mono = vocal.mean(0)
    n = len(mono) // hop
    if n < 20:
        return 0.0
    e = np.sqrt((mono[: n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12)
    e = np.sort(20 * np.log10(e))
    k = max(1, n // 10)
    return float(e[:k].mean() - e[-k:].mean())


def harmonic_retention(before: np.ndarray, after: np.ndarray, sr: int) -> float:
    """Ratio (dB) of harmonic energy after vs before an operation (HPSS harmonic part). ~0 dB = preserved."""
    hb = librosa.effects.harmonic(before.mean(0), margin=2.0)
    ha = librosa.effects.harmonic(after.mean(0), margin=2.0)
    return float(10 * np.log10((np.sum(ha**2) + 1e-10) / (np.sum(hb**2) + 1e-10)))
