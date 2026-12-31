"""LIBERATOR+ TUNE: autotune for the extracted vocal. Runs on the processor, after extraction, as often as wanted.

One dial, 0..100. Low: a gentle pull towards the note, vibrato and slides survive. 100: every note snaps flat
and at once (the hard, robotic effect).

Method: pYIN pitch track -> pitch marks -> nearest note of the key -> pitch-synchronous overlap-add (TD-PSOLA).
PSOLA moves whole glottal periods, so vowels keep their character. Both channels share the same marks, so the
stereo image holds. Unvoiced sound (breath, s, t, silence) is passed through untouched, and length never changes.
"""
from __future__ import annotations

from dataclasses import dataclass

import librosa
import numpy as np
from scipy.ndimage import gaussian_filter1d, median_filter

NOTES = ["c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b"]
SCALES = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10)}
KEYS = ["chromatic"] + [f"{n} {s}" for s in SCALES for n in NOTES]
# Krumhansl-Kessler key profiles
PROFILES = {"major": (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88),
            "minor": (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)}
SR_A = 16000        # analysis rate
HOP = 160           # 10 ms pitch frames
FMIN, FMAX = 65.0, 1000.0
GATE_DB = -45.0     # frames this far below the loud parts are bleed or tails, not singing
MIN_SEG_S = 0.05


@dataclass
class Segment:
    """One unbroken voiced stretch."""
    marks: np.ndarray   # sample index of each pitch period
    midi: np.ndarray    # sung pitch at each mark


@dataclass
class Analysis:
    segments: list
    key: str
    tuning: float       # the song's offset from a = 440 hz, in semitones


# ---------------- analysis (slow part, once per song) ----------------

def analyse(vocal: np.ndarray, instrumental: np.ndarray, sr: int) -> Analysis:
    mono = vocal.mean(0)
    y = librosa.resample(mono, orig_sr=sr, target_sr=SR_A)
    f0, voiced, _ = librosa.pyin(y, fmin=FMIN, fmax=FMAX, sr=SR_A, frame_length=1024, hop_length=HOP)
    rms = librosa.feature.rms(y=y, frame_length=1024, hop_length=HOP)[0][: len(f0)]
    loud = rms > max(np.percentile(rms, 95) * 10 ** (GATE_DB / 20), 1e-5)
    ok = voiced & np.isfinite(f0) & loud
    edges = np.flatnonzero(np.diff(np.concatenate([[0], ok.astype(np.int8), [0]])))
    segments = []
    for a, b in zip(edges[::2], edges[1::2]):
        if (b - a) * HOP / SR_A >= MIN_SEG_S:
            s = _segment(mono, sr, f0[a:b], a)
            if s is not None:
                segments.append(s)
    tuning, chroma = _song_harmony(instrumental, sr)
    return Analysis(segments, _detect_key(segments, chroma, tuning), tuning)


def _segment(x, sr, f0, first_frame) -> Segment | None:
    """Mark each pitch period: start on a peak, then step one period at a time to the best-matching waveform."""
    times = (first_frame + np.arange(len(f0))) * HOP / SR_A * sr
    end = min(times[-1], len(x) - 1)
    T = sr / f0[0]
    lo = max(int(times[0]), int(T / 2) + 1)   # room for half a period before the first mark
    if lo + int(T) >= len(x):
        return None
    m = lo + int(np.argmax(np.abs(x[lo: lo + int(T) + 1])))
    marks = [m]
    while True:
        T = sr / np.interp(m, times, f0)
        w, slack = int(T / 2), max(2, int(0.12 * T))
        a = m + int(round(T)) - slack
        if m + T > end or m < w or a + 2 * slack + w >= len(x):
            break
        ref = x[m - w: m + w]
        area = x[a - w: a + 2 * slack + w]
        c = np.correlate(area, ref, "valid")
        e = np.convolve(area**2, np.ones(2 * w), "valid")
        m = a + int(np.argmax(c / np.sqrt(e + 1e-9)))
        marks.append(m)
    if len(marks) < 6:
        return None
    marks = np.array(marks)
    period = median_filter(np.gradient(marks.astype(float)), 5, mode="nearest")
    midi = librosa.hz_to_midi(sr / gaussian_filter1d(period, 1.5, mode="nearest"))
    return Segment(marks, midi)


def _song_harmony(inst, sr):
    """Tuning offset and pitch-class energy of the backing. An a cappella has neither: assume a = 440 hz."""
    y = librosa.resample(inst.mean(0), orig_sr=sr, target_sr=22050)
    if np.sqrt(np.mean(y**2)) < 1e-3:
        return 0.0, None
    tuning = float(librosa.estimate_tuning(y=y, sr=22050))
    return tuning, librosa.feature.chroma_cqt(y=y, sr=22050, tuning=tuning).mean(1)


def _detect_key(segments, chroma, tuning) -> str:
    """Best Krumhansl match over the backing's harmony and the notes actually sung."""
    if not segments:
        return "chromatic"
    midi = np.concatenate([s.midi for s in segments]) - tuning
    held = np.concatenate([np.gradient(s.marks.astype(float)) for s in segments])
    sung = np.bincount(np.round(midi).astype(int) % 12, weights=held, minlength=12)
    evidence = [sung] if chroma is None else [sung, chroma]
    best = max(((sum(np.corrcoef(e, np.roll(p, t))[0, 1] for e in evidence), f"{NOTES[t]} {s}")
                for s, p in PROFILES.items() for t in range(12)), key=lambda c: c[0])
    return best[1] if np.isfinite(best[0]) else "chromatic"


# ---------------- applying (fast, every turn of the dial) ----------------

