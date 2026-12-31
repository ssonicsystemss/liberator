"""LIBERATOR+ REMIX: put the vocal on another track's beat and in its key.

The beat comes from the whole song, not the voice: the drums in the backing say where each beat is. Every beat is then
placed on a straight grid at the wanted bpm, so a song that drifts comes out steady. Second 0 of the result is always
the start of a bar.

Stretching is waveform-similarity overlap-add (WSOLA): it repeats or skips whole periods of the voice, which suits a
single singer better than a phase vocoder. A key change is a stretch plus a resample, then the spectral envelope is put
back where it was so the singer keeps their own size.
"""
from __future__ import annotations

from dataclasses import dataclass

import librosa
import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.signal import fftconvolve

from .tune import NOTES

SR_B = 22050
HOP_B = 128
LATE_S = 0.0105     # the onset curve peaks this long after a drum is hit (measured on known beats)
BPM_MIN, BPM_MAX = 40.0, 260.0
RELATIVE = {"major": 0, "minor": 3}     # semitones up to the major key with the same notes


@dataclass
class Beat:
    bpm: float
    beats: np.ndarray       # seconds of each beat, covering the whole song
    steady: bool            # one tempo from start to end
    downbeat: int           # index (0..3) of the first beat that starts a bar; a guess


# ---------------- finding the beat ----------------

def find_beat(instrumental: np.ndarray, sr: int, bpm: float | None = None) -> Beat | None:
    """bpm: use this tempo instead of finding one. None when the backing has no beat to find."""
    n_s = instrumental.shape[1] / sr
    y = librosa.resample(instrumental.mean(0), orig_sr=sr, target_sr=SR_B)
    if np.sqrt(np.mean(y**2)) < 1e-3 or n_s < 4:
        return _grid(bpm, 0.0, n_s) if bpm else None
    drums = librosa.effects.percussive(y, margin=2.0)
    if np.sqrt(np.mean(drums**2)) < 1e-4:
        drums = y
    onset = librosa.onset.onset_strength(y=drums, sr=SR_B, hop_length=HOP_B, n_fft=1024)
    if not onset.any():
        return _grid(bpm, 0.0, n_s) if bpm else None
    rate = SR_B / HOP_B
    if bpm:
        start = bpm
    else:
        start = float(np.atleast_1d(librosa.feature.tempo(onset_envelope=onset, sr=SR_B, hop_length=HOP_B))[0])
    exact, first = _fit(onset, rate, start, 0.0 if bpm else 0.04)
    beat = _grid(exact, first - LATE_S, n_s)
    _, at = librosa.beat.beat_track(onset_envelope=onset, sr=SR_B, hop_length=HOP_B, start_bpm=start, tightness=200,
                                    units="time")
    if len(at) >= 8:
        # Does the single tempo hold? Half a beat off is only the off-beat taking over for a while.
        # Quiet breaks have no say: there the tracker is only guessing.
        half = 30 / exact
        off = np.abs((at - first + half / 2) % half - half / 2)
        hit = onset[np.minimum((at * rate).round().astype(int), len(onset) - 1)]
        if np.percentile(off[hit >= 0.3 * np.median(hit)], 85) > 0.025:
            beat = _tracked(at - LATE_S, n_s)
    beat.downbeat = _downbeat(y, onset, rate, beat.beats)
    return beat


def _fit(onset, rate, bpm, reach):
    """Best single tempo within ±reach of bpm, and the time of its first beat."""
    x = onset - gaussian_filter1d(onset, rate * 0.5)
    t = np.arange(len(x)) / rate
    weights = (1.0, 0.7, 0.5)            # the beat, its halves, its quarters

    def spectrum(f):
        return [w * np.sum(x * np.exp(-2j * np.pi * f * h * t)) for h, w in zip((1, 2, 4), weights)]

    if reach:
        width = reach * bpm
        for _ in range(3):
            tries = np.linspace(bpm - width, bpm + width, 161)
            bpm = float(tries[np.argmax([sum(abs(c) for c in spectrum(b / 60)) for b in tries])])
            width /= 40
        whole = round(bpm)               # most music is made at a whole bpm; take it if the end of the song agrees
        if abs(whole - bpm) / bpm * t[-1] < 0.02:
            bpm = float(whole)
    f = bpm / 60
    phases = np.linspace(0, 1, 400, endpoint=False)
    c = spectrum(f)
    phase = phases[np.argmax(sum(np.real(k * np.exp(2j * np.pi * phases * h)) for k, h in zip(c, (1, 2, 4))))]
    return bpm, phase / f


