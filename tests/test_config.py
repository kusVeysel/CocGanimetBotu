import pytest
from pydantic import ValidationError

from cocganimetbotu.config import AppConfig, deep_merge, load_config


def test_default_config_loads():
    cfg = load_config()
    assert cfg.device.reference_resolution == (1280, 720)
    assert cfg.scrcpy.version == "5.0.1"
    assert cfg.scrcpy.sha256 and len(cfg.scrcpy.sha256) == 64
    assert cfg.resolve(cfg.scrcpy.server_path).is_absolute()


def test_overrides_merge_deeply():
    cfg = load_config(overrides={"device": {"capture": "screencap"}})
    assert cfg.device.capture == "screencap"
    assert cfg.device.input == "scrcpy"  # digerleri korunur


def test_unknown_keys_rejected():
    with pytest.raises(ValidationError):
        AppConfig.model_validate({"device": {"captur": "scrcpy"}})


def test_invalid_backend_rejected():
    with pytest.raises(ValidationError):
        load_config(overrides={"device": {"input": "minitouch"}})


def test_deep_merge_does_not_mutate():
    base = {"a": {"b": 1, "c": 2}}
    out = deep_merge(base, {"a": {"b": 3}})
    assert out == {"a": {"b": 3, "c": 2}} and base == {"a": {"b": 1, "c": 2}}
