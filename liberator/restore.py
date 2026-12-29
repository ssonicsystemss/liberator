"""LIBERATOR RESTORE — selective model-based restoration of the separated vocal.

Only operations that keep the original performance are allowed: subtractive models (they remove
reverb/noise), never generative resynthesis (would substitute synthesized vocal content).
Every result goes through VERIFY before it is accepted.
"""
from __future__ import annotations

import numpy as np

from .separate import run_model

KEEP_KEYS = ["noreverb", "no reverb", "no_reverb", "dry", "no echo", "noecho", "no_noise", "no noise", "vocals"]
DISCARD_HINTS = ["reverb", "echo", "noise", "other", "instrumental"]


def _keep_stem(stems: dict) -> tuple[str, np.ndarray]:
    for k in KEEP_KEYS:
        for name, v in stems.items():
            if name == k:
                return name, v
    for name, v in stems.items():
        if not any(h in name for h in DISCARD_HINTS):
            return name, v
    raise RuntimeError(f"cannot tell which stem is the clean vocal: {list(stems)}")


def model_restore(vocal: np.ndarray, sr: int, model: str, mix_amount: float = 1.0) -> tuple[np.ndarray, dict]:
    """Run a subtractive restoration model. mix_amount<1 blends back some of the original
    (parallel processing) to limit aggressiveness."""
    r = run_model(vocal, sr, model)
    name, clean = _keep_stem(r["stems"])
    y = (mix_amount * clean + (1 - mix_amount) * vocal).astype(np.float32)
    removed = vocal - clean
    rem_db = 10 * np.log10((np.sum(removed**2) + 1e-12) / (np.sum(vocal**2) + 1e-12))
    return y, {"applied": True, "model": model, "kept_stem": name, "removed_energy_db": round(float(rem_db), 2),
               "mix_amount": mix_amount, "seconds": r["seconds"]}