def _grid(bpm, first, n_s) -> Beat:
    period = 60 / bpm
    first = first % period
    return Beat(float(bpm), first + period * np.arange(int((n_s - first) / period) + 2), True, 0)


def _tracked(at, n_s) -> Beat:
    """Beats of a song that drifts: smooth out the tracker's jitter and carry the tempo on to both ends."""
    gaps = np.diff(at)
    period = float(np.median(gaps))
    k = np.concatenate([[0], np.cumsum(np.maximum(1, np.round(gaps / period)))])
    beats = np.interp(np.arange(int(k[-1]) + 1), k, at)
    line = np.polyval(np.polyfit(np.arange(len(beats)), beats, 1), np.arange(len(beats)))
    beats = line + gaussian_filter1d(beats - line, 1.5, mode="nearest")
    head, tail = np.mean(np.diff(beats[:9])), np.mean(np.diff(beats[-9:]))
    before = beats[0] - head * np.arange(int(beats[0] / head), 0, -1)
    after = beats[-1] + tail * np.arange(1, max(0, int((n_s - beats[-1]) / tail)) + 2)
    beats = np.concatenate([before, beats, after])
    return Beat(round(60 / float(np.mean(np.diff(beats))), 2), beats, False, 0)


def _downbeat(y, onset, rate, beats) -> int:
    """Which of every four beats sounds most like a one: low drum, and a change of harmony."""
    inside = beats[(beats > 0.1) & (beats < len(y) / SR_B - 0.3)]
    skipped = int(np.sum(beats <= 0.1))
    if len(inside) < 16:
        return 0
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=512))
    low = S[: int(120 / (SR_B / 2048)) + 1].sum(0)
    fr = SR_B / 512
    kick = np.array([low[int((b - 0.02) * fr): int((b + 0.12) * fr) + 1].max() for b in inside])
    chroma = librosa.feature.chroma_stft(S=S**2, sr=SR_B)
    mid = [chroma[:, int(a * fr): max(int(b * fr), int(a * fr) + 1)].mean(1) for a, b in zip(inside, inside[1:])]
    change = np.array([0.0] + [float(np.abs(b - a).sum()) for a, b in zip(mid, mid[1:])] + [0.0])
    z = lambda v: (v - v.mean()) / (v.std() + 1e-9)
    score = z(kick) + 1.5 * z(change)
    return (int(np.argmax([score[i::4].mean() for i in range(4)])) + skipped) % 4


# ---------------- deciding what to do ----------------

def semitones(song_key: str, to_key: str) -> int:
    """Shortest way from one key to the other. Major and minor meet at the keys that share their notes."""
    home = lambda k: (NOTES.index(k.split()[0]) + RELATIVE[k.split()[1]]) % 12
    return (home(to_key) - home(song_key) + 5) % 12 - 5


def landed_key(song_key: str, shift: int) -> str:
    note, scale = song_key.split()
    return f"{NOTES[(NOTES.index(note) + shift) % 12]} {scale}"


class Plan:
    """Where every moment of the song goes."""

    def __init__(self, beat: Beat, bpm: float, first_beat: int = 0):
        """first_beat: 0..3 beats added to the guess of where the bar starts."""
        ratio = bpm / beat.bpm
        self.octave = 0
        while ratio > 2**0.5 + 1e-9:     # 140 onto a song at 70 is the same beat counted twice as fast
            ratio, self.octave = ratio / 2, self.octave + 1
        while ratio < 2**-0.5 - 1e-9:
            ratio, self.octave = ratio * 2, self.octave - 1
        self.speed = ratio
        self.bpm = bpm
        self.beats = beat.beats
        self.period = 60 / (bpm / 2.0**self.octave)
        bar = 4 if self.octave >= 0 else 4 * 2 ** -self.octave
        one = (beat.downbeat + first_beat) % 4
        when = lambda k: self.beats[k] if k >= 0 else self.beats[0] + k * (self.beats[1] - self.beats[0])
        while when(one) > 1e-3:          # start early enough to keep all of the song
            one -= bar
        self.one = one
        k = np.arange(len(self.beats))
        self.out = (k - one) * self.period
        # one period either way, so the ends carry on at the song's own tempo
        a, b = self.beats[1] - self.beats[0], self.beats[-1] - self.beats[-2]
        self.src = np.concatenate([[self.beats[0] - 16 * a], self.beats, [self.beats[-1] + 16 * b]])
        self.dst = np.concatenate([[self.out[0] - 16 * self.period], self.out, [self.out[-1] + 16 * self.period]])

    def warp(self, t):
        return np.interp(t, self.src, self.dst)

    def back(self, t):
        return np.interp(t, self.dst, self.src)


# ---------------- moving the sound ----------------

