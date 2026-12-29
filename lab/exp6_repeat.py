"""Experiment 6: repeating-sound suppression (REPET-style) on separated vocals.

Part 1 (target): owner's song excerpt; chirp band at the bar-locked moments and sung-note energy, before/after.
Part 2 (damage): all 34 benchmark clips, STUDIO core estimates. References contain no repeating vocal FX,
so anything removed is damage: report uSDR change, bleed/missing change, removed energy.
Usage: python lab/exp6_repeat.py <variant-name> <neighbours> <power> <max_atten_db> [owner_excerpt_dir]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))
from experiments import clips, est, load, score, write  # noqa: E402
from liberator.repeat import repeat_suppress  # noqa: E402


def main(name, neighbours, power, atten, strength="1.0"):
    kw = dict(neighbours=int(neighbours), power=float(power), max_atten_db=float(atten), strength=float(strength))
    rows = []
    for cid in clips():
        mix, ref, sr = load(cid)
        e = est("avg_viperx_kim", cid)
        y, info = repeat_suppress(e, mix, sr, **kw)
        b, a = score(ref, e, sr), score(ref, y, sr)
        row = {"clip": cid, "method": f"repeat:{name}", "applied": info["applied"],
               "period": info.get("bar_period_s"), "conf": info.get("bar_confidence"), "fold_z": info.get("fold_z"),
               "removed_db": info.get("removed_energy_db"),
               "d_usdr_gopt": round(a["usdr_gopt"] - b["usdr_gopt"], 3), "d_bleed": round(a["bleed_db"] - b["bleed_db"], 2),
               "d_missing": round(a["missing_db"] - b["missing_db"], 2)}
        write("exp6", row)
        rows.append(row)
    for S in "AEH":
        r = [x for x in rows if x["clip"][0] == S]
        print(f"SUMMARY {name} set {S}: dSDR mean {np.mean([x['d_usdr_gopt'] for x in r]):+.3f}, worst {min(x['d_usdr_gopt'] for x in r):+.3f}; "
              f"dBleed {np.mean([x['d_bleed'] for x in r]):+.2f}; dMissing {np.mean([x['d_missing'] for x in r]):+.2f}; "
              f"applied {sum(x['applied'] for x in r)}/{len(r)}")


if __name__ == "__main__":
    main(*sys.argv[1:6])
