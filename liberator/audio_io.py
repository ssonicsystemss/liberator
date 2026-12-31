"""Audio import/export. Keeps the source sample rate and length so stems stay sample-aligned in a DAW."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

NATIVE_EXT = {".wav", ".flac", ".aif", ".aiff", ".ogg"}
EXPORT_FORMATS = {
    "wav16": ("WAV", "PCM_16", ".wav"),
    "wav24": ("WAV", "PCM_24", ".wav"),
    "wav32f": ("WAV", "FLOAT", ".wav"),
    "flac24": ("FLAC", "PCM_24", ".flac"),
    "flac16": ("FLAC", "PCM_16", ".flac"),
}


def load(path: str | Path) -> tuple[np.ndarray, int]:
    """Return (audio[channels, samples] float32, sr). Mono is duplicated to stereo. Never modifies the source file."""
    path = Path(path)
    if path.suffix.lower() in NATIVE_EXT:
        try:
            data, sr = sf.read(str(path), dtype="float32", always_2d=True)
            return _to_stereo(data.T), sr
        except Exception:
            pass
    # Fallback through ffmpeg (MP3, M4A, odd WAV variants). Decode at native rate, float32.
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required to read this file type")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "decoded.wav"
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-c:a", "pcm_f32le", str(tmp)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"Could not decode audio: {r.stderr.strip()[:300]}")
        data, sr = sf.read(str(tmp), dtype="float32", always_2d=True)
    return _to_stereo(data.T), sr


def _to_stereo(x: np.ndarray) -> np.ndarray:
    if x.shape[0] == 1:
        return np.repeat(x, 2, axis=0)
    return x[:2]


def save(path: str | Path, audio: np.ndarray, sr: int, fmt: str = "wav24") -> Path:
    """Write audio[channels, samples]. Integer formats are clipped only if the signal exceeds full scale (reported by caller)."""
    container, subtype, ext = EXPORT_FORMATS[fmt]
    path = Path(f"{path}{ext}")  # not with_suffix: that cuts song names at their last dot ("a feat. b")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = audio.T.astype(np.float32)
    if subtype != "FLOAT":
        data = np.clip(data, -1.0, 1.0)
    sf.write(str(path), data, sr, format=container, subtype=subtype)
    return path


def match_length(x: np.ndarray, n: int) -> np.ndarray:
    """Pad/trim to exactly n samples (models sometimes return a few samples more or less)."""
    if x.shape[-1] == n:
        return x
    if x.shape[-1] > n:
        return x[..., :n]
    return np.pad(x, ((0, 0), (0, n - x.shape[-1])))
