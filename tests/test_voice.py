"""Voice shape and harmony tests (no GPU needed). Run: .venv\\Scripts\\python -m tests.test_voice"""
from __future__ import annotations

import numpy as np
from scipy.signal import lfilter

from liberator import tune, voice

SR = 44100
FORMANTS = (700, 1220, 2600)


def _sung(midi, seconds=1.5, seed=0):
    """A sung "ah" on each note: a buzz through three resonances, with a breath in front."""
    f = np.repeat(440 * 2 ** ((np.array(midi, float) - 69) / 12), int(seconds * SR))
    f = f * 2 ** (0.2 / 12 * np.sin(2 * np.pi * 5.5 * np.arange(len(f)) / SR))
    x = np.diff(np.floor(np.cumsum(f) / SR), prepend=0.0)
    x = lfilter([1], [1, -0.6], x)
    for c in FORMANTS:
        r = np.exp(-np.pi * 90 / SR)
        x = lfilter([1 - r], [1, -2 * r * np.cos(2 * np.pi * c / SR), r * r], x)
    breath = np.random.default_rng(seed).standard_normal(SR // 2) * 0.003
    x = np.concatenate([breath, x / np.abs(x).max() * 0.4])
    return np.stack([x, x * 0.5]).astype(np.float32)


def _silence(x):
    return np.zeros_like(x)


def _pitch(y, a, b):
    s = tune.analyse(y, _silence(y), SR).segments
    m, at = np.concatenate([q.midi for q in s]), np.concatenate([q.marks for q in s]) / SR
    return float(np.median(m[(at > a) & (at < b)]))


def _formant(x, near):
    """Centre of the resonance around `near` hz in the long-term spectrum."""
    p = np.abs(np.fft.rfft(x[0, SR:])) ** 2
    f = np.fft.rfftfreq(x.shape[1] - SR, 1 / SR)
    k = (f > near * 0.8) & (f < near * 1.25)
    return float((f[k] * p[k]).sum() / p[k].sum())


def test_shape_moves_the_vowel_not_the_note():
    x = _sung([45, 47, 48, 50])
    an = tune.analyse(x, _silence(x), SR)
    assert np.array_equal(voice.shape(x, SR, an, 0), x)
    for amount in (-60, 60):
        y = voice.shape(x, SR, an, amount)
        ratio = 2 ** (voice.SHAPE_RANGE * amount / 100 / 12)
        assert y.shape == x.shape and np.isfinite(y).all()
        assert abs(_pitch(y, 0.8, 1.8) - 45) < 0.1
        for c in (700, 2600):
            got = _formant(y, c * ratio) / _formant(x, c)
            assert abs(got / ratio - 1) < 0.07, (amount, c, got, ratio)
        assert np.allclose(y[1], y[0] * 0.5, atol=1e-4)                       # stereo image held


def test_harmony_follows_the_scale():
    x = _sung([57, 59, 60])                                                   # a b c, in a minor
    an = tune.analyse(x, _silence(x), SR)
    for steps, want in ((2, (60, 62, 64)), (-2, (53, 55, 57)), (4, (64, 65, 67)), (7, (69, 71, 72)), (-7, (45, 47, 48))):
        y = voice._harmony(x, SR, an, "a minor", steps)
        got = [_pitch(y, 0.9 + 1.5 * i, 1.7 + 1.5 * i) for i in range(3)]
        assert np.allclose(got, want, atol=0.15), (steps, got, want)
        assert y.shape == x.shape
        breath = slice(4000, 16000)
        assert np.allclose(y[:, breath], x[:, breath] * voice.CONSONANT, atol=1e-4)


def test_doubles_are_a_loose_copy():
    x = _sung([57, 57])
    d = voice._drift(x, SR, 1, 0.014)
    assert d.shape == x.shape
    assert abs(_pitch(d, 0.8, 3.2) - 57) < 0.1
    a, b = x[0, SR:SR * 3], d[0, SR:SR * 3]
    assert abs(np.corrcoef(a, b)[0, 1]) < 0.9                                 # not just the same signal again
    wide = voice.layers(x, SR, an=None, key="", doubles=True, voices=[], level=100)
    lead = np.sqrt(np.mean(x ** 2))
    assert 0.7 < np.sqrt(np.mean(wide ** 2)) / lead < 2
    quiet = voice.layers(x, SR, None, "", True, [], 25)
    assert np.allclose(quiet, wide / 8, atol=1e-5)


def _client():
    """The real server with one finished job, so no separation model is needed."""
    from fastapi.testclient import TestClient
    from liberator import app, pipeline
    x = _sung([57, 59, 60])
    res = object.__new__(pipeline.Result)
    res.versions = {"original": x, "final_vocal": x, "raw_vocal": x, "instrumental": _silence(x)}
    res.report, res.sr = {}, SR
    app.JOBS["t"] = {"id": "t", "name": "t", "status": "done", "label": "QUICK", "mode": "QUICK", "created": 0}
    app.RESULTS["t"] = res
    app.PITCH.pop("t", None)
    return TestClient(app.app), res


def test_server_makes_and_guards_the_versions():
    c, res = _client()
    x = res.versions["final_vocal"].copy()
    assert c.post("/api/jobs/t/harmonies", data={}).status_code == 400
    assert c.post("/api/jobs/t/harmonies", data={"voices": "alto"}).status_code == 400
    assert c.post("/api/jobs/t/shape", data={"amount": 500}).status_code == 400
    assert c.post("/api/jobs/t/shape", data={"amount": 20, "source": "tuned_vocal"}).status_code == 404
    assert c.post("/api/jobs/nope/shape", data={"amount": 20}).status_code == 404
    assert c.post("/api/jobs/t/tune", data={"strength": 100}).status_code == 200
    assert c.post("/api/jobs/t/shape", data={"amount": 40, "source": "tuned_vocal"}).status_code == 200
    assert c.post("/api/jobs/t/tune", data={"strength": 60}).status_code == 200   # the shaped one's source is now gone
    r = c.post("/api/jobs/t/harmonies", data={"doubles": "true", "voices": "third_up,octave_down", "level": 80,
                                              "key": "a minor", "source": "shaped_vocal"})
    assert r.status_code == 200, r.text
    info = r.json()
    v = res.versions
    g = 10 ** (info["stack_gain_db"] / 20)
    assert np.allclose(v["stacked_vocal"], (v["shaped_vocal"] + v["layers"]) * g, atol=0.01)
    assert np.abs(v["stacked_vocal"]).max() <= 0.981
    assert np.array_equal(v["final_vocal"], x)                                # the plain vocal is never changed
    job = c.get("/api/jobs/t").json()
    assert {"shaped_vocal", "layers", "stacked_vocal"} <= set(job["versions"])
    assert job["shape"]["amount"] == 40 and job["harmonies"]["voices"] == ["third_up", "octave_down"]


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("PASS", k)
