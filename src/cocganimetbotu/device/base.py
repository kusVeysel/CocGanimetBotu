"""Cihaz katmaninin ortak sozlesmesi (README §6.1)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import numpy as np

from cocganimetbotu.geometry import NPoint, Size


class DeviceError(RuntimeError):
    """Cihazla ilgili genel hata."""


class DeviceDisconnected(DeviceError):
    """Baglanti koptu ya da akis durdu; kurtarma merdiveni devreye girmeli."""


class NotSupported(DeviceError):
    """Secilen arka uc bu islemi desteklemiyor."""


@dataclass(frozen=True)
class Frame:
    image: np.ndarray  # BGR, referans cozunurlukte
    seq: int           # her yeni karede artar
    ts: float          # time.monotonic() ile karenin alindigi an


# Android KeyEvent kodlari (yalnizca kullandiklarimiz)
KEYCODES: dict[str, int] = {
    "HOME": 3,
    "BACK": 4,
    "ENTER": 66,
    "ESCAPE": 111,
    "APP_SWITCH": 187,
}


@runtime_checkable
class Device(Protocol):
    reference_size: Size

    def capture(self, after: float | None = None, timeout: float = 1.0) -> Frame:
        """En son kareyi dondurur. `after` verilirse o andan sonra alinmis kareyi bekler."""
        ...

    def frame(self) -> np.ndarray: ...

    def tap(self, p: NPoint, jitter: float | None = None, press_ms: float | None = None) -> None: ...

    def drag(self, path: list[NPoint], duration_ms: int) -> None: ...

    def hold(self, p: NPoint, duration_ms: int) -> None: ...

    def pinch(self, center: NPoint, scale: float, duration_ms: int = 400) -> None:
        """scale < 1: parmaklar yaklasir (zoom out), scale > 1: uzaklasir (zoom in)."""
        ...

    def key(self, name: str) -> None: ...

    def start_app(self) -> None: ...

    def stop_app(self) -> None: ...

    def app_in_foreground(self) -> bool: ...

    def close(self) -> None: ...
