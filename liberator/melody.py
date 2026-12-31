"""LIBERATOR+ MELODY: the sung melody as notes, and as a MIDI file.

Uses the pitch track that TUNE already makes. A least-cost path through the semitones turns the wobbly pitch into
steady notes: moving to another note has a price, so vibrato (which comes straight back) stays one note while a real
step, held for longer, is worth paying for.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, replace

import librosa
import numpy as np

from .tune import NOTES, Analysis

STEP = 0.01          # seconds per frame
SWITCH = 6.0         # price of changing note, in semitone-frames
MIN_NOTE_S = 0.09    # shorter than this next to another note is a slide or a scoop, not a note
SLIDE_S = 0.2        # and up to this long when the pitch only passes through
JOIN_GAP_S = 0.04    # a pitch dropout this short inside one held note is not a new note
PPQ = 480


@dataclass
class Note:
    start: float     # seconds
    end: float
    pitch: int       # midi number, 60 = c4
    velocity: int = 90


def name(pitch: int) -> str:
    return f"{NOTES[pitch % 12]}{pitch // 12 - 1}"


def notes(vocal: np.ndarray, sr: int, an: Analysis) -> list[Note]:
    found: list[Note] = []
    for s in an.segments:
        t = np.arange(s.marks[0] / sr, s.marks[-1] / sr, STEP)
        if len(t) < 3:
            continue
        sung = np.interp(t, s.marks / sr, s.midi) - an.tuning
        path = _steady(sung)
        edges = np.flatnonzero(np.diff(path)) + 1
        runs = [[int(a), int(b), int(path[a])] for a, b in zip([0, *edges], [*edges, len(path)])]
        for a, b, p in _absorb(runs, sung):
            found.append(Note(float(t[0] + a * STEP), float(t[0] + b * STEP), p))
    out: list[Note] = []
    for n in found:
        if out and out[-1].pitch == n.pitch and n.start - out[-1].end < JOIN_GAP_S:
            out[-1].end = n.end
        elif n.end - n.start >= 0.05:
            out.append(n)
    return _with_velocity([n for i, n in enumerate(out) if not _stray(out, i)], vocal, sr)


def _stray(ns: list[Note], i: int) -> bool:
    """A blip an octave or more from the notes around it: a breath or an s that was mistaken for singing."""
    near = [n.pitch for n in ns[max(0, i - 3): i] + ns[i + 1: i + 4]]
    return ns[i].end - ns[i].start < 0.12 and len(near) >= 3 and abs(ns[i].pitch - float(np.median(near))) >= 12


def _steady(midi: np.ndarray) -> np.ndarray:
    lo, hi = int(np.floor(midi.min())) - 1, int(np.ceil(midi.max())) + 1
    grid = np.arange(lo, hi + 1)
    cost = np.minimum(np.abs(midi[:, None] - grid[None]), 3.0)
    total = cost[0]
    back = np.zeros(cost.shape, int)
    for i in range(1, len(cost)):
        best = int(np.argmin(total))
        jump = total[best] + SWITCH < total
        back[i] = np.where(jump, best, np.arange(len(grid)))
        total = np.where(jump, total[best] + SWITCH, total) + cost[i]
    path = np.empty(len(cost), int)
    path[-1] = int(np.argmin(total))
    for i in range(len(cost) - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    return grid[path]


def _absorb(runs: list, sung: np.ndarray) -> list:
    """Give slides and scoops to the closer of their neighbours in pitch, shortest first."""
    def passing(k):
        a, b, p = runs[k]
        if b - a < MIN_NOTE_S / STEP:
            return True
        between = 0 < k < len(runs) - 1 and (runs[k - 1][2] - p) * (runs[k + 1][2] - p) < 0
        return between and b - a < SLIDE_S / STEP and abs(sung[b - 1] - sung[a]) > 0.7

    while len(runs) > 1:
        short = [k for k in range(len(runs)) if passing(k)]
        if not short:
            break
        i = min(short, key=lambda k: runs[k][1] - runs[k][0])
        a, b, p = runs[i]
        near = min((k for k in (i - 1, i + 1) if 0 <= k < len(runs)), key=lambda k: abs(runs[k][2] - p))
        runs[near][0], runs[near][1] = min(a, runs[near][0]), max(b, runs[near][1])
        del runs[i]
        merged = [runs[0]]
        for r in runs[1:]:
            if r[2] == merged[-1][2]:
                merged[-1][1] = r[1]
            else:
                merged.append(r)
        runs = merged
    return runs


def _with_velocity(ns: list[Note], vocal, sr) -> list[Note]:
    if not ns:
        return ns
    mono = vocal.mean(0)
    level = np.array([np.sqrt(np.mean(mono[int(n.start * sr): max(int(n.end * sr), int(n.start * sr) + 1)] ** 2) + 1e-12)
                      for n in ns])
    db = 20 * np.log10(level)
    db -= np.percentile(db, 90)
    return [replace(n, velocity=int(np.clip(105 + 2.2 * d, 30, 127))) for n, d in zip(ns, db)]


def moved(ns: list[Note], warp, shift: float) -> list[Note]:
    """The same notes on another timeline and in another key, to fit a remixed vocal."""
    out = []
    for n in ns:
        a, b = float(warp(n.start)), float(warp(n.end))
        if b > 0:
            out.append(replace(n, start=max(0.0, a), end=b, pitch=n.pitch + round(shift)))
    return out


def midi_file(ns: list[Note], bpm: float) -> bytes:
    """One-track MIDI file. Second 0 of the vocal is tick 0, so both line up from the same spot in a project at `bpm`."""
    tick = lambda s: max(0, round(s * bpm / 60 * PPQ))
    events = []
    for n in ns:
        a = tick(n.start)
        events += [(a, 1, bytes([0x90, n.pitch, n.velocity])), (max(tick(n.end), a + 1), 0, bytes([0x80, n.pitch, 0]))]
    title = b"vocal melody"
    body = b"\x00\xff\x03" + bytes([len(title)]) + title
    body += b"\x00\xff\x51\x03" + round(60e6 / bpm).to_bytes(3, "big") + b"\x00\xff\x58\x04\x04\x02\x18\x08"
    now = 0
    for at, _, message in sorted(events):    # at the same tick, notes end before new ones start
        body += _varlen(at - now) + message
        now = at
    body += b"\x00\xff\x2f\x00"
    return b"MThd" + struct.pack(">IHHH", 6, 0, 1, PPQ) + b"MTrk" + struct.pack(">I", len(body)) + body


def _varlen(n: int) -> bytes:
    out = [n & 0x7F]
    while n := n >> 7:
        out.append(0x80 | n & 0x7F)
    return bytes(reversed(out))


def sketch(ns: list[Note], vocal: np.ndarray, sr: int) -> np.ndarray:
    """The notes on a plain tone in one ear and the vocal in the other, to check one against the other."""
    tone = np.zeros(vocal.shape[1])
    for n in ns:
        a, b = int(n.start * sr), min(int(n.end * sr), len(tone))
        if b - a < 2:
            continue
        t = np.arange(b - a) / sr
        f = float(librosa.midi_to_hz(n.pitch))
        env = np.minimum(1, np.minimum(t / 0.01, (t[-1] - t) / 0.03)) * (0.35 + 0.65 * np.exp(-3 * t)) * n.velocity / 127
        tone[a:b] += env * (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t))
    voice = vocal.mean(0)
    peak = lambda x: max(float(np.max(np.abs(x))), 1e-6)
    return np.stack([0.7 * voice / peak(voice), 0.35 * tone / peak(tone)]).astype(np.float32)
