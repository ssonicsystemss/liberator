"""LIBERATOR+ CHOP: suggest where to cut the vocal into phrases or syllables, and save the pieces.

The suggestion is only a start: the app lets every cut be moved, added or removed before anything is saved.
"""
from __future__ import annotations

from pathlib import Path

import librosa
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks

from . import audio_io
from .melody import Note, name

HOP_S = 0.005
MIN_CHOP_S = 0.08
LEAD_S = 0.012       # room kept before a sound starts and after it ends
TAIL_S = 0.06


def suggest(vocal: np.ndarray, sr: int, by: str = "phrases", detail: float = 50) -> list[list[float]]:
    """[[start, end], ...] in seconds. detail 0..100: more finds more, smaller pieces."""
    if by not in ("phrases", "syllables"):
        raise ValueError(f"cannot cut by {by}")
    detail = float(np.clip(detail, 0, 100)) / 100
    y = librosa.resample(vocal.mean(0), orig_sr=sr, target_sr=16000)
    hop = round(16000 * HOP_S)
    level = _db(librosa.feature.rms(y=y, frame_length=4 * hop, hop_length=hop)[0])
    loud = np.percentile(level, 95)
    # phrases: singing with no pause longer than this. Breaths and echo tails in the pause don't count as singing.
    pause = 0.25 if by == "syllables" else 0.5 * (0.1 / 0.5) ** detail
    core = _runs(level > max(loud - 24, -60), round(pause / HOP_S))
    out = []
    for a, b in _reach(core, level, level > max(loud - 36, -65)):
        a, b = a * HOP_S, b * HOP_S
        if b - a < MIN_CHOP_S:
            continue
        cuts = [a, *(_syllables(y, a, b, detail) if by == "syllables" else []), b]
        out += [[s, e] for s, e in zip(cuts, cuts[1:])]
    total = vocal.shape[1] / sr
    for i, c in enumerate(out):      # breathing room, but never into the neighbour
        before = out[i - 1][1] if i else 0.0
        after = out[i + 1][0] if i + 1 < len(out) else total
        if c[0] > before:
            c[0] = max(before, c[0] - LEAD_S)
        if c[1] < after:
            c[1] = min(c[1] + TAIL_S, (c[1] + after) / 2)
    return [[round(float(s), 4), round(float(e), 4)] for s, e in out]


def _db(x):
    return 20 * np.log10(np.asarray(x) + 1e-7)


def _runs(on, gap):
    """Stretches of True, joined across gaps shorter than `gap` frames."""
    edges = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(np.int8), [0]])))
    runs: list[list[int]] = []
    for a, b in zip(edges[::2], edges[1::2]):
        if runs and a - runs[-1][1] < gap:
            runs[-1][1] = int(b)
        else:
            runs.append([int(a), int(b)])
    return runs


def _reach(runs, level, on):
    """Let each phrase keep its soft start and its tail, down to the quietest spot between it and the next one."""
    walls = [0] + [int(b + np.argmin(level[b: a + 1])) for (_, b), (a, _) in zip(runs, runs[1:])] + [len(level)]
    out = []
    for (a, b), lo, hi in zip(runs, walls, walls[1:]):
        while a > lo and on[a - 1]:
            a -= 1
        while b < hi and on[b]:
            b += 1
        out.append((a, b))
    return out


def _syllables(y, a, b, detail):
    """Each syllable is one swell of vowel. Cut at the dips between them, and where the vowel itself jumps."""
    seg = y[int(a * 16000): int(b * 16000)]
    hop = round(16000 * HOP_S)
    if len(seg) < 1024:
        return []
    S = np.abs(librosa.stft(seg, n_fft=512, hop_length=hop))
    f = librosa.fft_frequencies(sr=16000, n_fft=512)
    vowel = gaussian_filter1d(_db(np.sqrt((S[(f > 250) & (f < 3000)] ** 2).sum(0))), 0.015 / HOP_S)
    vowel = np.maximum(vowel, vowel.max() - 40)
    dip = 9.0 * (1.5 / 9.0) ** detail            # how deep a dip must be, in db
    gap = max(2, round(0.09 / HOP_S))
    peaks, _ = find_peaks(np.pad(vowel, 1, constant_values=-200), distance=gap)
    swells: list[int] = []                       # peaks with a real dip on both sides
    for p in peaks - 1:
        while swells and min(vowel[p], vowel[swells[-1]]) - vowel[swells[-1]: p + 1].min() < dip:
            if vowel[p] <= vowel[swells[-1]]:
                break
            swells.pop()
        else:
            swells.append(int(p))
    whole = gaussian_filter1d(_db(np.sqrt((S**2).sum(0))), 1)
    cuts = [_quietest(vowel, whole, p, q, dip) for p, q in zip(swells, swells[1:])]
    # a new vowel or note without a dip still changes the spectrum at once
    mel = librosa.power_to_db(librosa.feature.melspectrogram(S=S**2, sr=16000, n_mels=40) + 1e-8)
    mel = gaussian_filter1d(np.maximum(mel, mel.max() - 60), 2, axis=1)
    k = round(0.03 / HOP_S)
    change = np.zeros(mel.shape[1])
    change[k:-k] = np.maximum(mel[:, 2 * k:] - mel[:, :-2 * k], 0).mean(0)
    jumps, _ = find_peaks(change, height=9.0 - 6.0 * detail, distance=gap)
    cuts += [int(j) for j in jumps]
    out: list[float] = []
    shortest = 0.18 - 0.09 * detail
    for c in sorted(cuts):
        t = a + c * HOP_S
        if t - (out[-1] if out else a) >= shortest and b - t >= MIN_CHOP_S:
            out.append(t)
    return out


def _quietest(vowel, whole, p, q, dip) -> int:
    """Where to cut between two swells: the last quiet moment, so an s or t stays with the syllable it starts."""
    low = p + np.flatnonzero(vowel[p: q + 1] <= vowel[p: q + 1].min() + 0.7 * dip)
    return int(low[whole[low] <= whole[low].min() + 1.0][-1])


def label(start: float, end: float, ns: list[Note]) -> str:
    """The note heard longest inside a piece, or '' when none is sung."""
    held: dict[int, float] = {}
    for n in ns:
        o = min(end, n.end) - max(start, n.start)
        if o > 0:
            held[n.pitch] = held.get(n.pitch, 0) + o
    if not held:
        return ""
    best = max(held, key=held.get)
    return name(best) if held[best] >= 0.04 else ""


def piece(audio: np.ndarray, sr: int, start: float, end: float) -> np.ndarray:
    """One stretch, with 3 ms fades so a cut in the middle of a sound doesn't click."""
    i, j = max(0, round(start * sr)), min(audio.shape[1], round(end * sr))
    part = audio[:, i:j].copy()
    k = min(int(0.003 * sr), part.shape[1] // 2)
    if k and i > 0:
        part[:, :k] *= np.linspace(0, 1, k, dtype=np.float32)
    if k and j < audio.shape[1]:
        part[:, -k:] *= np.linspace(1, 0, k, dtype=np.float32)
    return part


def save(folder: Path, base: str, audio: np.ndarray, sr: int, pieces: list, ns: list[Note], fmt: str) -> list[Path]:
    width = max(2, len(str(len(pieces))))
    paths = []
    for i, (s, e) in enumerate(pieces, 1):
        note = label(s, e, ns)
        paths.append(audio_io.save(folder / f"{base} - {i:0{width}d} {note or 'no note'}", piece(audio, sr, s, e), sr, fmt))
    return paths
