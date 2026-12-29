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


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("PASS", k)
