"""LIBERATOR pipeline controller: ANALYZE -> CORE -> PURIFY -> RESTORE -> MASTER -> VERIFY.

Modes are configurations whose contents are set by benchmark evidence (see BENCHMARKS.md and
DECISIONS.md). Every optional stage is checked by VERIFY and rolled back if it does not help.
Every intermediate is kept so the user can export any version.
"""
from __future__ import annotations

import copy
import json
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from . import analyze, audio_io, master, purify, restore, verify
from .ensemble import ensemble
from .separate import separate

# ---- Mode definitions (evidence-backed; see DECISIONS.md D-006/D-008 and EXPERIMENTS.md) ----
# core_models entries are "model_file" or "model_file@overlap".
KIM = "vocals_mel_band_roformer.ckpt@2"            # Exp 1/1b: 12.3 dB A, 0.35x real-time, overlap 2 removes chunk seams
VIPERX = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"  # Exp 1: most accurate single model (default overlap 4)
EXPECTED_RTF = {KIM: 0.35, VIPERX: 1.37}  # seconds of processing per second of audio, GTX 1660 SUPER (Exp 1/1b)
MODES: dict[str, dict] = {
    "QUICK": {
        "description": "One fast model. About half the song's length to process. Good for drafts.",
        "core_models": [KIM],
        "purify": [], "restore": [], "master": [], "loudness_lufs": None,
    },
    "STUDIO": {
        "description": "Two complementary models blended, quieter gaps between phrases. Best measured quality.",
        "core_models": [VIPERX, KIM], "ensemble": "avg_wave",   # Exp 2: +0.29 dB over best single, 28/34 clips
        "purify": ["gap_expander"],                             # Exp 3: gaps -5..-8 dB, SDR cost < 0.05 dB
        "restore": [], "master": [], "loudness_lufs": None,     # Exp 5: no mastering stage improved the vocal
    },
    "RAW": {
        "description": "The Studio blend with nothing else applied. For doing all the processing yourself.",
        "core_models": [VIPERX, KIM], "ensemble": "avg_wave",
        "purify": [], "restore": [], "master": [], "loudness_lufs": None,
    },
}
# Optional tools (each benchmarked; none improves reference SDR; each is a stated trade-off the user chooses).
# Selecting any of them runs mode "CUSTOM" = chosen base mode + these options.
CUSTOM_OPTIONS = {
    "extra_clean": "secondary:mel_band_roformer_vocals_fv4_gabox.ckpt",          # Exp 3: bleed -1.3 dB, fullness -1.0 dB
    "dry": "dereverb:dereverb_mel_band_roformer_less_aggressive_anvuew_sdr_18.8050.ckpt",  # Exp 4: removes produced reverb
    "low_cut": "highpass",                                                         # Exp 5: removes sub-bass voice + bleed
    "deess": "deess",                                                              # Exp 5: softer S sounds, tonal
    "normalize": -18.0,                                                            # pure gain to -18 LUFS, -1 dBTP ceiling
    "repeat": "repeat_suppress",   # Exp 6: repeating vocal FX -6.5 dB (owner song); normal songs -0.29 dB SDR, voice -1.5..-3.3 dB
}
REPEAT_SETTINGS = {"power": 1.0, "strength": 1.5, "max_atten_db": 18.0, "neighbours": 4}  # "medium", Exp 6
OPTION_TEXT = {
    "extra_clean": "Extra clean: a second model pass removes more bleed, but the voice can sound a little thinner.",
    "dry": "Dry vocal: removes the song's reverb so you can add your own. Echo or delay may only get quieter. Changes the sound noticeably.",
    "low_cut": "Low cut: removes rumble and kick bleed below the singer's lowest note.",
    "deess": "Soften S sounds: tames harsh sibilance.",
    "normalize": "Normalise level: raise the vocal to -18 LUFS. Off keeps the original level, which lines up with the instrumental.",
    "repeat": "Remove repeating sounds: for a chop, breath or FX that repeats every bar on the vocal. Roughly halves it; on songs without one, the voice gets a little thinner.",
}


