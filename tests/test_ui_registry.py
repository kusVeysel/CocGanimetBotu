import numpy as np
import pytest

from cocganimetbotu.geometry import Rect
from cocganimetbotu.imageio import imread
from cocganimetbotu.model.ui_registry import UiRegistry, save_template


def _save(tmp_path, name="home.attack_button", rect=Rect(0.0, 0.8, 0.1, 1.0)):
    frame = np.zeros((720, 1280, 3), np.uint8)
    frame[576:, :128] = (0, 200, 255)
    return save_template(
        name=name,
        frame=frame,
        rect=rect,
        project_root=tmp_path,
        templates_dir=tmp_path / "assets" / "templates",
        registry_path=tmp_path / "data" / "ui_registry.yaml",
    )


def test_save_template_writes_png_and_registry(tmp_path):
    entry = _save(tmp_path)
    assert entry.file == "assets/templates/default/home.attack_button.png"
    crop = imread(tmp_path / entry.file)
    assert crop.shape == (144, 128, 3)
    assert tuple(crop[0, 0]) == (0, 200, 255)
    reg = UiRegistry.load(tmp_path / "data" / "ui_registry.yaml")
    assert reg.templates["home.attack_button"].roi == pytest.approx((0.0, 0.77, 0.13, 1.0))
    assert reg.templates["home.attack_button"].source_resolution == (1280, 720)


def test_save_template_updates_existing_entry(tmp_path):
    _save(tmp_path)
    _save(tmp_path, rect=Rect(0.0, 0.9, 0.05, 1.0))
    _save(tmp_path, name="army.close")
    reg = UiRegistry.load(tmp_path / "data" / "ui_registry.yaml")
    assert sorted(reg.templates) == ["army.close", "home.attack_button"]
    assert reg.templates["home.attack_button"].roi[1] == pytest.approx(0.87)


@pytest.mark.parametrize("bad", ["Home", "a b", "../x", "x."])
def test_invalid_names_rejected(tmp_path, bad):
    with pytest.raises(ValueError):
        _save(tmp_path, name=bad)


def test_missing_registry_is_empty(tmp_path):
    assert UiRegistry.load(tmp_path / "yok.yaml").templates == {}
