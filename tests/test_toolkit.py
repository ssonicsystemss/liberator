"""Tests for remix, chop and melody (no GPU, no songs needed). Run: .venv\\Scripts\\python -m tests.test_toolkit"""
from __future__ import annotations

import struct
import tempfile
from pathlib import Path

import numpy as np

from liberator import audio_io, chop, melody, remix, tune

SR = 44100


def _voice(notes, vibrato=0.0):
    """[(start, end, midi), ...] sung on a buzzy vowel."""
    n = int((notes[-1][1] + 0.5) * SR)
    out = np.zeros(n)
    for a, b, m in notes:
        t = np.arange(int((b - a) * SR)) / SR
        f = 440 * 2 ** ((m + vibrato * np.sin(2 * np.pi * 5.5 * t) - 69) / 12)
        ph = 2 * np.pi * np.cumsum(f) / SR
        v = sum(np.sin(ph * k) * np.exp(-((k * f.mean() - 700) / 900) ** 2) for k in range(1, 25)) * 0.15
        v *= np.minimum(1, np.minimum(t / 0.02, (t[-1] - t) / 0.03))
        out[int(a * SR): int(a * SR) + len(v)] += v
    return np.stack([out, out * 0.6]).astype(np.float32)


def _drums(bpm, seconds, first=0.3, drift=0.0):
    """Kick, snare and hats in four. Returns the audio and where every beat is."""
    rng = np.random.default_rng(0)
    beats = [first]
    while beats[-1] < seconds:
        beats.append(beats[-1] + 60 / (bpm * (1 + drift * np.sin(2 * np.pi * beats[-1] / 40))))
    out = np.zeros(int((seconds + 1) * SR))
    t = np.arange(int(0.2 * SR)) / SR
    kick = np.sin(2 * np.pi * (50 * t + 2 * (1 - np.exp(-30 * t)))) * np.exp(-14 * t) * 0.7
    snare = rng.standard_normal(len(t)) * np.exp(-25 * t) * 0.3
    hat = np.diff(rng.standard_normal(len(t) + 1)) * np.exp(-80 * t) * 0.1
    for i, b in enumerate(beats[:-1]):
        for x, at in ((hat, b), (hat, (b + beats[i + 1]) / 2), (snare if i % 2 else kick, b)):
            out[int(at * SR): int(at * SR) + len(t)] += x[: len(out) - int(at * SR)]
    out = out[: int(seconds * SR)]
    return np.stack([out, out]).astype(np.float32), np.array(beats)


def _pitch_of(y):
    s = tune.analyse(y, np.zeros_like(y), SR).segments
    return np.concatenate([q.marks for q in s]) / SR, np.concatenate([q.midi for q in s])


def test_beat_is_found_to_a_few_ms_also_when_the_song_drifts():
    for bpm, drift in ((93, 0.0), (87.37, 0.0), (120, 0.01)):
        y, beats = _drums(bpm, 60, drift=drift)
        b = remix.find_beat(y, SR)
        assert b.steady == (drift == 0), (bpm, drift, b.steady)
        assert abs(b.bpm - bpm) < (0.02 if not drift else 1.0), b.bpm
        mine = b.beats[(b.beats > 1) & (b.beats < 58)]
        off = np.abs(mine[:, None] - beats[None]).min(1)
        assert off.max() < 0.008, (bpm, drift, off.max())


def test_silent_backing_needs_a_typed_bpm():
    quiet = np.zeros((2, SR * 10), np.float32)
    assert remix.find_beat(quiet, SR) is None
    assert remix.find_beat(quiet, SR, 100).bpm == 100


def test_drifting_song_lands_on_a_straight_grid():
    y, beats = _drums(100, 40, first=0.35, drift=0.02)
    sung = [(b, b + 0.25, 57) for b in beats[8:40:2]]      # a note on every other beat
    v = _voice(sung)
    v = np.pad(v, ((0, 0), (0, max(0, y.shape[1] - v.shape[1]))))[:, : y.shape[1]]
    plan = remix.Plan(remix.find_beat(y, SR), 110)
    out = remix.render(v, SR, plan)
    level = np.abs(out[0])
    period = 60 / 110
    for b in beats[8:36:2]:
        at = plan.warp(b)
        assert abs(at / period - round(at / period)) * period < 0.008, at       # on the grid
        i = int(at * SR)
        assert level[i - 2000: i - 500].max() < 0.02 < level[i + 1500: i + 3000].max(), at   # and the sound is there


def test_double_time_is_not_stretched():
    plan = remix.Plan(remix._grid(70, 0.2, 60), 140)
    assert plan.speed == 1 and plan.octave == 1
    assert abs((plan.warp(10) - plan.warp(5)) - 5) < 1e-9
    assert plan.warp(0) >= 0 and abs(plan.warp(0.2) % (4 * 60 / 140)) < 1e-9     # bar starts on the grid, nothing lost


