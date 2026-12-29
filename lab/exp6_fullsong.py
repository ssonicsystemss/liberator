"""Experiment 6b: repeat suppression damage on full-length songs (more bars -> fairer median)."""
import json, sys
from pathlib import Path
import numpy as np, soundfile as sf
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent)); sys.path.insert(0, str(ROOT))
from experiments import score
from liberator.separate import separate
from liberator.repeat import repeat_suppress
songs = json.loads((ROOT / "data/clips/clips.json").read_text())
names = [c["song"] for c in songs if c["set"] == "musdb"][:5]
out = ROOT / "results" / "exp6"; out.mkdir(parents=True, exist_ok=True)
for name in names:
    d = ROOT / "data/musdb18hq/test" / name
    mix, sr = sf.read(d / "mixture.wav", dtype="float32", always_2d=True); ref, _ = sf.read(d / "vocals.wav", dtype="float32", always_2d=True)
    mix, ref = mix.T, ref.T
    e = separate(mix, sr, "vocals_mel_band_roformer.ckpt", overlap=2)["vocals"]
    b = score(ref, e, sr)
    for tag, kw in {"gentle": dict(power=2.0), "medium": dict(power=1.0, strength=1.5)}.items():
        y, info = repeat_suppress(e, mix, sr, **kw)
        a = score(ref, y, sr)
        row = {"song": name, "len_s": round(mix.shape[1] / sr, 1), "setting": tag, "applied": info["applied"], "fold_z": info.get("fold_z"),
               "period": info.get("bar_period_s"), "d_usdr_gopt": round(a["usdr_gopt"] - b["usdr_gopt"], 3),
               "d_bleed": round(a["bleed_db"] - b["bleed_db"], 2), "d_missing": round(a["missing_db"] - b["missing_db"], 2)}
        with (out / "fullsong.jsonl").open("a") as f:
            f.write(json.dumps(row) + "\n")
        print(row, flush=True)
