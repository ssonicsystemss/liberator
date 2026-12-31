"""Invariant tests (no GPU needed). Run: .venv\\Scripts\\python -m tests.test_invariants"""
from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np

from liberator import audio_io, ensemble, master, purify, verify


def _sig(sr=44100, s=6.0, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(sr * s)) / sr
    f = 220 * (1 + 0.02 * np.sin(2 * np.pi * 5 * t))
    v = sum(np.sin(2 * np.pi * np.cumsum(f) / sr * k) / k for k in range(1, 12)) * 0.1
    v *= (np.sin(np.pi * t / 1.5) ** 2)
    return np.stack([v, v * 0.9]).astype(np.float32) + rng.standard_normal((2, len(t))).astype(np.float32) * 1e-4


def test_lengths_and_alignment():
    sr = 44100
    for n_extra in (0, 1, 333):
        x = _sig(sr)[:, : 44100 * 5 + n_extra]
        for name, fn in master.STAGES.items():
            y, _ = fn(x, sr)
            assert y.shape == x.shape, (name, y.shape, x.shape)
            # zero-latency: cross-correlation peak at lag 0
            c = np.correlate(y[0, 20000:60000], x[0, 20000:60000], mode="full")
            assert abs(int(np.argmax(c)) - 39999) <= 1, f"{name} shifted the signal"
        y, _ = purify.gap_expander(x, sr)
        assert y.shape == x.shape
        y, _ = purify.spectral_bleed_suppress(x, x[::-1] * 0.5, sr)
        assert y.shape == x.shape
        for m in ("avg_wave", "max_spec", "min_spec"):
            assert ensemble.ensemble([x, x * 0.9], m).shape == x.shape


def test_loudness_gain_is_pure_gain_and_respects_ceiling():
    x = _sig()
    y, info = master.loudness_gain(x, 44100, -14.0, -1.0)
    g = y[0, 1000] / x[0, 1000]
    assert np.allclose(y, x * g, atol=1e-6), "loudness stage must be a pure gain"
    assert info["output_true_peak_dbtp"] <= -0.99


def test_export_roundtrip_lossless():
    x = _sig()
    with tempfile.TemporaryDirectory() as td:
        p = audio_io.save(Path(td) / "a", x, 44100, "wav32f")
        y, sr = audio_io.load(p)
        assert sr == 44100 and np.array_equal(x, y)
        p = audio_io.save(Path(td) / "b", x, 48000, "flac24")
        y, sr = audio_io.load(p)
        assert sr == 48000 and np.max(np.abs(x - y)) < 2 ** -22


def test_verify_rejects_damage():
    x = _sig()
    mix = x + _sig(seed=3)[::-1] * 0.3
    damaged = x * 0.0 + x * np.linspace(0, 1, x.shape[1])[None] ** 8  # huge harmonic loss
    v = verify.compare(x, damaged, mix, 44100, "bleed")
    assert not v["accept"]




