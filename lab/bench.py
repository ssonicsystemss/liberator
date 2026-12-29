"""Experiment runner. Usage:
  python lab/bench.py exp1 model1.ckpt model2.onnx ...      # baseline separation
Results append to lab/results/<exp>/results.jsonl; estimates kept as FLAC (24-bit) for listening tests.
Resumable: (model, clip) pairs already in results.jsonl are skipped.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from liberator import metrics  # noqa: E402
from liberator.separate import separate  # noqa: E402

CLIPS = ROOT / "data" / "clips"


def load_clip(cid):
    d = CLIPS / cid
    m, sr = sf.read(d / "mixture.wav", dtype="float32", always_2d=True)
    v, _ = sf.read(d / "vocals.wav", dtype="float32", always_2d=True)
    return m.T, v.T, sr


def done_set(path):
    s = set()
    if path.exists():
        for line in path.read_text().splitlines():
            r = json.loads(line)
            s.add((r["model"], r["clip"]))
    return s


def run_exp1(models):
    out = ROOT / "results" / "exp1"
    out.mkdir(parents=True, exist_ok=True)
    res = out / "results.jsonl"
    done = done_set(res)
    clips = [c["id"] for c in json.loads((CLIPS / "clips.json").read_text())]
    for model in models:
        mdir = out / Path(model).stem
        mdir.mkdir(exist_ok=True)
        for cid in clips:
            if (model, cid) in done:
                continue
            mix, ref, sr = load_clip(cid)
            try:
                r = separate(mix, sr, model)
            except Exception as e:  # record failures, keep going
                with res.open("a") as f:
                    f.write(json.dumps({"model": model, "clip": cid, "error": str(e)[:300]}) + "\n")
                print("FAIL", model, cid, e)
                continue
            est = r["vocals"]
            sf.write(mdir / f"{cid}.flac", est.T, sr, subtype="PCM_24")
            m = metrics.evaluate(ref, est, sr)
            row = {"model": model, "clip": cid, **m, "seconds": r["seconds"], "rtf": round(r["seconds"] / (mix.shape[1] / sr), 3),
                   "peak_vram_mb": r["peak_vram_mb"], "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
            with res.open("a") as f:
                f.write(json.dumps(row) + "\n")
            print(model, cid, m, r["seconds"], "s")


def run_exp1b(args):
    """Overlap sweep: args = model overlap1 overlap2 ... Writes to results/exp1b."""
    model, *ovs = args
    out = ROOT / "results" / "exp1b"
    out.mkdir(parents=True, exist_ok=True)
    res = out / "results.jsonl"
    clips = [c["id"] for c in json.loads((CLIPS / "clips.json").read_text())]
    for ov in map(int, ovs):
        mdir = out / f"{Path(model).stem}@{ov}"
        mdir.mkdir(exist_ok=True)
        for cid in clips:
            mix, ref, sr = load_clip(cid)
            r = separate(mix, sr, model, overlap=ov)
            sf.write(mdir / f"{cid}.wav", r["vocals"].T, sr, subtype="FLOAT")
            row = {"model": f"{Path(model).stem}@{ov}", "clip": cid, **metrics.evaluate(ref, r["vocals"], sr),
                   "rtf": round(r["seconds"] / (mix.shape[1] / sr), 3)}
            with res.open("a") as f:
                f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    exp, *args = sys.argv[1:]
    {"exp1": run_exp1, "exp1b": run_exp1b}[exp](args)
