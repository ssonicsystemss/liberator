"""LIBERATOR VERIFY — decide whether a processing stage helped, without a clean reference.

Reference-free proxies (validated against reference metrics in Experiment 3/4; see BENCHMARKS.md):
  excess_over_mix_db : energy in TF bins where |vocal| > |mix| (content the mix cannot contain ->
                       artifacts). Lower is better.
  gap_floor_db       : level of quietest frames vs loudest (bleed between phrases). Lower is better.
  bleed_corr         : spectral similarity of the vocal to the instrumental residual. Lower is better.
  harmonic_change_db : change in harmonic (HPSS) energy at matched loudness. Large negative = voice damage.
All comparisons are level-matched (integrated loudness) so loudness changes cannot masquerade as quality.
"""
from __future__ import annotations

import numpy as np
import librosa

from . import metrics
from .analyze import loudness_lufs

N_FFT, HOP = 2048, 512
HARMONIC_LOSS_LIMIT_DB = -1.5


def excess_over_mix_db(vocal: np.ndarray, mix: np.ndarray) -> float:
    V = np.abs(librosa.stft(vocal.mean(0), n_fft=N_FFT, hop_length=HOP))
    M = np.abs(librosa.stft(mix.mean(0), n_fft=N_FFT, hop_length=HOP))
    ex = np.clip(V - M, 0, None)
    return float(10 * np.log10((np.sum(ex**2) + 1e-12) / (np.sum(V**2) + 1e-12)))


def _level_match(a: np.ndarray, b: np.ndarray, sr: int) -> np.ndarray:
    la, lb = loudness_lufs(a, sr), loudness_lufs(b, sr)
    if la <= -69 or lb <= -69:
        return b
    return b * 10 ** ((la - lb) / 20)


def proxies(vocal: np.ndarray, mix: np.ndarray, sr: int) -> dict:
    inst = mix - vocal
    return {"excess_over_mix_db": round(excess_over_mix_db(vocal, mix), 2),
            "gap_floor_db": round(metrics.gap_floor_db(vocal, sr), 2),
            "bleed_corr": round(metrics.residual_correlation(vocal, inst, sr), 4)}


def compare(before: np.ndarray, after: np.ndarray, mix: np.ndarray, sr: int, goal: str) -> dict:
    """goal: which proxy the stage is supposed to improve ('bleed', 'artifacts', 'reverb', 'tone').
    Returns a verdict dict with accept True/False and the evidence."""
    after_m = _level_match(before, after, sr)
    pb, pa = proxies(before, mix, sr), proxies(after_m, mix, sr)
    harm = metrics.harmonic_retention(before, after_m, sr)
    delta = {k: round(pa[k] - pb[k], 3) for k in pb}
    reasons = []
    accept = True
    if harm < HARMONIC_LOSS_LIMIT_DB:
        accept = False
        reasons.append(f"harmonic energy fell {harm:.2f} dB (limit {HARMONIC_LOSS_LIMIT_DB})")
    # Exp 3 (2026-11-26): bleed_corr moved opposite to true bleed (r = -0.70), so it is reported but
    # never used to accept. gap_floor tracks true bleed only weakly (r = 0.30), so passing it means
    # "gaps got quieter", not "the vocal got cleaner". Confidence stays low for every improvement claim.
    target = {"bleed": ["gap_floor_db"], "artifacts": ["excess_over_mix_db"],
              "reverb": ["gap_floor_db"], "tone": []}[goal]
    improved = [k for k in target if delta[k] < 0]
    if target and not improved:
        accept = False
        reasons.append(f"no change in {target}")
    if delta["excess_over_mix_db"] > 1.0:
        accept = False
        reasons.append(f"artifact proxy worsened by {delta['excess_over_mix_db']:.2f} dB")
    return {"accept": accept, "confidence": "low",
            "note": "Damage checks are reliable; improvement proxies are only weakly validated (see BENCHMARKS Exp 3).",
            "harmonic_change_db": round(harm, 2), "before": pb, "after": pa, "delta": delta, "reasons": reasons}
