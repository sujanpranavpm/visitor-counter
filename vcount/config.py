"""config.json loading and validation.

A bad configuration is reported once, with the key and the reason, before any model or video is
opened -- instead of failing halfway through a run with a KeyError or a silently wrong pipeline.
"""
import json
from pathlib import Path

# key -> (type, minimum, maximum, description). Bounds are inclusive; None means unbounded.
SCHEMA = {
    "num_threads": (int, 0, 256),
    "detection_threads": (int, 0, 256),
    "recognition_threads": (int, 0, 256),
    "detection_frame_skip": (int, 1, 1000),
    "det_input_size": (int, 64, 2048),
    "det_conf": (float, 0.0, 1.0),
    "min_face_px": (int, 0, 4096),
    "track_max_age_s": (float, 0.0, 600.0),
    "exit_grace_s": (float, 0.0, 600.0),
    "registration_min_quality": (float, 0.0, 1.0),
    "match_threshold": (float, -1.0, 1.0),
    "mirror_every": (int, 1, 100),
    "prefetch_frames": (int, 1, 512),
    "save_frames": (bool, None, None),
}

DEFAULTS = {
    "num_threads": 0,
    "detection_threads": 0,
    "recognition_threads": 0,
    "detection_frame_skip": 2,
    "det_input_size": 640,
    "det_conf": 0.5,
    "min_face_px": 32,
    "track_max_age_s": 1.0,
    "exit_grace_s": 2.0,
    "registration_min_quality": 0.5,
    "match_threshold": 0.4,
    "mirror_every": 1,
    "prefetch_frames": 8,
    "save_frames": False,
}


class ConfigError(ValueError):
    """config.json is unusable; the message names the key and what is wrong with it."""


def load_config(path):
    """Read config.json, check every key and resolve the model paths next to it."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"config not found: {path}")
    except json.JSONDecodeError as err:
        raise ConfigError(f"config is not valid JSON ({path}): {err}")
    if not isinstance(raw, dict):
        raise ConfigError(f"config must be a JSON object: {path}")

    cfg = dict(DEFAULTS)
    for key, value in raw.items():
        if key != "models" and key not in SCHEMA:
            continue  # unknown keys are ignored, so a newer config still runs on older code
        cfg[key] = value
    _check_values(cfg)

    models = raw.get("models")
    if not isinstance(models, dict) or not {"detector", "recognizer"} <= set(models):
        raise ConfigError("config.models must be an object with 'detector' and 'recognizer' paths")
    base = path.resolve().parent
    cfg["models"] = {k: str(base / v) for k, v in models.items()}
    for name, model_path in cfg["models"].items():
        if not Path(model_path).is_file():
            raise ConfigError(
                f"model file for '{name}' not found: {model_path}\n"
                "run: python scripts/download_models.py"
            )
    return cfg


def _check_values(cfg):
    for key, (typ, lo, hi) in SCHEMA.items():
        value = cfg[key]
        if typ is bool:
            if not isinstance(value, bool):
                raise ConfigError(f"config.{key} must be true or false, got {value!r}")
            continue
        # JSON has no int/float distinction for whole numbers, so accept both for a float key.
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"config.{key} must be a number, got {value!r}")
        if typ is int and float(value) != int(value):
            raise ConfigError(f"config.{key} must be a whole number, got {value!r}")
        if lo is not None and value < lo:
            raise ConfigError(f"config.{key} must be >= {lo}, got {value!r}")
        if hi is not None and value > hi:
            raise ConfigError(f"config.{key} must be <= {hi}, got {value!r}")
        cfg[key] = typ(value)
    if cfg["det_input_size"] % 32:
        raise ConfigError(f"config.det_input_size must be a multiple of 32, got {cfg['det_input_size']}")
    if cfg["det_conf"] <= 0:
        raise ConfigError("config.det_conf must be > 0")
