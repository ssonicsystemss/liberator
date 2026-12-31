"""Download the model weights used by the LIBERATOR modes (from the audio-separator model registry)."""
from __future__ import annotations

from .pipeline import MODES
from .separate import MODEL_DIR


def required_models() -> list[str]:
    ms = []
    for cfg in MODES.values():
        ms += [c.split("@")[0] for c in cfg["core_models"]]
        ms += [s.split(":", 1)[1] for s in cfg.get("purify", []) + cfg.get("restore", []) if ":" in s]
    from .pipeline import CUSTOM_OPTIONS
    ms += [v.split(":", 1)[1] for v in CUSTOM_OPTIONS.values() if isinstance(v, str) and ":" in v]
    from . import layers
    ms += layers.models()
    return sorted(set(ms))


def main():
    from audio_separator.separator import Separator
    for m in required_models():
        print("model:", m)
        sep = Separator(log_level=30, model_file_dir=str(MODEL_DIR), info_only=False)
        sep.download_model_and_data(m)


if __name__ == "__main__":
    main()
