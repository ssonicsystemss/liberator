"""Experiments 2-5. They operate on the stored Experiment 1 estimates (lab/results/exp1/<model>/<clip>.flac)
so the expensive separation runs once. Usage:
  python lab/experiments.py exp2 modelA modelB [modelC]
  python lab/experiments.py exp3 base_model [secondary_model]
  python lab/experiments.py exp4 base_model
  python lab/experiments.py exp5 base_model
Results: lab/results/<exp>/results.jsonl
Scale note: post-processing changes gain, so besides plain uSDR we report SI-SDR and the
"gain-optimal" uSDR (estimate scaled by the least-squares gain) — level-matched by construction.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from liberator import master, metrics, purify, restore, verify  # noqa: E402
from liberator.ensemble import ensemble  # noqa: E402

CLIPS = ROOT / "data" / "clips"
EXP1 = ROOT / "results" / "exp1"


def clips():
    return [c["id"] for c in json.loads((CLIPS / "clips.json").read_text())]


def load(cid):
    m, sr = sf.read(CLIPS / cid / "mixture.wav", dtype="float32", always_2d=True)
    v, _ = sf.read(CLIPS / cid / "vocals.wav", dtype="float32", always_2d=True)
    return m.T, v.T, sr


def est(model, cid):
    p = EXP1 / Path(model).stem / f"{cid}.flac"
    if not p.exists():
        p = p.with_suffix(".wav")
    x, _ = sf.read(p, dtype="float32", always_2d=True)
    return x.T


def gain_opt_usdr(ref, e):
    g = float(np.sum(ref * e) / (np.sum(e * e) + 1e-12))
    return metrics.usdr(ref, e * g)


def score(ref, e, sr, mix=None):
    r = metrics.evaluate(ref, e, sr)
    r["usdr_gopt"] = round(gain_opt_usdr(ref, e), 3)
    if mix is not None:
        r.update({f"p_{k}": v for k, v in verify.proxies(e, mix, sr).items()})
    return r


def write(exp, row):
    out = ROOT / "results" / exp
    out.mkdir(parents=True, exist_ok=True)
    with (out / "results.jsonl").open("a") as f:
        f.write(json.dumps(row) + "\n")
    print(exp, row)


def exp2(models):
    combos = [("avg_wave", None), ("max_spec", None), ("min_spec", None), ("band_split", None)]
    for cid in clips():
        mix, ref, sr = load(cid)
        es = [est(m, cid) for m in models]
        for i, m in enumerate(models):
            write("exp2", {"clip": cid, "method": f"single:{Path(m).stem}", **score(ref, es[i], sr)})
        for method, _ in combos:
            if method == "band_split" and len(es) != 2:
                continue
            e = ensemble(es, method, sr=sr)
            write("exp2", {"clip": cid, "method": f"{method}:{'+'.join(Path(m).stem for m in models)}", **score(ref, e, sr)})
            if method == "band_split":  # also the reverse assignment
                e = ensemble(es[::-1], method, sr=sr)
                write("exp2", {"clip": cid, "method": f"{method}:{'+'.join(Path(m).stem for m in models[::-1])}", **score(ref, e, sr)})


def exp3(base, secondary=None):
    for cid in clips():
        mix, ref, sr = load(cid)
        e = est(base, cid)
        write("exp3", {"clip": cid, "method": "baseline", **score(ref, e, sr, mix)})
        y, info = purify.gap_expander(e, sr)
        write("exp3", {"clip": cid, "method": "gap_expander", "applied": info["applied"], **score(ref, y, sr, mix)})
        for s in (0.5, 1.0, 2.0):
            y, info = purify.spectral_bleed_suppress(e, mix - e, sr, strength=s)
            write("exp3", {"clip": cid, "method": f"spectral_bleed_s{s}", "applied": info["applied"], **score(ref, y, sr, mix)})
        if secondary:
            y, info = purify.secondary_pass(e, sr, secondary)
            write("exp3", {"clip": cid, "method": f"secondary:{Path(secondary).stem}", **score(ref, y, sr, mix)})


def exp4(base, models):
    """Model-outer loop (one model load per model); each model runs once per clip, blends computed from it."""
    from liberator.separate import run_model
    from liberator.restore import _keep_stem
    cl = clips()
    for cid in cl:
        mix, ref, sr = load(cid)
        write("exp4", {"clip": cid, "method": "baseline", **score(ref, est(base, cid), sr, mix)})
    for m in models:
        for cid in cl:
            mix, ref, sr = load(cid)
            e = est(base, cid)
            r = run_model(e, sr, m)
            name, clean = _keep_stem(r["stems"])
            for amt in (1.0, 0.5):
                y = (amt * clean + (1 - amt) * e).astype(np.float32)
                rem = 10 * np.log10((np.sum((e - y) ** 2) + 1e-12) / (np.sum(e ** 2) + 1e-12))
                write("exp4", {"clip": cid, "method": f"{Path(m).stem}@{amt}", "kept_stem": name, "removed_db": round(float(rem), 2),
                               "harm_db": round(metrics.harmonic_retention(e, y, sr), 2), **score(ref, y, sr, mix)})


def exp5(base):
    for cid in clips():
        mix, ref, sr = load(cid)
        e = est(base, cid)
        write("exp5", {"clip": cid, "method": "baseline", **score(ref, e, sr)})
        chain = e
        for st in ["highpass", "resonance_eq", "deess", "compress"]:
            y, info = master.STAGES[st](e, sr)  # each stage alone vs baseline
            write("exp5", {"clip": cid, "method": f"only:{st}", "applied": info.get("applied"),
                           "harm_db": round(metrics.harmonic_retention(e, y, sr), 2), **score(ref, y, sr)})
            chain, _ = master.STAGES[st](chain, sr)
            write("exp5", {"clip": cid, "method": f"chain_to:{st}", **score(ref, chain, sr)})


if __name__ == "__main__":
    exp, *a = sys.argv[1:]
    if exp == "exp2":
        exp2(a)
    elif exp == "exp3":
        exp3(a[0], a[1] if len(a) > 1 else None)
    elif exp == "exp4":
        exp4(a[0], a[1:])
    elif exp == "exp5":
        exp5(a[0])