def test_key_change_hits_the_note_and_keeps_length_and_stereo():
    v = _voice([(0.5, 2.0, 57), (2.2, 3.5, 60)])
    plan = remix.Plan(remix._grid(100, 0.0, v.shape[1] / SR), 100)
    same = remix.render(v, SR, plan)
    assert np.allclose(same[:, 2000: v.shape[1] - 2000], v[:, 2000:-2000], atol=1e-3)   # nothing asked, nothing changed
    for shift in (3, -4):
        y = remix.render(v, SR, plan, shift)
        at, midi = _pitch_of(y)
        assert abs(np.median(midi[(at > 0.7) & (at < 1.8)]) - 57 - shift) < 0.05
        assert abs(np.median(midi[(at > 2.4) & (at < 3.3)]) - 60 - shift) < 0.05
        assert np.allclose(y[1], 0.6 * y[0], atol=1e-3)
        centre = lambda x: (lambda S, f: (S * f).sum() / S.sum())(np.abs(np.fft.rfft(x[0])) ** 2, np.fft.rfftfreq(x.shape[1], 1 / SR))
        moved = centre(y) / centre(v)
        assert abs(np.log2(moved)) < 0.45 * abs(shift) / 12, moved                       # the vowel stays put


def test_keys():
    assert remix.semitones("a minor", "c major") == 0
    assert remix.semitones("a minor", "b minor") == 2
    assert remix.semitones("c major", "a major") == -3
    assert remix.landed_key("a minor", remix.semitones("a minor", "e major")) == "c# minor"
    assert all(-5 <= remix.semitones(a, b) <= 6 for a in tune.KEYS[1:] for b in tune.KEYS[1:])


def test_vibrato_stays_one_note():
    sung = [(0.3, 1.5, 57), (1.6, 2.4, 60), (2.5, 2.7, 62), (2.8, 3.8, 57)]
    v = _voice(sung, vibrato=0.8)
    ns = melody.notes(v, SR, tune.analyse(v, np.zeros_like(v), SR))
    assert [n.pitch for n in ns] == [57, 60, 62, 57], ns
    assert all(abs(n.start - a) < 0.06 and abs(n.end - b) < 0.09 for n, (a, b, _) in zip(ns, sung)), ns


def test_midi_file_reads_back():
    ns = [melody.Note(0.5, 1.0, 60, 100), melody.Note(1.0, 1.5, 60, 80), melody.Note(2.0, 4.0, 67, 90)]
    data = melody.midi_file(ns, 120)
    assert data[:4] == b"MThd" and struct.unpack(">IHHH", data[4:14]) == (6, 0, 1, melody.PPQ)
    assert struct.unpack(">I", data[18:22])[0] == len(data) - 22
    i, now, on, got = 22, 0, {}, []
    while i < len(data):
        delta = 0
        while True:
            delta = delta << 7 | data[i] & 0x7F
            i += 1
            if not data[i - 1] & 0x80:
                break
        now += delta
        if data[i] == 0xFF:
            if data[i + 1] == 0x51:
                assert int.from_bytes(data[i + 3: i + 6], "big") == 500000
            i += 3 + data[i + 2]
        else:
            kind, pitch = data[i] & 0xF0, data[i + 1]
            if kind == 0x90:
                on[pitch] = now
            else:
                got.append((on.pop(pitch), now, pitch))
            i += 3
    assert got == [(480, 960, 60), (960, 1440, 60), (1920, 3840, 67)] and not on


def test_chops_follow_phrases_and_syllables():
    sung = [(0.5, 0.9, 57), (0.96, 1.4, 59), (1.46, 1.9, 60), (3.0, 3.4, 57), (3.46, 3.9, 55)]
    v = _voice(sung)
    phrases = chop.suggest(v, SR, "phrases")
    assert len(phrases) == 2 and abs(phrases[0][0] - 0.5) < 0.05 and abs(phrases[1][0] - 3.0) < 0.05, phrases
    pieces = chop.suggest(v, SR, "syllables")
    assert len(pieces) == 5, pieces
    assert all(abs(p[0] - s[0]) < 0.04 for p, s in zip(pieces, sung)), pieces
    assert all(a[1] <= b[0] for a, b in zip(pieces, pieces[1:]))
    ns = melody.notes(v, SR, tune.analyse(v, np.zeros_like(v), SR))
    with tempfile.TemporaryDirectory() as td:
        paths = chop.save(Path(td), "a feat. b", v, SR, pieces, ns, "wav24")
        assert [p.name for p in paths] == [f"a feat. b - 0{i + 1} {n}.wav" for i, n in enumerate(["a3", "b3", "c4", "a3", "g3"])]
        y, _ = audio_io.load(paths[0])
        assert y.shape[1] == round(pieces[0][1] * SR) - round(pieces[0][0] * SR)
    assert chop.suggest(np.zeros((2, SR), np.float32), SR) == []


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("PASS", k)
