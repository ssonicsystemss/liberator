"""Procedural electronic instrumentals for controlled stress tests (no copyrighted material).

Styles approximate the spectral/dynamic properties that make vocal separation hard in
hardstyle / rawstyle / frenchcore / trance / DnB: distorted pitched kicks with long tails,
detuned supersaw stacks in the vocal range, saturated reese bass, dense hats, and
brickwall-style master clipping. They are NOT musical recreations of any existing track.
"""
from __future__ import annotations

import numpy as np

SR = 44100
RNG = np.random.default_rng(1234)


def _saw(f, t, phase=0.0):
    return 2 * ((f * t + phase) % 1.0) - 1


def distorted_kick(sr=SR, f0=55, length=0.45, drive=12.0, tail_pitch=1.0):
    t = np.arange(int(sr * length)) / sr
    f = f0 * tail_pitch + 400 * np.exp(-t * 45)
    ph = 2 * np.pi * np.cumsum(f) / sr
    body = np.sin(ph) * np.exp(-t * 4.0)
    click = RNG.standard_normal(len(t)) * np.exp(-t * 300) * 0.4
    k = np.tanh(drive * (body + click)) * np.minimum(1, (length - t) * 40)
    return k


def supersaw(freq, dur, sr=SR, voices=7, detune=0.25):
    t = np.arange(int(sr * dur)) / sr
    out = np.zeros((2, len(t)))
    for v in range(voices):
        d = (v - voices // 2) / (voices // 2) * detune / 12
        f = freq * 2 ** d
        pan = (v / (voices - 1)) if voices > 1 else 0.5
        s = _saw(f, t, RNG.random())
        out[0] += s * (1 - pan)
        out[1] += s * pan
    env = np.minimum(1, t * 50) * np.minimum(1, (dur - t) * 30)
    return out / voices * env


def reese(freq, dur, sr=SR):
    t = np.arange(int(sr * dur)) / sr
    s = _saw(freq, t) + _saw(freq * 1.008, t, 0.3)
    return np.tanh(3 * s) * 0.5


def hats(n, sr=SR, bpm=150):
    out = np.zeros(n)
    step = int(sr * 60 / bpm / 4)
    for i in range(0, n - 2000, step):
        b = RNG.standard_normal(2000) * np.exp(-np.arange(2000) / 250)
        out[i:i + 2000] += np.diff(np.concatenate(([0], b))) * 0.3
    return out


CHORDS = [[57, 60, 64], [53, 57, 60], [55, 59, 62], [52, 55, 59]]  # Am F G Em (generic)


def midi(m):
    return 440 * 2 ** ((m - 69) / 12)


def make(style: str, n: int, sr=SR) -> np.ndarray:
    """Return [2, n] float32 instrumental in the given style."""
    bpm = {"hardstyle": 150, "rawstyle": 155, "frenchcore": 200, "trance": 138, "dnb": 174}[style]
    beat = int(sr * 60 / bpm)
    out = np.zeros((2, n))
    # kicks
    if style == "dnb":
        kick = distorted_kick(sr, f0=50, length=0.25, drive=3)
        pattern = [0, 2.5]  # per 4 beats
        for bar in range(0, n, beat * 4):
            for p in pattern:
                i = bar + int(p * beat)
                seg = kick[: max(0, min(len(kick), n - i))]
                out[:, i:i + len(seg)] += seg * 0.8
        snare = RNG.standard_normal(int(0.2 * sr)) * np.exp(-np.arange(int(0.2 * sr)) / (0.04 * sr))
        for bar in range(beat, n, beat * 2):
            seg = snare[: max(0, min(len(snare), n - bar))]
            out[:, bar:bar + len(seg)] += seg * 0.5
    else:
        drive = {"hardstyle": 10, "rawstyle": 25, "frenchcore": 30, "trance": 2}[style]
        length = {"hardstyle": 0.4, "rawstyle": 0.38, "frenchcore": 0.28, "trance": 0.35}[style]
        kick = distorted_kick(sr, f0=50 if style != "trance" else 48, length=length, drive=drive)
        for i in range(0, n, beat):
            seg = kick[: max(0, min(len(kick), n - i))]
            out[:, i:i + len(seg)] += seg * 0.9
    # harmonic layer
    bar_len = beat * 4
    for bi, start in enumerate(range(0, n, bar_len)):
        chord = CHORDS[bi % len(CHORDS)]
        dur = min(bar_len, n - start) / sr
        if dur <= 0.01:
            break
        lead = sum(supersaw(midi(m + 12), dur, sr) for m in chord) / 3
        if style in ("hardstyle", "rawstyle", "trance", "frenchcore"):
            # off-beat gating typical of trance/hardstyle leads
            t = np.arange(lead.shape[1]) / sr
            gate = 0.35 + 0.65 * (((t * bpm / 60) % 1) > 0.5) if style == "trance" else 1.0
            out[:, start:start + lead.shape[1]] += lead * gate * 0.45
        bass = reese(midi(chord[0] - 24), dur, sr)
        out[:, start:start + len(bass)] += bass * (0.5 if style == "dnb" else 0.25)
    out += hats(n, sr, bpm) * 0.5
    # "mastering": heavy saturation + clip, like loud electronic masters
    out = out / (np.max(np.abs(out)) + 1e-9)
    if style in ("rawstyle", "frenchcore", "hardstyle"):
        out = np.tanh(out * 2.5) / np.tanh(2.5)
    return (out * 0.7).astype(np.float32)


def formant_lead(notes_hz, n, sr=SR, bpm=150):
    """Saw lead in the vocal register shaped by moving vowel formants (vocal-chop-like synth).
    Deliberately overlaps the voice spectrally and timbrally — the hardest case for separators."""
    from scipy import signal as sg
    step = int(sr * 60 / bpm / 2)
    out = np.zeros(n)
    t_all = np.arange(n) / sr
    for k, i in enumerate(range(0, n, step)):
        f = notes_hz[k % len(notes_hz)]
        seg = min(step, n - i)
        t = t_all[:seg]
        s = _saw(f * (1 + 0.006 * np.sin(2 * np.pi * 5.5 * t)), t)
        env = np.minimum(1, t * 80) * np.exp(-t * 3)
        out[i:i + seg] += s * env
    formants = [(730, 1090, 2440), (270, 2290, 3010), (570, 840, 2410)]  # a, i, u
    y = np.zeros(n)
    blk = int(sr * 0.5)
    for b, i in enumerate(range(0, n, blk)):
        seg = out[i:i + blk]
        acc = np.zeros_like(seg)
        for fc in formants[b % 3]:
            bb, aa = sg.iirpeak(fc, 6, fs=sr)
            acc += sg.lfilter(bb, aa, seg)
        y[i:i + blk] = acc
    return y / (np.max(np.abs(y)) + 1e-9)


def reverb(x, sr=SR, rt60=1.8, wet=0.35):
    """Synthetic stereo exponential-decay noise reverb (convolution)."""
    from scipy.signal import fftconvolve
    n = int(sr * rt60)
    t = np.arange(n) / sr
    rng = np.random.default_rng(99)
    out = np.empty_like(x)
    for c in range(2):
        ir = rng.standard_normal(n) * np.exp(-6.9 * t / rt60)
        ir /= np.sqrt(np.sum(ir**2))
        out[c] = (1 - wet) * x[c] + wet * fftconvolve(x[c], ir)[: x.shape[1]]
    return out


def make_hard(style: str, n: int, sr=SR) -> np.ndarray:
    """Harder variant (Set E2): base style + vocal-register formant lead + reverb + heavier saturation."""
    base = make(style, n, sr).astype(np.float64)
    bpm = {"hardstyle": 150, "rawstyle": 155, "frenchcore": 200, "trance": 138, "dnb": 174}[style]
    lead = formant_lead([midi(m) for m in (64, 67, 69, 72, 69, 67)], n, sr, bpm)
    x = base + 0.45 * np.stack([lead, lead])
    x = reverb(x, sr)
    x = x / (np.max(np.abs(x)) + 1e-9)
    x = np.tanh(x * 3.0) / np.tanh(3.0)
    return (x * 0.7).astype(np.float32)


def mix(vocal: np.ndarray, inst: np.ndarray, vocal_rel_db: float = -2.0, master_clip: bool = True):
    """Mix a reference vocal over an instrumental, then apply a loud-master clip.
    Returns (mix, vocal_ref, inst_ref) where refs are the exact post-gain components.
    Master clipping is non-linear, so refs are the pre-clip components (as in real masters:
    true stems are not recoverable sample-exactly from a clipped master)."""
    n = min(vocal.shape[1], inst.shape[1])
    v, i = vocal[:, :n], inst[:, :n]
    rv, ri = np.sqrt(np.mean(v**2)) + 1e-9, np.sqrt(np.mean(i**2)) + 1e-9
    v = v * (ri / rv) * 10 ** (vocal_rel_db / 20)
    m = v + i
    peak = np.max(np.abs(m))
    g = 0.98 / peak
    m, v, i = m * g, v * g, i * g
    if master_clip:
        m = np.clip(m * 1.6, -0.98, 0.98)  # ~4 dB into a hard clipper
        v, i = v * 1.6, i * 1.6
    return m.astype(np.float32), v.astype(np.float32), i.astype(np.float32)
