"""LIBERATOR+ LAYERS: take the finished vocal apart into two files that add up to it again, sample for sample.

lead:    the lead voice / everything sung behind it (harmonies, doubles, ad-libs)
reverb:  the dry voice / the room, reverb and echo around it

The model only ever estimates the first layer. The second is what is left (vocal - first), so nothing is lost and
nothing is made up: play both files together and you have the vocal you started from.
"""
from __future__ import annotations

import numpy as np

from .separate import MODEL_DIR, pick, run_model

LAYERS = {
    "lead": {
        "model": "bs_roformer_karaoke_frazer_becruily.ckpt",
        "stem": ("vocals",),
        "versions": ("lead_vocal", "backing_vocals"),
        "missing": "no backing vocals found. it sounds like one voice.",
        "no_first": "no clear lead found. this sounds like stacked voices, so nearly everything went to backing.",
    },
    "reverb": {
        "model": "dereverb_mel_band_roformer_less_aggressive_anvuew_sdr_18.8050.ckpt",
        "stem": ("noreverb", "no reverb", "no_reverb", "dry"),
        "versions": ("dry_vocal", "reverb_only"),
        "missing": "hardly any reverb found. this vocal is already dry.",
        "no_first": "this vocal is nearly all reverb, so there is little dry voice to keep.",
    },
}
EMPTY_DB = -30.0       # a second layer this far below the vocal has nothing useful in it
WEAK_FIRST_DB = -10.0  # a first layer this far below it means the model could not find a lead (or a dry voice)


def models() -> list[str]:
    return [v["model"] for v in LAYERS.values()]


def source_version(kind: str, report: dict) -> str:
    """Which version to take apart. The "dry vocal" option has already thrown away part of the reverb,
    so the reverb split goes back to the vocal from before that step."""
    dried = any(s.get("stage") == "restore" and s.get("name") == "dereverb" and s.get("accepted")
                for s in report.get("stages", []))
    return "purified_vocal" if kind == "reverb" and dried else "final_vocal"


def split(vocal: np.ndarray, sr: int, kind: str, progress=None) -> tuple[dict, dict]:
    """Returns ({version name: audio}, info). The two layers always sum to `vocal`."""
    cfg = LAYERS[kind]
    r = run_model(vocal, sr, cfg["model"], progress=progress)
    first = pick(r["stems"], *cfg["stem"])
    if first is None:
        raise RuntimeError(f"Model {cfg['model']} returned no {cfg['versions'][0]} (got {list(r['stems'])})")
    rest = (vocal - first).astype(np.float32)
    db = lambda x: float(10 * np.log10((np.sum(x**2) + 1e-12) / (np.sum(vocal**2) + 1e-12)))
    level, first_level = db(rest), db(first)
    note = cfg["missing"] if level < EMPTY_DB else cfg["no_first"] if first_level < WEAK_FIRST_DB else ""
    info = {"kind": kind, "model": cfg["model"], "versions": list(cfg["versions"]), "first_layer_db": round(first_level, 1),
            "second_layer_db": round(level, 1), "note": note, "seconds": r["seconds"]}
    return dict(zip(cfg["versions"], (first, rest))), info