def apply_options(base_mode: str, options: list[str]) -> dict:
    cfg = copy.deepcopy(MODES[base_mode])
    for o in options:
        if o == "extra_clean":
            cfg["purify"] = cfg.get("purify", []) + [CUSTOM_OPTIONS["extra_clean"]]
        elif o == "dry":
            cfg["restore"] = cfg.get("restore", []) + [CUSTOM_OPTIONS["dry"]]
            cfg["restore_mix"] = 0.5   # Exp 4: half blend is far less destructive (-2.5 vs -6.3 dB SDR)
            cfg["restore_force"] = True  # user's explicit stylistic choice; VERIFY reports but does not veto
        elif o in ("low_cut", "deess"):
            cfg["master"] = cfg.get("master", []) + [CUSTOM_OPTIONS[o]]
        elif o == "normalize":
            cfg["loudness_lufs"] = CUSTOM_OPTIONS["normalize"]
        elif o == "repeat":
            cfg["purify"] = [CUSTOM_OPTIONS["repeat"]] + cfg.get("purify", [])  # before the gap expander
    cfg["description"] = f"{base_mode.title()} with: {', '.join(options)}"
    return cfg

STAGE_GOALS = {"gap_expander": "bleed", "spectral_bleed": "bleed", "secondary": "bleed", "repeat_suppress": "tone",
               "dereverb": "reverb", "denoise": "artifacts"}


@dataclass
class Result:
    sr: int
    versions: dict = field(default_factory=dict)   # name -> audio [2, n]
    report: dict = field(default_factory=dict)


def resolve_mode(mode: str, custom: dict | None = None) -> dict:
    if mode == "CUSTOM":
        custom = custom or {}
        return apply_options(custom.get("base", "STUDIO"), custom.get("options", []))
    return copy.deepcopy(MODES[mode])


