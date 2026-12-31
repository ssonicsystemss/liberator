"""LIBERATOR+ VOICE: voice shape, doubles and harmonies. All made from the extracted vocal itself, on the processor.

shape: moves the resonances of the voice (the formants) without moving the notes. Per STFT frame the spectral
envelope is estimated (iterated cepstral "true envelope"), stretched along the frequency axis, and applied as a real
gain. The gain has no phase, so timing, pitch and stereo image hold, and breath and consonants move with the vowels.

doubles: the same take again with slowly drifting timing. The drift bends the pitch by a few cents, as a second take
would. harmonies: every sung note moved by scale steps of the song's key, period by period (PSOLA), which keeps the
vowels, then drifted the same way.
"""
from __future__ import annotations

import librosa
import numpy as np
from scipy import fft
from scipy.ndimage import gaussian_filter1d, map_coordinates

from . import tune
from .analyze import loudness_lufs

N_FFT, HOP = 2048, 512
SHAPE_RANGE = 7.0       # semitones the formants move at either end of the dial
MAX_BOOST_DB = 20.0
# scale steps from the sung note
VOICES = {"third_up": 2, "third_down": -2, "fifth_up": 4, "fifth_down": -4, "octave_up": 7, "octave_down": -7}
PAN = {"third_up": 0.45, "third_down": -0.45, "fifth_up": -0.6, "fifth_down": 0.6, "octave_up": 0.25, "octave_down": 0.0}
CONSONANT = 0.35        # level of breath and consonants in a harmony: every layer has the same ones, and they pile up


# ---------------- voice shape ----------------

def shape(vocal: np.ndarray, sr: int, an: tune.Analysis, amount: float) -> np.ndarray:
    """amount: -100 (deeper) .. 0 (untouched) .. 100 (brighter). Same notes, same length, same loudness."""
    amount = float(np.clip(amount, -100, 100))
    if amount == 0:
        return vocal.copy()
    ratio = 2 ** (SHAPE_RANGE * amount / 100 / 12)
    S = librosa.stft(vocal, n_fft=N_FFT, hop_length=HOP)
    mag = np.sqrt(np.mean(np.abs(S) ** 2, axis=0)).T      # frames x bins, one envelope for both channels
    floor = max(float(mag.max()), 1e-9) * 10 ** (-90 / 20)
    order = _lifter_order(an, sr, len(mag))
    bins = np.arange(mag.shape[1])
    src = np.minimum(bins / ratio, bins[-1])
    lo = np.minimum(src.astype(int), len(bins) - 2)
    frac = (src - lo).astype(np.float32)
    for a in range(0, len(mag), 1024):
        env = _envelope(np.log(np.maximum(mag[a:a + 1024], floor)), order[a:a + 1024])
        # Below the sung note there is nothing to read: hold the envelope level, or going brighter would eat the note.
        base = np.ceil(sr / 2 / order[a:a + 1024] * N_FFT / sr).astype(int)[:, None]
        env = np.where(bins < base, np.take_along_axis(env, base, 1), env)
        gain = env[:, lo] * (1 - frac) + env[:, lo + 1] * frac - env
        # Nothing to boost where the source is empty (above an mp3's cut-off): that would only lift noise.
        room = np.clip((env - np.log(floor)) / np.log(10), 0, 1) * (MAX_BOOST_DB * np.log(10) / 20)
        S[:, :, a:a + 1024] *= np.exp(np.minimum(gain, room)).T[None]
    out = librosa.istft(S, n_fft=N_FFT, hop_length=HOP, length=vocal.shape[1]).astype(np.float32)
    before, after = loudness_lufs(vocal, sr), loudness_lufs(out, sr)
    if before > -69 and after > -69:
        out *= 10 ** ((before - after) / 20)
    return out


