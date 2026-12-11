"""Ekran yakalama arka uclari.

scrcpy akisi asil yoldur (bkz. scrcpy.py). `screencap` her karede cihazda tam bir
goruntu urettigi icin yavastir (yuzlerce ms); hata ayiklama ve yedek icindir.
"""

from __future__ import annotations

import struct
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import cv2
import numpy as np

from cocganimetbotu.device.base import DeviceError


@dataclass(frozen=True)
class RawFrame:
    image: np.ndarray  # BGR, cihazin kendi cozunurlugunde
    seq: int
    ts: float


class FrameSource(Protocol):
    def grab(self, after: float | None = None, timeout: float = 1.0) -> RawFrame: ...

    def close(self) -> None: ...


# android.graphics.PixelFormat
_RGBA_8888 = 1
_RGBX_8888 = 2
_BGRA_8888 = 5


def parse_screencap_raw(data: bytes) -> np.ndarray:
    """`screencap` (PNG'siz) ciktisini BGR goruntuye cevirir.

    Baslik Android 8 ve oncesinde 12 bayt (w, h, format), Android 9+ surumlerinde
    16 bayttir (renk uzayi eklenir). Baslik uzunlugu toplam boyuttan cikarilir.
    """
    if len(data) < 12:
        raise DeviceError(f"screencap ciktisi cok kisa ({len(data)} bayt)")
    w, h, fmt = struct.unpack_from("<III", data, 0)
    pixels = w * h * 4
    header = len(data) - pixels
    if w == 0 or h == 0 or header not in (12, 16):
        raise DeviceError(f"beklenmeyen screencap boyutu: {len(data)} bayt, {w}x{h}")
    arr = np.frombuffer(data, dtype=np.uint8, count=pixels, offset=header).reshape(h, w, 4)
    if fmt in (_RGBA_8888, _RGBX_8888):
        return cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
    if fmt == _BGRA_8888:
        return cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
    raise DeviceError(f"desteklenmeyen piksel formati: {fmt}")


class ScreencapCapture:
    def __init__(self, shell_bytes: Callable[[str], bytes]) -> None:
        self._shell_bytes = shell_bytes
        self._seq = 0

    def grab(self, after: float | None = None, timeout: float = 1.0) -> RawFrame:
        # Her cagri yeni bir goruntu alir; `after` kosulu kendiliginden saglanir.
        t0 = time.monotonic()
        image = parse_screencap_raw(self._shell_bytes("screencap"))
        self._seq += 1
        return RawFrame(image, self._seq, t0)

    def close(self) -> None:
        pass