def run(path: str | Path, mode: str = "STUDIO", custom: dict | None = None,
        progress: Callable[[float, str], None] | None = None) -> Result:
    cfg = resolve_mode(mode, custom)
    prog = progress or (lambda p, m: None)
    t0 = time.time()
    rep: dict = {"liberator_version": __import__("liberator").__version__, "mode": mode, "config": cfg,
                 "source": str(path), "stages": [], "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    prog(0.02, "Reading audio")
    mix, sr = audio_io.load(path)
    res = Result(sr=sr)
    res.versions["original"] = mix

    prog(0.05, "ANALYZE: measuring source")
    rep["source_analysis"] = analyze.analyze(mix, sr)

    # ---- CORE ----
    estimates = []
    nm = len(cfg["core_models"])
    # Share the 0.08-0.85 progress span by each model's measured speed (Exp 1/1b RTF), so the bar moves evenly.
    cost = [EXPECTED_RTF.get(s, 0.5) for s in cfg["core_models"]]
    start = 0.08
    for i, spec in enumerate(cfg["core_models"]):
        m, _, ov = spec.partition("@")
        span = 0.77 * cost[i] / sum(cost)
        msg = f"CORE: separating with model {i + 1} of {nm}"
        prog(start, msg)
        r = separate(mix, sr, m, overlap=int(ov) if ov else None,
                     progress=lambda f, s=start, w=span, msg=msg: prog(s + w * f, msg))
        start += span
        estimates.append(r["vocals"])
        rep["stages"].append({"stage": "core", "model": m, "seconds": r["seconds"], "peak_vram_mb": r["peak_vram_mb"]})
    if nm > 1:
        vocal = ensemble(estimates, cfg.get("ensemble", "avg_wave"), weights=cfg.get("ensemble_weights"))
        rep["stages"].append({"stage": "ensemble", "method": cfg.get("ensemble", "avg_wave")})
    else:
        vocal = estimates[0]
    res.versions["raw_vocal"] = vocal
    res.versions["instrumental"] = (mix - vocal).astype(np.float32)
    current = vocal

    # ---- PURIFY ----
    for st in cfg.get("purify", []):
        prog(0.86, f"PURIFY: {st}")
        if st == "gap_expander":
            cand, info = purify.gap_expander(current, sr)
        elif st == "spectral_bleed":
            cand, info = purify.spectral_bleed_suppress(current, mix - current, sr)
        elif st.startswith("secondary:"):
            cand, info = purify.secondary_pass(current, sr, st.split(":", 1)[1])
        elif st == "repeat_suppress":
            from .repeat import repeat_suppress
            cand, info = repeat_suppress(current, mix, sr, **REPEAT_SETTINGS)
        else:
            continue
        current = _verified(rep, "purify", st, current, cand, info, mix, sr, STAGE_GOALS.get(st.split(":")[0], "bleed"))
    res.versions["purified_vocal"] = current

    # ---- RESTORE ----
    for st in cfg.get("restore", []):
        prog(0.89, f"RESTORE: {st}")
        kind, model = st.split(":", 1)
        cand, info = restore.model_restore(current, sr, model, mix_amount=cfg.get("restore_mix", 1.0))
        if cfg.get("restore_force"):
            v = verify.compare(current, cand, mix, sr, "tone")
            rep["stages"].append({"stage": "restore", "name": kind, "accepted": True, "user_choice": True, **info, "verify": v})
            current = cand
        else:
            current = _verified(rep, "restore", kind, current, cand, info, mix, sr, STAGE_GOALS.get(kind, "artifacts"))
    res.versions["restored_vocal"] = current

    # ---- MASTER ----
    for st in cfg.get("master", []):
        prog(0.93, f"MASTER: {st}")
        try:
            current, info = master.STAGES[st](current, sr)
        except Exception as e:  # a mastering stage must never kill the job
            info = {"applied": False, "error": str(e)}
        rep["stages"].append({"stage": "master", "name": st, **info})
    if cfg.get("loudness_lufs") is not None:
        current, info = master.loudness_gain(current, sr, cfg.get("loudness_lufs"))
        rep["stages"].append({"stage": "master", "name": "loudness", **info})
    res.versions["final_vocal"] = current

    prog(0.97, "VERIFY: final checks")
    rep["final_analysis"] = analyze.analyze(current, sr)
    rep["final_proxies"] = verify.proxies(current * _gain_back(current, vocal), mix, sr)
    rep["raw_proxies"] = verify.proxies(vocal, mix, sr)
    rep["seconds_total"] = round(time.time() - t0, 1)
    res.report = rep
    prog(1.0, "Done")
    return res


def _gain_back(a: np.ndarray, ref: np.ndarray) -> float:
    """Scalar that removes mastering gain, so proxies relative to the mix stay meaningful."""
    return float(np.sqrt((np.sum(ref**2) + 1e-12) / (np.sum(a**2) + 1e-12)))


def _verified(rep, stage, name, before, cand, info, mix, sr, goal):
    if not info.get("applied", False):
        rep["stages"].append({"stage": stage, "name": name, "accepted": False, **info})
        return before
    try:
        v = verify.compare(before, cand, mix, sr, goal)
    except Exception:
        v = {"accept": False, "reasons": ["verification failed: " + traceback.format_exc(limit=1)]}
    rep["stages"].append({"stage": stage, "name": name, "accepted": v["accept"], **info, "verify": v})
    return cand if v["accept"] else before


def export(res: Result, out_dir: str | Path, base: str, fmt: str = "wav24",
           which: tuple[str, ...] = ("final_vocal", "raw_vocal", "instrumental")) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for w in which:
        a = res.versions.get(w)
        if a is None:
            continue
        peak = float(np.max(np.abs(a)))
        if peak > 1.0 and not fmt.endswith("f"):
            res.report.setdefault("export_warnings", []).append(f"{w}: peak {peak:.3f} > 0 dBFS clipped in integer format; use wav32f")
        paths.append(audio_io.save(out / f"{base} - LIBERATOR+ {w}", a, res.sr, fmt))
    rp = out / f"{base} - LIBERATOR+ report.json"
    rp.write_text(json.dumps(res.report, indent=1, default=_json_default))
    paths.append(rp)
    return paths


def _json_default(o):
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)