def _allowed(key: str) -> np.ndarray:
    if key == "chromatic":
        return np.arange(128)
    note, scale = key.split()
    pcs = {(NOTES.index(note) + d) % 12 for d in SCALES[scale]}
    return np.array([n for n in range(128) if n % 12 in pcs])


def _notes(midi, grid, stick=0.15):
    """Nearest allowed note, but hold the current one until another is clearly closer (stops flutter)."""
    out = np.empty(len(midi))
    cur = grid[np.argmin(np.abs(grid - midi[0]))]
    for i, m in enumerate(midi):
        near = grid[np.argmin(np.abs(grid - m))]
        if abs(near - m) + stick < abs(cur - m):
            cur = near
        out[i] = cur
    return out


def apply(vocal: np.ndarray, sr: int, an: Analysis, strength: float, key: str = "auto",
          curve: list | None = None) -> tuple[np.ndarray, dict]:
    """strength: 0..100 for the whole song. curve: [[seconds, strength], ...] instead, straight lines between points.
    Wherever the strength is 0 the vocal is passed through untouched."""
    key = an.key if key == "auto" else key
    if key not in KEYS:
        raise ValueError(f"unknown key {key}")
    points = np.array(sorted(curve) if curve else [[0.0, strength]], dtype=float)
    points[:, 1] = np.clip(points[:, 1], 0, 100)
    info = {"applied": bool(points[:, 1].max() > 0 and an.segments), "key": key, "tuning_cents": round(100 * an.tuning),
            "strength": None if curve else round(points[0, 1]), "curve": points.round(3).tolist() if curve else None}
    if not info["applied"]:
        return vocal.copy(), info
    grid = _allowed(key)
    out = vocal.astype(np.float32).copy()
    moved, weight = 0.0, 0.0
    for s in an.segments:
        per_s = len(s.marks) / ((s.marks[-1] - s.marks[0]) / sr)   # marks per second, turns seconds into marks
        sung = s.midi - an.tuning
        d = np.interp(s.marks / sr, points[:, 0], points[:, 1]) / 100
        # Speed is a smoothing width, so a moving strength is a blend between a few fixed ones.
        levels = np.array([d[0]]) if np.ptp(d) < 1e-6 else np.linspace(d.min(), d.max(), 6)
        shifts = np.stack([_shift(sung, grid, per_s, v) for v in levels])
        if len(levels) == 1:
            shift = shifts[0]
        else:
            at = (d - levels[0]) / (levels[1] - levels[0])
            lo = np.minimum(at.astype(int), len(levels) - 2)
            i = np.arange(len(d))
            shift = shifts[lo, i] * (1 - at + lo) + shifts[lo + 1, i] * (at - lo)
        shift = shift * np.minimum(1.0, 2 * d)   # full correction from half way up; above that it only gets faster
        on = np.flatnonzero(np.diff(np.concatenate([[0], (d > 0.005).astype(np.int8), [0]])))
        for a, b in zip(on[::2], on[1::2]):      # stretches where the strength is not 0
            if b - a >= 6:
                _psola(vocal, out, sr, s.marks[a:b], (s.midi + shift)[a:b], land=b < len(d))
                moved += float(np.abs(shift[a:b]).sum())
                weight += b - a
    info["mean_shift_cents"] = round(100 * moved / weight) if weight else 0
    return out, info


def _shift(sung, grid, per_s, d):
    """Semitones to move at each mark so that strength d (0..1) lands on the notes of the key."""
    glide = 0.12 * (1 - d)              # seconds; long glides leave vibrato and slides alone
    settle = 0.02 + 0.08 * (1 - d)      # seconds of averaging before choosing a note
    shift = _notes(gaussian_filter1d(sung, settle * per_s, mode="nearest"), grid) - sung
    if glide > 0:
        shift = gaussian_filter1d(shift, glide * per_s, mode="nearest")
    return np.clip(shift, -3, 3)


def _psola(x, out, sr, marks, midi, land=False):
    """Re-space the periods of one segment to the wanted pitch and blend the result into `out`.
    land: the untouched voice carries on right after, so ease the last periods into step with it."""
    first, last = marks[0], marks[-1]
    n = last - first + 1
    wet, norm = np.zeros((x.shape[0], n)), np.zeros(n)
    period = sr / librosa.midi_to_hz(midi)
    places = [float(first)]
    while places[-1] <= last:
        places.append(places[-1] + np.interp(places[-1], marks, period))
    places = np.array(places[:-1])
    if land:
        miss = last - places[-1]
        if miss > period[-1] / 2 and len(places) > 1:
            places = np.append(places, places[-1] + period[-1])
            miss = last - places[-1]
        k = min(40, len(places) - 1)
        places[len(places) - k - 1:] += miss * np.linspace(0, 1, k + 1)
    for t in places:
        i = int(np.clip(np.searchsorted(marks, t), 1, len(marks) - 1))
        if t - marks[i - 1] < marks[i] - t:
            i -= 1
        c = marks[i]
        left = c - marks[i - 1] if i else marks[1] - c
        right = marks[i + 1] - c if i + 1 < len(marks) else c - marks[i - 1]
        at = int(round(t)) - first
        a, b = max(-left, -at, -c), min(right, n - at, x.shape[1] - c)
        k = np.arange(a, b)
        win = 0.5 + 0.5 * np.cos(np.pi * k / np.where(k < 0, left, right))
        wet[:, at + a: at + b] += x[:, c + a: c + b] * win
        norm[at + a: at + b] += win
    wet /= np.maximum(norm, 0.2)
    ramp = min(int(0.012 * sr), n // 3)
    g = np.ones(n)
    g[:ramp] = 0.5 - 0.5 * np.cos(np.pi * np.arange(ramp) / ramp)
    g[-ramp:] = g[:ramp][::-1]
    out[:, first: last + 1] = (1 - g) * x[:, first: last + 1] + g * wet
