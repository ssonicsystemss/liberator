"""Build the LIBERATOR benchmark clip set.

Set A (musdb):  30 s vocal-active excerpts from MUSDB18-HQ *test* songs (real mixes).
Set E (edm):    MUSDB test vocals over procedurally generated electronic instrumentals
                (hardstyle/rawstyle/frenchcore/trance/dnb), loud-mastered with clipping.
Each clip dir holds mixture.wav, vocals.wav (reference), accompaniment.wav (reference).
Selection is deterministic (sorted names, fixed seed) so runs are reproducible.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).parent))
import synth_edm  # noqa: E402

ROOT = Path(__file__).resolve().parent
MUSDB = ROOT / "data" / "musdb18hq" / "test"
OUT = ROOT / "data" / "clips"
SR = 44100
CLIP_S = 30


def vocal_active_window(voc: np.ndarray, sr: int, seconds: int) -> int:
    win = sr * seconds
    hop = sr
    e = np.convolve((voc.mean(0) ** 2)[::hop // 10], np.ones(seconds * 10), mode="valid")
    # prefer high but not maximal vocal energy (avoid only-chorus bias): pick 75th-percentile window
    idx = np.argsort(e)[int(len(e) * 0.75)]
    start = int(idx * (hop // 10))
    return int(min(start, voc.shape[1] - win))


def main(n_musdb: int = 14, n_edm_vocals: int = 2):
    OUT.mkdir(parents=True, exist_ok=True)
    songs = sorted(p for p in MUSDB.iterdir() if p.is_dir())
    rng = np.random.default_rng(7)
    picked = sorted(rng.choice(len(songs), size=min(n_musdb, len(songs)), replace=False))
    meta = []
    vocal_pool = []
    for k in picked:
        s = songs[k]
        mix, sr = sf.read(s / "mixture.wav", dtype="float32", always_2d=True)
        voc, _ = sf.read(s / "vocals.wav", dtype="float32", always_2d=True)
        mix, voc = mix.T, voc.T
        st = vocal_active_window(voc, sr, CLIP_S)
        sl = slice(st, st + sr * CLIP_S)
        m, v = mix[:, sl], voc[:, sl]
        cid = f"A{k:02d}"
        d = OUT / cid
        d.mkdir(exist_ok=True)
        sf.write(d / "mixture.wav", m.T, sr, subtype="FLOAT")
        sf.write(d / "vocals.wav", v.T, sr, subtype="FLOAT")
        sf.write(d / "accompaniment.wav", (m - v).T, sr, subtype="FLOAT")
        meta.append({"id": cid, "set": "musdb", "song": s.name, "start_s": round(st / sr, 2)})
        vocal_pool.append((s.name, v))
    # EDM set: two contrasting vocals (first two picks) x five styles
    styles = ["hardstyle", "rawstyle", "frenchcore", "trance", "dnb"]
    for vi, (song, v) in enumerate(vocal_pool[:n_edm_vocals]):
        for style in styles:
            inst = synth_edm.make(style, v.shape[1])
            m, vr, ir = synth_edm.mix(v, inst, vocal_rel_db=-3.0, master_clip=style != "trance")
            cid = f"E{vi}{style[:3]}"
            d = OUT / cid
            d.mkdir(exist_ok=True)
            sf.write(d / "mixture.wav", m.T, SR, subtype="FLOAT")
            sf.write(d / "vocals.wav", vr.T, SR, subtype="FLOAT")
            sf.write(d / "accompaniment.wav", ir.T, SR, subtype="FLOAT")
            meta.append({"id": cid, "set": "edm", "song": song, "style": style,
                         "note": "reference = pre-clip vocal; master is hard-clipped (except trance)"})
    (OUT / "clips.json").write_text(json.dumps(meta, indent=1))
    print(f"built {len(meta)} clips -> {OUT}")


def build_hard(n_vocals: int = 4):
    """Set E2 (added after Exp 1 showed Set E was easier than real mixes): vocal 9 dB under the
    instrumental, vocal-register formant lead, reverb, heavier saturation, hard-clipped master.
    Uses four MUSDB test vocals (male + female) from Set A."""
    meta = json.loads((OUT / "clips.json").read_text())
    meta = [m for m in meta if m["set"] != "edm_hard"]
    a_clips = [m for m in meta if m["set"] == "musdb"][:n_vocals]
    styles = ["hardstyle", "rawstyle", "frenchcore", "trance", "dnb"]
    for vi, c in enumerate(a_clips):
        v, sr = sf.read(OUT / c["id"] / "vocals.wav", dtype="float32", always_2d=True)
        v = v.T
        for si, style in enumerate(styles):
            if (vi + si) % 2:  # 4 vocals x 5 styles, take a balanced half -> 10 clips
                continue
            inst = synth_edm.make_hard(style, v.shape[1])
            m, vr, ir = synth_edm.mix(v, inst, vocal_rel_db=-9.0, master_clip=True)
            cid = f"H{vi}{style[:3]}"
            d = OUT / cid
            d.mkdir(exist_ok=True)
            sf.write(d / "mixture.wav", m.T, SR, subtype="FLOAT")
            sf.write(d / "vocals.wav", vr.T, SR, subtype="FLOAT")
            sf.write(d / "accompaniment.wav", ir.T, SR, subtype="FLOAT")
            meta.append({"id": cid, "set": "edm_hard", "song": c["song"], "style": style,
                         "note": "vocal -9 dB rel, formant lead in vocal register, reverb, saturated + clipped master"})
    (OUT / "clips.json").write_text(json.dumps(meta, indent=1))
    print(f"built {len(meta)} clips -> {OUT}")


if __name__ == "__main__":
    if sys.argv[1:] == ["hard"]:
        build_hard()
    else:
        main()
