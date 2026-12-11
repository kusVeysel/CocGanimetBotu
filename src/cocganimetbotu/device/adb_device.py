"""Gercek emulator/telefon icin Device uygulamasi."""

from __future__ import annotations

import random

import cv2
import numpy as np
from loguru import logger

from cocganimetbotu.config import AppConfig
from cocganimetbotu.device.adb import prepare_adb, resolve_serial
from cocganimetbotu.device.base import Frame
from cocganimetbotu.device.capture import FrameSource, ScreencapCapture
from cocganimetbotu.device.scrcpy import ScrcpyClient
from cocganimetbotu.device.touch import AdbInputTouch, GestureEngine, TouchBackend
from cocganimetbotu.geometry import NPoint, Size
from cocganimetbotu.geometry import jitter as apply_jitter


class AdbDevice:
    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg
        self.reference_size: Size = tuple(cfg.device.reference_resolution)  # type: ignore[assignment]
        self.package = cfg.game.package
        self._client, self.adb_path = prepare_adb(cfg)
        self.serial = resolve_serial(cfg, self._client)
        self.adb = self._client.device(self.serial)
        ws = self.adb.window_size()
        self.device_size: Size = (ws.width, ws.height)
        logger.info("cihaz: {} ({}x{})", self.serial, *self.device_size)
        if self.device_size != self.reference_size:
            logger.warning(
                "cihaz cozunurlugu {}x{}, referans {}x{}: kareler olceklenecek",
                *self.device_size,
                *self.reference_size,
            )
        self._rng = random.Random()
        self._scrcpy: ScrcpyClient | None = None
        self._touch_backend: TouchBackend | None = None  # ilk dokunmada acilir
        try:
            self._source: FrameSource = self._make_source()
        except Exception:
            self.close()
            raise

    # -- kurulum ----------------------------------------------------------

    def _scrcpy_client(self) -> ScrcpyClient:
        if self._scrcpy is None:
            client = ScrcpyClient(
                self.adb,
                self.cfg.scrcpy,
                self.cfg.resolve(self.cfg.scrcpy.server_path),
                control=self.cfg.device.input == "scrcpy",
            )
            client.start()
            self._scrcpy = client
        return self._scrcpy

    def _make_source(self) -> FrameSource:
        if self.cfg.device.capture == "scrcpy":
            return self._scrcpy_client()
        return ScreencapCapture(lambda cmd: self.adb.shell(cmd, encoding=None, rstrip=False, timeout=15))

    @property
    def _touch(self) -> TouchBackend:
        if self._touch_backend is None:
            if self.cfg.device.input == "scrcpy":
                self._touch_backend = GestureEngine(self._scrcpy_client(), rng=self._rng)
            else:
                self._touch_backend = AdbInputTouch(lambda cmd: self.adb.shell(cmd, timeout=15), self.device_size)
        return self._touch_backend

    def restart_stream(self) -> None:
        """scrcpy akisini kapatip yeniden acar (kurtarma icin)."""
        if self._scrcpy is not None:
            self._scrcpy.close()
            self._scrcpy = None
        self._touch_backend = None
        self._source = self._make_source()

    # -- Device -----------------------------------------------------------

    def capture(self, after: float | None = None, timeout: float = 1.0) -> Frame:
        raw = self._source.grab(after, timeout)
        image = raw.image
        h, w = image.shape[:2]
        if (w, h) != self.reference_size:
            interp = cv2.INTER_AREA if w > self.reference_size[0] else cv2.INTER_LINEAR
            image = cv2.resize(image, self.reference_size, interpolation=interp)
        return Frame(image, raw.seq, raw.ts)

    def frame(self) -> np.ndarray:
        return self.capture().image

    def tap(self, p: NPoint, jitter: float | None = None, press_ms: float | None = None) -> None:
        r = self.cfg.device.tap_jitter if jitter is None else jitter
        q = apply_jitter(p, r, self._rng)
        if press_ms is not None and isinstance(self._touch, GestureEngine):
            self._touch.tap(q, press_ms=press_ms)
        else:
            self._touch.tap(q)

    def drag(self, path: list[NPoint], duration_ms: int) -> None:
        self._touch.drag(path, duration_ms)

    def hold(self, p: NPoint, duration_ms: int) -> None:
        self._touch.hold(p, duration_ms)

    def pinch(self, center: NPoint, scale: float, duration_ms: int = 400) -> None:
        self._touch.pinch(center, scale, duration_ms)

    def key(self, name: str) -> None:
        self._touch.key(name)

    def start_app(self) -> None:
        self.adb.app_start(self.package)

    def stop_app(self) -> None:
        self.adb.app_stop(self.package)

    def app_in_foreground(self) -> bool:
        try:
            return self.adb.app_current().package == self.package
        except Exception as e:
            logger.debug("on plandaki uygulama okunamadi: {}", e)
            return False

    def app_installed(self) -> bool:
        out = self.adb.shell(f"pm list packages {self.package}", timeout=15)
        return f"package:{self.package}" in out.split()

    def shell(self, cmd: str, timeout: float = 15) -> str:
        return self.adb.shell(cmd, timeout=timeout)

    @property
    def capture_backend(self) -> str:
        return self.cfg.device.capture

    @property
    def input_backend(self) -> str:
        return self.cfg.device.input

    @property
    def scrcpy(self) -> ScrcpyClient | None:
        return self._scrcpy

    def close(self) -> None:
        if self._scrcpy is not None:
            self._scrcpy.close()
            self._scrcpy = None
