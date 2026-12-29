"""LIBERATOR MASTER — adaptive, zero-latency corrective processing for an isolated vocal.

Every stage is zero-phase or STFT-domain with exact reconstruction length, so the output stays
sample-aligned with the original song. Parameters come from analysis of the vocal itself.
Each stage returns (audio, info) where info records what it measured and did.
"""
from __future__ import annotations

import numpy as np
import librosa
from scipy import signal

from .analyze import db, loudness_lufs, true_peak_db

N_FFT = 2048
HOP = 512


def _stft(x):
    return np.stack([librosa.stft(c, n_fft=N_FFT, hop_length=HOP) for c in x])


def _istft(X, n):
    return np.stack([librosa.istft(c, hop_length=HOP, n_fft=N_FFT, length=n) for c in X]).astype(np.float32)


# ---------------- high-pass ----------------

def adaptive_highpass(x: np.ndarray, sr: int, max_hz: float = 100.0) -> tuple[np.ndarray, dict]:
    """Remove sub-bass (kick/bass bleed, rumble) below the lowest vocal content.

    Uses pYIN to find the singer's lowest sustained fundamental (5th percentile of voiced f0)
    and places a 4th-order zero-phase Butterworth at 0.7x that, capped at max_hz."""
    mono = x.mean(0)
    sr_a = 16000
    y = librosa.resample(mono, orig_sr=sr, target_sr=sr_a)
    f0, voiced, _ = librosa.pyin(y, fmin=55, fmax=1200, sr=sr_a, frame_length=1024)
    f0v = f0[voiced & np.isfinite(f0)]
    if len(f0v) < 20:
        return x, {"applied": False, "reason": "too little voiced content to estimate f0"}
    low_f0 = float(np.percentile(f0v, 5))
    fc = float(np.clip(0.7 * low_f0, 30.0, max_hz))
    sos = signal.butter(2, fc, btype="highpass", fs=sr, output="sos")  # filtfilt doubles order -> 4th, zero phase
    y = signal.sosfiltfilt(sos, x, axis=-1).astype(np.float32)
    return y, {"applied": True, "lowest_f0_hz": round(low_f0, 1), "cutoff_hz": round(fc, 1)}


# ---------------- resonance control (static corrective EQ) ----------------

def resonance_eq(x: np.ndarray, sr: int, max_cut_db: float = 4.0, min_excess_db: float = 5.0) -> tuple[np.ndarray, dict]:
    """Cut narrow long-term spectral peaks (room modes, harsh resonances, tonal synth bleed)
    that stick out above a 1/3-octave smoothed version of the vocal's own spectrum.
    Cuts only (never boosts), at most max_cut_db, applied as a zero-phase STFT gain."""
    X = _stft(x)
    P = (np.abs(X) ** 2).mean(axis=(0, 2))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    Pdb = 10 * np.log10(P + 1e-20)
    smooth = np.empty_like(Pdb)
    for i, f in enumerate(freqs):
        lo, hi = f / 2 ** (1 / 6), f * 2 ** (1 / 6)
        m = (freqs >= lo) & (freqs <= hi)
        smooth[i] = Pdb[m].mean() if m.any() else Pdb[i]
    excess = Pdb - smooth
    band = (freqs > 180) & (freqs < 9000)
    cut = np.where(band & (excess > min_excess_db), np.minimum((excess - min_excess_db) * 0.5 + 1.0, max_cut_db), 0.0)
    cut = np.convolve(cut, np.hanning(5) / np.hanning(5).sum(), mode="same")
    if cut.max() < 0.5:
        return x, {"applied": False, "reason": "no resonances above threshold"}
    g = 10 ** (-cut / 20)
    y = _istft(X * g[None, :, None], x.shape[-1])
    peaks = freqs[(cut > 1.0)]
    return y, {"applied": True, "max_cut_db": round(float(cut.max()), 2),
               "bands_cut": int((cut > 1.0).sum()), "example_freqs_hz": [round(float(f)) for f in peaks[:8]]}


# ---------------- de-esser ----------------

