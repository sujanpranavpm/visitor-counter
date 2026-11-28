"""config.json validation: defaults, type checks, range checks and missing files."""
import json
from pathlib import Path

import pytest

from vcount.config import ConfigError, load_config


def write_config(tmp_path, **overrides):
    models = tmp_path / "models"
    models.mkdir(exist_ok=True)
    for name in ("det.onnx", "rec.onnx"):
        (models / name).write_bytes(b"placeholder")
    cfg = {
        "num_threads": 0,
        "detection_frame_skip": 2,
        "det_input_size": 640,
        "det_conf": 0.5,
        "min_face_px": 32,
        "track_max_age_s": 1.0,
        "exit_grace_s": 2.0,
        "registration_min_quality": 0.5,
        "match_threshold": 0.4,
        "models": {"detector": "models/det.onnx", "recognizer": "models/rec.onnx"},
    }
    cfg.update(overrides)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(cfg))
    return path


def test_defaults_fill_optional_keys(tmp_path):
    cfg = load_config(write_config(tmp_path))
    assert cfg["mirror_every"] == 1
    assert cfg["prefetch_frames"] == 8
    assert Path(cfg["models"]["detector"]).name == "det.onnx"
    assert Path(cfg["models"]["detector"]).is_absolute()


def test_unknown_key_is_ignored(tmp_path):
    path = write_config(tmp_path, something_new=3)
    assert load_config(path)["detection_frame_skip"] == 2


@pytest.mark.parametrize("key,value", [
    ("detection_frame_skip", 0),
    ("det_input_size", 100),        # not a multiple of 32
    ("det_conf", 0),
    ("det_conf", 1.5),
    ("match_threshold", 2.0),
    ("registration_min_quality", -0.1),
    ("track_max_age_s", -1),
    ("num_threads", -4),
    ("detector_workers", 0),
    ("detection_frame_skip", "two"),
])
def test_invalid_values_are_rejected(tmp_path, key, value):
    with pytest.raises(ConfigError) as err:
        load_config(write_config(tmp_path, **{key: value}))
    assert key in str(err.value)


def test_missing_model_names_the_file_and_the_fix(tmp_path):
    path = write_config(tmp_path)
    (tmp_path / "models" / "det.onnx").unlink()
    with pytest.raises(ConfigError) as err:
        load_config(path)
    assert "det.onnx" in str(err.value) and "download_models" in str(err.value)


def test_broken_json_is_reported(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json")
    with pytest.raises(ConfigError) as err:
        load_config(path)
    assert "not valid JSON" in str(err.value)


def test_missing_models_section(tmp_path):
    path = write_config(tmp_path)
    data = json.loads(path.read_text())
    del data["models"]
    path.write_text(json.dumps(data))
    with pytest.raises(ConfigError):
        load_config(path)
