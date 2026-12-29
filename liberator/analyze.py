"""LIBERATOR ANALYZE — measure technical characteristics of a source or a stem."""
from __future__ import annotations

import numpy as np
import pyloudnorm as pyln
from scipy import signal


def db(x: float, floor: float = -200.0) -> float:
    return float(max(20 * np.log10(max(x, 1e-12)), floor))


def true_peak_db(x: np.ndarray, sr: int) -> float:
    """4x oversampled peak (approximation of ITU-R BS.1770 true peak)."""
    up = signal.resample_poly(x, 4, 1, axis=-1)
    return db(float(np.max(np.abs(up))))


def clipping_ratio(x: np.ndarray, thresh: float = 0.999, min_run: int = 3) -> float:
    """Fraction of samples inside runs of >= min_run consecutive near-full-scale samples."""
    total = 0
    for ch in x:
        hot = np.abs(ch) >= thresh
        if not hot.any():
            continue
        d = np.diff(np.concatenate(([0], hot.astype(np.int8), [0])))
        starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
        runs = ends - starts
        total += int(runs[runs >= min_run].sum())
    return total / x.size


def loudness_lufs(x: np.ndarray, sr: int) -> float:
    meter = pyln.Meter(sr)
    try:
        v = meter.integrated_loudness(x.T.astype(np.float64))
    except ValueError:
        return -70.0
    return float(v) if np.isfinite(v) else -70.0


def stereo_stats(x: np.ndarray) -> dict:
    l, r = x[0].astype(np.float64), x[1].astype(np.float64)
    m, s = (l + r) / 2, (l - r) / 2
    corr = float(np.corrcoef(l, r)[0, 1]) if l.std() > 0 and r.std() > 0 else 1.0
    return {"lr_correlation": corr, "side_to_mid_db": db(np.sqrt(np.mean(s**2))) - db(np.sqrt(np.mean(m**2)))}


def spectral_profile(x: np.ndarray, sr: int, n_fft: int = 4096) -> tuple[np.ndarray, np.ndarray]:
    """Long-term average power spectrum (dB) of the mono sum."""
    f, p = signal.welch(x.mean(0), sr, nperseg=n_fft)
    return f, 10 * np.log10(p + 1e-20)


def band_energy_db(x: np.ndarray, sr: int, lo: float, hi: float) -> float:
    f, p = signal.welch(x.mean(0), sr, nperseg=4096)
    m = (f >= lo) & (f < hi)
    return float(10 * np.log10(p[m].sum() + 1e-20))


def reverb_estimate(x: np.ndarray, sr: int) -> float:
    """Crude reverberance proxy: mean energy-envelope decay slope after onsets (dB/s, less negative = wetter)."""
    mono = x.mean(0)
    hop = int(sr * 0.01)
    env = np.sqrt(np.maximum(signal.fftconvolve(mono**2, np.ones(hop) / hop, mode="valid")[::hop], 0.0) + 1e-12)
    env_db = 20 * np.log10(env)
    peaks, _ = signal.find_peaks(env_db, prominence=12, distance=20)
    slopes = []
    for p in peaks:
        seg = env_db[p:p + 30]  # 300 ms after the peak
        if len(seg) == 30:
            slopes.append(np.polyfit(np.arange(30) * 0.01, seg, 1)[0])
    return float(np.median(slopes)) if slopes else float("nan")


def analyze(x: np.ndarray, sr: int) -> dict:
    """Summary used by the controller and shown in the processing report."""
    peak = float(np.max(np.abs(x)))
    rms = float(np.sqrt(np.mean(x**2)))
    rep = {
        "sample_rate": sr,
        "duration_s": round(x.shape[-1] / sr, 2),
        "peak_dbfs": round(db(peak), 2),
        "true_peak_dbtp": round(true_peak_db(x, sr), 2),
        "rms_dbfs": round(db(rms), 2),
        "crest_db": round(db(peak) - db(rms), 2),
        "lufs": round(loudness_lufs(x, sr), 2),
        "clipping_ratio": clipping_ratio(x),
        "reverb_decay_db_per_s": reverb_estimate(x, sr),
        **{k: round(v, 3) for k, v in stereo_stats(x).items()},
    }
    nyq = sr / 2
    rep["hf_energy_above_16k_db"] = round(band_energy_db(x, sr, 16000, nyq) - band_energy_db(x, sr, 20, nyq), 2) if nyq > 16000 else None
    # Lossy-source hint: a sharp spectral cliff (typical MP3/AAC lowpass at 15-20 kHz).
    f, p = spectral_profile(x, sr)
    rep["lowpass_cliff_hz"] = _detect_cliff(f, p)
    flags = []
    if rep["clipping_ratio"] > 1e-4:
        flags.append("clipping")
    if rep["crest_db"] < 9:
        flags.append("heavily_compressed")
    if rep["lowpass_cliff_hz"]:
        flags.append("lossy_source")
    rep["flags"] = flags
    return rep


def _detect_cliff(f: np.ndarray, p: np.ndarray) -> float | None:
    sm = np.convolve(p, np.ones(9) / 9, mode="same")
    for i in range(len(f) - 20):
        if 13000 < f[i] < 20500 and sm[i] - sm[i + 15] > 25:
            return float(f[i])
    return None