def deess(x: np.ndarray, sr: int, max_reduction_db: float = 6.0) -> tuple[np.ndarray, dict]:
    """Split-band dynamic de-esser in the STFT domain.

    Threshold is adaptive: sibilance ratio (4.5-11 kHz vs 200-4 kHz energy) above the track's own
    85th percentile among voiced frames + 3 dB is reduced, only in the sibilant band."""
    X = _stft(x)
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    S = (np.abs(X) ** 2).mean(0)
    sib = (freqs >= 4500) & (freqs <= 11000)
    body = (freqs >= 200) & (freqs < 4000)
    e_sib = 10 * np.log10(S[sib].sum(0) + 1e-12)
    e_body = 10 * np.log10(S[body].sum(0) + 1e-12)
    total = 10 * np.log10(S.sum(0) + 1e-12)
    active = total > (np.max(total) - 45)
    if active.sum() < 20:
        return x, {"applied": False, "reason": "too little active signal"}
    ratio = e_sib - e_body
    thr = float(np.percentile(ratio[active], 85)) + 3.0
    over = np.clip(ratio - thr, 0, None) * active
    red = np.minimum(over * 0.7, max_reduction_db)
    # smooth in time: fast attack, ~40 ms release
    rel = np.exp(-HOP / (0.04 * sr))
    sm = np.zeros_like(red)
    for t in range(len(red)):
        sm[t] = max(red[t], sm[t - 1] * rel if t else 0)
    if sm.max() < 0.5:
        return x, {"applied": False, "reason": "no excessive sibilance", "threshold_db": round(thr, 2)}
    gain = np.ones((len(freqs), len(sm)), dtype=np.float32)
    gain[sib, :] = 10 ** (-sm[None, :] / 20)
    y = _istft(X * gain[None], x.shape[-1])
    return y, {"applied": True, "threshold_db": round(thr, 2), "max_reduction_db": round(float(sm.max()), 2),
               "frames_reduced_pct": round(100 * float((sm > 0.5).mean()), 2)}


# ---------------- gentle compression ----------------

def adaptive_compress(x: np.ndarray, sr: int) -> tuple[np.ndarray, dict]:
    """Very gentle feed-forward RMS compressor, engaged only if the vocal's short-term dynamic
    range is wide (>14 dB between 10th and 95th percentile of active 50 ms windows).
    Lookahead is implemented by zero-latency gain computation over a centred window."""
    mono = x.mean(0)
    win = int(0.05 * sr)
    pw = np.maximum(signal.fftconvolve(mono**2, np.ones(win) / win, mode="same"), 0.0)
    lvl = 10 * np.log10(pw + 1e-12)
    active = lvl > lvl.max() - 40
    if active.mean() < 0.05:
        return x, {"applied": False, "reason": "too little active signal"}
    p10, p95 = np.percentile(lvl[active], [10, 95])
    spread = float(p95 - p10)
    if spread <= 14:
        return x, {"applied": False, "reason": "dynamics already controlled", "dynamic_spread_db": round(spread, 2)}
    thr = float(p95 - 8)
    ratio = 2.0
    gr = np.where(lvl > thr, (lvl - thr) * (1 - 1 / ratio), 0.0)
    gr = np.minimum(gr, 6.0)
    k = int(0.03 * sr)
    gr = signal.fftconvolve(gr, np.hanning(k) / np.hanning(k).sum(), mode="same")
    y = (x * 10 ** (-gr / 20)).astype(np.float32)
    return y, {"applied": True, "dynamic_spread_db": round(spread, 2), "threshold_db": round(thr, 2),
               "ratio": ratio, "max_gain_reduction_db": round(float(gr.max()), 2)}


# ---------------- loudness / peak management ----------------

def loudness_gain(x: np.ndarray, sr: int, target_lufs: float | None = -18.0, ceiling_dbtp: float = -1.0) -> tuple[np.ndarray, dict]:
    """Pure gain (no limiter, nothing destructive). Moves integrated loudness toward target_lufs,
    but never lets the true peak exceed ceiling_dbtp. target_lufs=None -> only enforce the ceiling."""
    lufs = loudness_lufs(x, sr)
    tp = true_peak_db(x, sr)
    gain = 0.0 if target_lufs is None or lufs <= -69 else target_lufs - lufs
    if tp + gain > ceiling_dbtp:
        gain = ceiling_dbtp - tp
    y = (x * 10 ** (gain / 20)).astype(np.float32)
    return y, {"applied": abs(gain) > 0.01, "input_lufs": round(lufs, 2), "input_true_peak_dbtp": round(tp, 2),
               "gain_db": round(gain, 2), "output_lufs": round(lufs + gain, 2), "output_true_peak_dbtp": round(tp + gain, 2)}


STAGES = {
    "highpass": adaptive_highpass,
    "resonance_eq": resonance_eq,
    "deess": deess,
    "compress": adaptive_compress,
}
