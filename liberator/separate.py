"""LIBERATOR CORE — neural vocal separation via python-audio-separator (UVR model zoo).

Design choices (see DECISIONS.md D-003):
- Gain-exact: audio-separator's peak normalisation is disabled in-process, so stems keep source level.
- Sample-aligned: input is resampled to the model rate only if needed; outputs are resampled back and
  trimmed/padded to the exact source length.
- Lossless intermediates: float32 WAV in and out.
"""
from __future__ import annotations

import os
import re
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import librosa

from .audio_io import match_length

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "models"
MODEL_SR = 44100

_separators: dict[str, object] = {}


_progress_cb = None  # set by run_model while a model is working; receives 0..1


def _tracking_tqdm(iterable=None, *args, **kwargs):
    """Stand-in for tqdm inside audio-separator: reports chunk progress to the app instead of the console."""
    items = iterable if hasattr(iterable, "__len__") else list(iterable or [])
    n = max(len(items), 1)
    for i, x in enumerate(items):
        if _progress_cb:
            _progress_cb(i / n)
        yield x
    if _progress_cb:
        _progress_cb(1.0)


def _install_hooks():
    from audio_separator.separator.architectures import mdx_separator, mdxc_separator
    from audio_separator.separator.uvr_lib_v5 import spec_utils

    # Gain-exactness: audio-separator peak-normalises input and outputs (threshold must be <= 1).
    spec_utils.normalize = lambda wave, max_peak=1.0, min_peak=None: np.asarray(wave)
    # Progress: chunk loops in the MDX/MDXC (RoFormer) architectures iterate through tqdm.
    mdxc_separator.tqdm = _tracking_tqdm
    mdx_separator.tqdm = _tracking_tqdm


def _get_separator(model: str, out_dir: str, overlap: int | None = None):
    from audio_separator.separator import Separator  # heavy import, deferred

    _install_hooks()

    key = f"{model}|{overlap}"
    sep = _separators.get(key)
    if sep is None:
        _separators.clear()  # keep one model resident: 6 GB VRAM
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:
            pass
        mdxc = {"segment_size": 256, "override_model_segment_size": False, "batch_size": 1, "overlap": overlap, "pitch_shift": 0}
        sep = Separator(log_level=30, model_file_dir=str(MODEL_DIR), output_dir=out_dir, output_format="WAV",
                        normalization_threshold=1.0, amplification_threshold=0.0, use_soundfile=True,
                        sample_rate=MODEL_SR, mdxc_params=mdxc,
                        demucs_params={"segment_size": "Default", "shifts": 1, "overlap": 0.25, "segments_enabled": True})
        sep.load_model(model_filename=model)
        _separators[key] = sep
    sep.output_dir = out_dir
    if getattr(sep, "model_instance", None) is not None:
        sep.model_instance.output_dir = out_dir
    return sep


def run_model(audio: np.ndarray, sr: int, model: str, overlap: int | None = None, progress=None) -> dict:
    """Run any zoo model. Returns {'stems': {stem_name: [2,n] array at sr}, 'seconds', 'peak_vram_mb', 'model'}.
    progress: optional callable receiving the fraction of chunks processed (0..1)."""
    import torch

    global _progress_cb
    _progress_cb = progress
    try:
        return _run_model(audio, sr, model, overlap, torch)
    finally:
        _progress_cb = None


def _run_model(audio, sr, model, overlap, torch) -> dict:
    n = audio.shape[-1]
    x = audio if sr == MODEL_SR else librosa.resample(audio, orig_sr=sr, target_sr=MODEL_SR, res_type="soxr_vhq")
    with tempfile.TemporaryDirectory(prefix="lib_sep_") as td:
        inp = Path(td) / "input.wav"
        sf.write(str(inp), x.T, MODEL_SR, subtype="FLOAT")
        out_dir = str(Path(td) / "out")
        os.makedirs(out_dir)
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
        sep = _get_separator(model, out_dir, overlap)
        t0 = time.perf_counter()
        files = sep.separate(str(inp))
        if torch.cuda.is_available():
            torch.cuda.synchronize()
        secs = time.perf_counter() - t0
        vram = torch.cuda.max_memory_allocated() / 2**20 if torch.cuda.is_available() else 0.0
        stems = {}
        for f in files:
            p = Path(f)
            if not p.is_absolute():
                p = Path(out_dir) / p
            m = re.search(r"\(([^)]+)\)[^()]*$", p.stem)
            name = (m.group(1) if m else p.stem).lower()
            y, _ = sf.read(str(p), dtype="float32", always_2d=True)
            y = y.T
            if y.shape[0] == 1:
                y = np.repeat(y, 2, axis=0)
            if sr != MODEL_SR:
                y = librosa.resample(y, orig_sr=MODEL_SR, target_sr=sr, res_type="soxr_vhq")
            stems[name] = match_length(y.astype(np.float32), n)
    return {"stems": stems, "seconds": round(secs, 2), "peak_vram_mb": round(vram, 1), "model": model}


def pick(stems: dict, *keys: str) -> np.ndarray | None:
    for k in keys:
        for name, v in stems.items():
            if name == k:
                return v
    for k in keys:
        for name, v in stems.items():
            if k in name:
                return v
    return None


def separate(audio: np.ndarray, sr: int, model: str, overlap: int | None = None, progress=None) -> dict:
    """Vocal separation. Returns {'vocals', 'instrumental', 'seconds', 'peak_vram_mb', 'model'}.
    The instrumental is the exact residual (mix - vocals), so vocals + instrumental == mix."""
    r = run_model(audio, sr, model, overlap, progress)
    voc = pick(r["stems"], "vocals", "vocal")
    if voc is None:
        inst = pick(r["stems"], "instrumental", "no_vocals", "other")
        if inst is None:
            raise RuntimeError(f"Model {model} returned no vocal stem (got {list(r['stems'])})")
        voc = (audio - inst).astype(np.float32)
    return {"vocals": voc, "instrumental": (audio - voc).astype(np.float32), "seconds": r["seconds"],
            "peak_vram_mb": r["peak_vram_mb"], "model": model, "stems": list(r["stems"])}
