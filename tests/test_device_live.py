"""Gercek emulatorle duman testi: `pytest --device` ile calisir (emulator acik olmali)."""

import time

import pytest

from cocganimetbotu.config import load_config

pytestmark = pytest.mark.device


@pytest.fixture(scope="module")
def device():
    from cocganimetbotu.device.adb_device import AdbDevice

    dev = AdbDevice(load_config())
    yield dev
    dev.close()


def test_frames_arrive_at_reference_size(device):
    f1 = device.capture()
    assert f1.image.shape[1::-1] == device.reference_size
    f2 = device.capture(after=f1.ts, timeout=2.0)
    assert f2.seq >= f1.seq


def test_capture_after_waits_for_fresh_frame(device):
    t = time.monotonic()
    f = device.capture(after=t, timeout=2.0)
    assert f.ts > t  # ekran duragan olsa bile scrcpy kareyi periyodik tekrarlar


def test_screencap_backend_matches_size():
    from cocganimetbotu.device.adb_device import AdbDevice

    dev = AdbDevice(load_config(overrides={"device": {"capture": "screencap", "input": "adb"}}))
    try:
        assert dev.frame().shape[1::-1] == dev.reference_size
    finally:
        dev.close()