def _lifter_order(an, sr, frames) -> np.ndarray:
    """How fine the envelope may be: half a pitch period, so that it follows the vowel and not the harmonics."""
    f0 = np.full(frames, 200.0)
    at = np.arange(frames) * HOP
    for s in an.segments:
        i = np.flatnonzero((at >= s.marks[0] - HOP) & (at <= s.marks[-1] + HOP))
        f0[i] = librosa.midi_to_hz(np.interp(at[i], s.marks, s.midi))
    return np.clip(sr / (2 * gaussian_filter1d(f0, 2, mode="nearest")), 16, N_FFT // 2 - 1)


def _envelope(logmag, order, rounds=12):
    """Cepstral smoothing repeated on max(spectrum, envelope), so it rides on the harmonics, not between them."""
    q = np.minimum(np.arange(N_FFT), N_FFT - np.arange(N_FFT))[None]
    lifter = np.clip((order[:, None] * 1.15 - q) / (order[:, None] * 0.3), 0, 1).astype(np.float32)
    logmag = logmag.astype(np.float32)
    env = None
    for _ in range(rounds):
        c = fft.irfft(logmag if env is None else np.maximum(logmag, env), axis=1, workers=-1)
        env = fft.rfft(c * lifter, axis=1, workers=-1).real.astype(np.float32)
    return env


# ---------------- doubles and harmonies ----------------

def layers(vocal: np.ndarray, sr: int, an: tune.Analysis, key: str, doubles: bool, voices: list[str],
           level: float) -> np.ndarray:
    """The extra layers alone, in stereo. level: 0..100, where 100 is as loud as the lead."""
    out = np.zeros_like(vocal, dtype=np.float32)
    if doubles:
        for seed, pan, delay in ((1, -0.8, 0.014), (2, 0.8, 0.023)):
            out += _pan(_drift(vocal, sr, seed, delay), pan)
    for name in VOICES:
        if name in voices:
            h = _harmony(vocal, sr, an, key, VOICES[name])
            out += _pan(_drift(h, sr, 10 + list(VOICES).index(name), 0.012), PAN[name])
    return out * np.float32((np.clip(level, 0, 100) / 100) ** 1.5)


def _harmony(vocal, sr, an, key, steps):
    """The whole vocal moved by `steps` notes of the key. The singer's own slides and vibrato come along."""
    grid = tune._allowed(key)
    out = vocal.astype(np.float32).copy()
    gain = np.full(vocal.shape[1], CONSONANT, dtype=np.float32)
    for s in an.segments:
        per_s = len(s.marks) / ((s.marks[-1] - s.marks[0]) / sr)
        note = tune._notes(gaussian_filter1d(s.midi - an.tuning, 0.06 * per_s, mode="nearest"), grid)
        i = np.searchsorted(grid, note)
        shift = (grid[np.clip(i + steps, 0, len(grid) - 1)] - note).astype(float)
        shift = gaussian_filter1d(shift, 0.02 * per_s, mode="nearest")
        _move(vocal, out, sr, s.marks, shift)
        gain[s.marks[0]:s.marks[-1]] = 1
    return out * gaussian_filter1d(gain, 0.004 * sr, mode="nearest")


def _move(x, out, sr, marks, shift):
    """PSOLA for wide jumps: re-space the periods of one segment, `shift` semitones at each mark, and blend into `out`.
    Unlike the autotune's, this never divides by the window overlap: an octave down the windows only just touch, and
    evening that out would put the old pitch back. Power is kept by scaling with the spacing instead."""
    first, n = marks[0], marks[-1] - marks[0] + 1
    wet = np.zeros((x.shape[0], n))
    step = np.gradient(marks.astype(float))
    ratio = 2 ** (-shift / 12)                    # new period / old period
    t = float(first)
    while t <= marks[-1]:
        i = int(np.clip(np.searchsorted(marks, t), 1, len(marks) - 1))
        if t - marks[i - 1] < marks[i] - t:
            i -= 1
        c = marks[i]
        left = c - marks[i - 1] if i else marks[1] - c
        right = marks[i + 1] - c if i + 1 < len(marks) else c - marks[i - 1]
        at = int(np.floor(t)) - first
        a, b = max(-left, -at, 2 - c), min(right, n - at, x.shape[1] - c - 1)
        if b > a:
            # The new spot is rarely a whole sample; rounding it makes high notes rough. Cubic interpolation instead.
            u = 1 - (t - np.floor(t))
            w = (-u * (u - 1) * (u - 2) / 6, (u * u - 1) * (u - 2) / 2, -u * (u + 1) * (u - 2) / 2, u * (u * u - 1) / 6)
            grain = sum(w[j] * x[:, c + a - 2 + j: c + b - 2 + j] for j in range(4))
            k = np.arange(a, b)
            win = 0.5 + 0.5 * np.cos(np.pi * k / np.where(k < 0, left, right))
            wet[:, at + a: at + b] += grain * win * np.sqrt(np.interp(t, marks, ratio))
        t += np.interp(t, marks, step * ratio)
    ramp = min(int(0.012 * sr), n // 3)
    g = np.ones(n)
    g[:ramp] = 0.5 - 0.5 * np.cos(np.pi * np.arange(ramp) / ramp)
    g[-ramp:] = g[:ramp][::-1]
    out[:, first: marks[-1] + 1] = (1 - g) * x[:, first: marks[-1] + 1] + g * wet


def _drift(x, sr, seed, delay):
    """A copy that runs late by a slowly wandering few milliseconds. Same length."""
    n = x.shape[1]
    rng = np.random.default_rng(seed)
    k = int(n / sr * 20) + 2                      # 20 points a second
    walk = gaussian_filter1d(rng.standard_normal(k + 80), 8)[40:-40]     # wanders over about 0.4 s
    late = delay + 0.003 * np.clip(walk / 0.19, -2.5, 2.5)
    at = np.arange(n) - np.interp(np.arange(n) / sr, np.arange(k) / 20, late) * sr
    return np.stack([map_coordinates(c, [at], order=3, mode="constant", output=np.float32) for c in x])


def _pan(x, p):
    """p: -1 left .. 1 right, constant power; 0 leaves both channels as they are."""
    a = (p + 1) * np.pi / 4
    return x * np.array([[np.cos(a)], [np.sin(a)]], dtype=np.float32) * np.float32(np.sqrt(2))
