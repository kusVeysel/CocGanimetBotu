"""L0 cihaz katmani."""

from __future__ import annotations

from cocganimetbotu.config import AppConfig
from cocganimetbotu.device.base import Device, DeviceDisconnected, DeviceError, Frame, NotSupported


def open_device(cfg: AppConfig) -> Device:
    """Konfigurasyona gore gercek ya da sahte cihaz acar."""
    size = tuple(cfg.device.reference_resolution)
    if cfg.device.kind == "fake":
        from cocganimetbotu.device.fake_device import FakeDevice

        if cfg.device.fake_scenario is None:
            raise DeviceError("device.kind=fake icin device.fake_scenario gerekli")
        return FakeDevice.from_file(cfg.resolve(cfg.device.fake_scenario), size)  # type: ignore[arg-type]
    from cocganimetbotu.device.adb_device import AdbDevice

    return AdbDevice(cfg)


__all__ = ["Device", "DeviceDisconnected", "DeviceError", "Frame", "NotSupported", "open_device"]