def test_repeat_suppress_removes_bar_locked_blip_and_keeps_length():
    from liberator.repeat import repeat_suppress
    sr, bar = 44100, 2.0
    n = int(sr * 40)
    t = np.arange(n) / sr
    rng = np.random.default_rng(1)
    # "singing": a sustained tone whose pitch changes every bar (does not repeat)
    notes = 200 * 2 ** (rng.integers(0, 7, size=int(40 / bar) + 1) / 12)
    f = notes[(t // bar).astype(int)]
    voice = 0.2 * np.sin(2 * np.pi * np.cumsum(f) / sr)
    # repeating FX: a 60 ms 3 kHz chirp at the same bar position every bar
    blip = np.zeros(n)
    L = int(0.06 * sr)
    tb = np.arange(L) / sr
    for s in np.arange(0.3, 40, bar):
        i = int(s * sr)
        blip[i:i + L] += 0.15 * np.sin(2 * np.pi * (3000 + 8000 * tb) * tb) * np.hanning(L)
    clicks = np.zeros(n)
    clicks[::int(sr * bar / 4)] = 1.0  # beat in the "mix" so a bar period is detectable
    vocal = np.stack([voice + blip] * 2).astype(np.float32)
    mix = vocal + np.stack([np.convolve(clicks, np.hanning(200), "same")] * 2).astype(np.float32) * 0.5
    y, info = repeat_suppress(vocal, mix, sr, power=1.0, strength=1.5)
    assert info["applied"], info
    assert y.shape == vocal.shape
    def band_energy(x, lo, hi):
        S = np.abs(np.fft.rfft(x[0])) ** 2
        fr = np.fft.rfftfreq(x.shape[1], 1 / sr)
        return S[(fr >= lo) & (fr < hi)].sum()
    blip_drop = 10 * np.log10(band_energy(y, 2500, 12000) / band_energy(vocal, 2500, 12000))
    voice_drop = 10 * np.log10(band_energy(y, 150, 450) / band_energy(vocal, 150, 450))
    assert blip_drop < -3, blip_drop       # repeating FX clearly reduced
    assert voice_drop > -1.0, voice_drop   # sustained, changing notes preserved


def test_autotune_hits_the_note_and_leaves_the_rest_alone():
    from liberator import tune
    sr = 44100
    t = np.arange(sr * 4) / sr
    f = np.where(t < 2, 220 * 2 ** (0.4 / 12), 246.94 * 2 ** (-0.35 / 12))   # a and b, both well off pitch
    f = f * 2 ** (0.3 / 12 * np.sin(2 * np.pi * 5.5 * t))                     # vibrato
    v = sum(np.sin(2 * np.pi * np.cumsum(f) / sr * k) / k for k in range(1, 12)) * 0.1
    v[: sr // 4] = np.random.default_rng(0).standard_normal(sr // 4) * 0.02   # breath
    x = np.stack([v, v * 0.5]).astype(np.float32)
    an = tune.analyse(x, np.zeros_like(x), sr)

    def pitch(y):
        s = tune.analyse(y, np.zeros_like(y), sr).segments
        m = np.concatenate([q.midi for q in s])
        at = np.concatenate([q.marks for q in s]) / sr
        return m[(at > 0.6) & (at < 1.8)], m[(at > 2.4) & (at < 3.8)]

    hard, info = tune.apply(x, sr, an, 100, "a major")
    assert info["applied"] and hard.shape == x.shape
    a, b = pitch(hard)
    assert abs(np.median(a) - 57) < 0.05 and abs(np.median(b) - 59) < 0.05, (np.median(a), np.median(b))
    assert np.std(a) < 0.06, np.std(a)                                         # vibrato flattened
    soft, _ = tune.apply(x, sr, an, 50, "a major")
    a, b = pitch(soft)
    assert abs(np.mean(a) - 57) < 0.1 and abs(np.mean(b) - 59) < 0.1, (np.mean(a), np.mean(b))
    assert np.std(a) > 0.12, np.std(a)                                         # vibrato kept
    assert np.array_equal(hard[:, : sr // 8], x[:, : sr // 8])                 # breath untouched
    assert np.allclose(hard[1], hard[0] * 0.5, atol=1e-5)                      # stereo image held
    same, _ = tune.apply(x, sr, an, 0)
    assert np.array_equal(same, x)


def test_autotune_strength_line():
    from liberator import tune
    sr = 44100
    t = np.arange(sr * 6) / sr
    f = 220 * 2 ** (0.4 / 12) * 2 ** (0.2 / 12 * np.sin(2 * np.pi * 5.5 * t))   # one long note, 40 cents sharp
    v = sum(np.sin(2 * np.pi * np.cumsum(f) / sr * k) / k for k in range(1, 12)) * 0.1
    x = np.stack([v, v]).astype(np.float32)
    an = tune.analyse(x, np.zeros_like(x), sr)
    flat, _ = tune.apply(x, sr, an, 70, "a major")
    line, _ = tune.apply(x, sr, an, 0, "a major", [[0, 70], [6, 70]])
    assert np.array_equal(flat, line)                                           # a flat line is the plain dial
    y, info = tune.apply(x, sr, an, 0, "a major", [[0, 0], [2, 0], [2.05, 100], [4, 100], [4.05, 0], [6, 0]])
    assert info["curve"] and y.shape == x.shape
    assert np.array_equal(y[:, : int(1.95 * sr)], x[:, : int(1.95 * sr)])       # off: untouched
    assert np.array_equal(y[:, int(4.1 * sr):], x[:, int(4.1 * sr):])
    s = tune.analyse(y, np.zeros_like(y), sr).segments
    m, at = np.concatenate([q.midi for q in s]), np.concatenate([q.marks for q in s]) / sr
    mid = m[(at > 2.3) & (at < 3.7)]
    assert abs(np.median(mid) - 57) < 0.05 and np.std(mid) < 0.06, (np.median(mid), np.std(mid))
    rms = np.sqrt(np.convolve(y[0] ** 2, np.ones(882) / 882, "same"))[int(1.5 * sr): int(4.5 * sr)]
    assert rms.min() > 0.8 * np.median(rms), rms.min() / np.median(rms)         # no dropout where tuning starts and stops


def test_autotune_finds_key_and_song_tuning():
    from liberator import tune
    sr = 44100
    off = 0.3   # the whole song sits 30 cents sharp
    chords = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62), (57, 60, 64)]   # am f c g am
    t = np.arange(sr) / sr
    tone = lambda m, k: np.sin(2 * np.pi * 440 * 2 ** ((m + off - 69) / 12) * k * t) / k
    inst = np.concatenate([sum(tone(m, k) for m in c for k in (1, 2, 3)) for c in chords]) * 0.05
    voice = np.concatenate([sum(tone(m, k) for k in range(1, 9)) * np.hanning(sr) for m in (69, 72, 71, 67, 69)]) * 0.1
    an = tune.analyse(np.stack([voice] * 2), np.stack([inst] * 2), sr)
    assert abs(an.tuning - off) < 0.05, an.tuning
    assert an.key in ("a minor", "c major"), an.key   # relatives: same notes


def test_export_keeps_dots_in_song_names():
    with tempfile.TemporaryDirectory() as td:
        p = audio_io.save(Path(td) / "a feat. b - final", _sig(), 44100, "wav24")
        assert p.name == "a feat. b - final.wav"


def test_split_layers_add_up_and_say_when_there_is_nothing():
    from liberator import layers
    x, back = _sig(), _sig(seed=5)[::-1] * 0.4
    real = layers.run_model
    try:
        for kind, stem in (("lead", "vocals"), ("reverb", "noreverb")):
            layers.run_model = lambda a, sr, m, progress=None: {"stems": {"other": back, stem: x}, "seconds": 1}
            out, info = layers.split(x + back, 44100, kind)
            first, rest = (out[v] for v in layers.LAYERS[kind]["versions"])
            assert np.array_equal(first, x) and np.allclose(first + rest, x + back, atol=1e-6) and not info["note"]
            _, info = layers.split(x, 44100, kind)
            assert info["note"] == layers.LAYERS[kind]["missing"]
            layers.run_model = lambda a, sr, m, progress=None: {"stems": {stem: x * 0.05}, "seconds": 1}
            _, info = layers.split(x, 44100, kind)
            assert info["note"] == layers.LAYERS[kind]["no_first"]
    finally:
        layers.run_model = real
    dried = {"stages": [{"stage": "restore", "name": "dereverb", "accepted": True}]}
    assert layers.source_version("reverb", dried) == "purified_vocal"
    assert layers.source_version("lead", dried) == layers.source_version("reverb", {}) == "final_vocal"


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("PASS", k)
