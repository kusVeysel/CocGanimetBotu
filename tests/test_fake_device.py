import numpy as np
import pytest
import yaml

from cocganimetbotu.device.base import Device
from cocganimetbotu.device.fake_device import STOPPED, FakeDevice, Scenario
from cocganimetbotu.imageio import imwrite

SCENARIO = {
    "start": "home",
    "screens": {
        "home": {
            "image": {"color": [20, 120, 20], "text": "HOME"},
            "on_tap": [{"rect": [0.0, 0.8, 0.15, 1.0], "goto": "army"}],
            "on_key": {"BACK": "home"},
        },
        "army": {
            "image": {"color": [120, 20, 20], "text": "ARMY"},
            "on_key": {"BACK": "home"},
            "after": {"seconds": 2.0, "goto": "home"},
        },
    },
}


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make(clock=None):
    return FakeDevice(Scenario.model_validate(SCENARIO), clock=clock or Clock())


def test_satisfies_device_protocol():
    assert isinstance(make(), Device)


def test_tap_rule_transitions_and_records():
    dev = make()
    dev.tap((0.5, 0.5))
    assert dev.current_screen == "home"
    dev.tap((0.05, 0.9))
    assert dev.current_screen == "army"
    assert [a.screen for a in dev.actions_of("tap")] == ["home", "home"]


def test_key_and_after_rules():
    clock = Clock()
    dev = make(clock)
    dev.tap((0.05, 0.9))
    dev.key("back")
    assert dev.current_screen == "home"
    dev.tap((0.05, 0.9))
    clock.t += 1.9
    assert dev.current_screen == "army"
    clock.t += 0.2
    assert dev.current_screen == "home"


def test_frames_are_reference_size_and_read_only():
    dev = make()
    f1, f2 = dev.capture(), dev.capture()
    assert f1.image.shape == (720, 1280, 3)
    assert f2.seq == f1.seq + 1
    with pytest.raises(ValueError):
        f1.image[0, 0] = 0


def test_distinct_screens_render_differently():
    dev = make()
    home = dev.frame()
    dev.tap((0.05, 0.9))
    assert not np.array_equal(home, dev.frame())


def test_app_lifecycle():
    dev = make()
    dev.stop_app()
    assert not dev.app_in_foreground()
    assert dev.current_screen == STOPPED
    dev.start_app()
    assert dev.app_in_foreground() and dev.current_screen == "home"


def test_unknown_target_rejected():
    bad = {"start": "home", "screens": {"home": {"image": {"color": [0, 0, 0]}, "on_key": {"BACK": "nowhere"}}}}
    with pytest.raises(ValueError, match="nowhere"):
        Scenario.model_validate(bad)


def test_from_file_with_images(tmp_path):
    img = np.zeros((360, 640, 3), np.uint8)
    img[:, :320] = (0, 0, 255)
    imwrite(tmp_path / "half.png", img)
    (tmp_path / "s.yaml").write_text(
        yaml.safe_dump({"start": "a", "screens": {"a": {"image": "half.png"}}}), encoding="utf-8"
    )
    dev = FakeDevice.from_file(tmp_path / "s.yaml")
    frame = dev.frame()
    assert frame.shape == (720, 1280, 3)  # referansa olceklendi
    assert tuple(frame[10, 10]) == (0, 0, 255)


def test_from_images_plays_in_order(tmp_path):
    paths = []
    for i in range(3):
        img = np.full((720, 1280, 3), i * 50, np.uint8)
        paths.append(imwrite(tmp_path / f"{i}.png", img))
    dev = FakeDevice.from_images(paths)
    values = [int(dev.frame()[0, 0, 0]) for _ in range(4)]
    assert values == [0, 50, 100, 100]  # sonda son karede kalir