def render(vocal: np.ndarray, sr: int, plan: Plan, shift: float = 0.0) -> np.ndarray:
    """shift: semitones, fractions allowed."""
    length = int(np.ceil(plan.warp(vocal.shape[1] / sr) * sr))
    r = 2 ** (shift / 12)
    if abs(shift) < 1e-3:
        return _wsola(vocal, sr, plan.back, length)
    long = _wsola(vocal, sr, lambda t: plan.back(t / r), int(np.ceil(length * r)))
    y = librosa.resample(long, orig_sr=sr * r, target_sr=sr)
    y = y[:, :length] if y.shape[1] >= length else np.pad(y, ((0, 0), (0, length - y.shape[1])))
    return _keep_size(y, sr, r)


def _wsola(x, sr, back, length):
    """x read at back(t) for every output second t, without changing pitch."""
    half = int(0.018 * sr)                # step between frames; each frame is two steps long
    slack = int(0.009 * sr)               # far enough to line up the lowest voices
    win = np.hanning(2 * half + 1)[:-1]
    pad = 3 * half + slack
    src = np.pad(x, ((0, 0), (pad, pad + 2 * half)))
    mono = src.mean(0).astype(np.float64)
    power = np.concatenate([[0], np.cumsum(mono**2)])
    out = np.zeros((x.shape[0], length + 4 * half))
    frames = length // half + 2
    want = np.round(back(np.arange(-1, frames) * half / sr) * sr).astype(int) + pad
    end = src.shape[1] - 2 * half - slack - 1
    at = None
    for k, a in enumerate(want):
        if a < slack or a >= end:         # before the song starts, or after it ends
            at = None
            continue
        c = a
        if at is not None and at + 3 * half < src.shape[1]:
            follow = at + half            # what would come next if nothing changed
            if abs(follow - a) <= 2:
                c = follow
            else:
                ref = mono[follow: follow + 2 * half]
                e = power[a - slack + 2 * half: a + slack + 1 + 2 * half] - power[a - slack: a + slack + 1]
                if e.max() > 1e-8 and ref @ ref > 1e-8:
                    area = mono[a - slack: a + slack + 2 * half]
                    match = fftconvolve(area, ref[::-1], "valid")
                    c = a - slack + int(np.argmax(match / np.sqrt(e + 1e-6)))
        out[:, k * half: (k + 2) * half] += src[:, c: c + 2 * half] * win
        at = c
    return out[:, half: half + length].astype(np.float32)


def _keep_size(y, sr, r):
    """Undo the shift of the vocal tract (formants) that resampling caused; the notes stay where they are."""
    n, hop = 2048, 512
    freqs = np.arange(n // 2 + 1, dtype=float)
    top = (n // 2) / max(r, 1.0)
    fade = np.clip((top - freqs) / (0.08 * top), 0, 1)
    wide = 2 * round(210 / (sr / n)) + 1  # hz: bridges the gaps between the partials of all but the highest notes
    out = np.empty_like(y)
    Y = [librosa.stft(c.astype(np.float32), n_fft=n, hop_length=hop) for c in y]
    level = np.log(np.sqrt(sum(np.abs(c) ** 2 for c in Y)) + 1e-6)
    for a in range(0, level.shape[1], 2000):
        tops = maximum_filter1d(level[:, a: a + 2000], wide, axis=0)
        smooth = gaussian_filter1d(tops, wide / 4, axis=0)
        where = np.minimum(freqs * r, n // 2)
        lo = np.minimum(where.astype(int), n // 2 - 1)
        part = (where - lo)[:, None]
        wanted = smooth[lo] * (1 - part) + smooth[lo + 1] * part
        gain = np.exp(np.clip((wanted - smooth) * fade[:, None], -1.6, 1.6))
        for c in Y:
            c[:, a: a + 2000] *= gain
    for i, c in enumerate(Y):
        out[i] = librosa.istft(c, hop_length=hop, length=y.shape[1])
    return out


def with_clicks(y: np.ndarray, sr: int, bpm: float) -> np.ndarray:
    """The vocal over a metronome, higher on the first beat of each bar, to hear whether it sits right."""
    peak = max(float(np.max(np.abs(y))), 1e-6)
    out = 0.7 * y / peak
    t = np.arange(int(0.04 * sr)) / sr
    for k in range(int(y.shape[1] / sr * bpm / 60) + 1):
        i = round(k * 60 / bpm * sr)
        c = 0.3 * np.sin(2 * np.pi * (1760 if k % 4 == 0 else 1175) * t) * np.exp(-t * 120)
        c = c[: max(0, y.shape[1] - i)]
        out[:, i: i + len(c)] += c
    return out.astype(np.float32)
