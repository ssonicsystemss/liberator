"""End-to-end validation on full songs (T12). Usage: python -m tests.e2e_full_song
Checks: every mode completes, exports exist, exact length, vocal+instrumental == mix, SDR vs reference, timing."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from liberator import audio_io, metrics, pipeline

ROOT = Path(__file__).resolve().parents[1]
SONG = ROOT / "lab/data/musdb18hq/test/Side Effects Project - Sing With Me"
OUT = ROOT / "outputs/e2e"


def check(name, path, mode, custom=None, ref_path=None):
    t = time.time()
    res = pipeline.run(path, mode, custom)
    el = time.time() - t
    files = pipeline.export(res, OUT / name, name, fmt="wav24")
    mix = res.versions["original"]
    v, inst = res.versions["final_vocal"], res.versions["instrumental"]
    raw = res.versions["raw_vocal"]
    row = {"case": name, "mode": mode, "options": (custom or {}).get("options"), "sr": res.sr,
           "seconds_audio": round(mix.shape[1] / res.sr, 1), "seconds_processing": round(el, 1),
           "rtf": round(el / (mix.shape[1] / res.sr), 2),
           "length_exact": all(a.shape == mix.shape for a in res.versions.values()),
           "raw_plus_inst_err_db": round(20 * np.log10(np.max(np.abs(raw + inst - mix)) + 1e-12), 1),
           "exports": [p.name for p in files],
           "stages": [(s["stage"], s.get("name") or s.get("model"), s.get("accepted", s.get("applied"))) for s in res.report["stages"]]}
    for p in files:
        if p.suffix == ".wav":
            info = sf.info(str(p))
            row.setdefault("export_check", []).append((p.name.split("LIBERATOR+ ")[-1], info.samplerate, info.frames == mix.shape[1], info.subtype))
    if ref_path:
        ref, _ = sf.read(ref_path, dtype="float32", always_2d=True)
        row["usdr_raw_vs_ref"] = round(metrics.usdr(ref.T, raw), 2)
        row["usdr_final_vs_ref"] = round(metrics.usdr(ref.T, v), 2)
    print(json.dumps(row, default=pipeline._json_default), flush=True)
    return row


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    mp3 = OUT / "sing_with_me_48k.mp3"
    if not mp3.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(SONG / "mixture.wav"), "-ar", "48000", "-b:a", "256k", str(mp3)], check=True)
    rows = [
        check("studio_wav", SONG / "mixture.wav", "STUDIO", ref_path=SONG / "vocals.wav"),
        check("quick_mp3_48k", mp3, "QUICK"),
        check("raw_wav", SONG / "mixture.wav", "RAW", ref_path=SONG / "vocals.wav"),
        check("custom_wav", SONG / "mixture.wav", "CUSTOM", {"base": "QUICK", "options": ["dry", "low_cut", "deess", "normalize", "extra_clean"]}),
    ]
    (OUT / "e2e_results.json").write_text(json.dumps(rows, indent=1, default=pipeline._json_default))
    print("E2E DONE")
