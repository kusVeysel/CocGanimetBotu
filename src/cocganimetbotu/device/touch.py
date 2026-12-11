"""Dokunma arka uclari ve jest motoru.

Dusuk seviye arka uc yalnizca isaretci olaylari (DOWN/MOVE/UP) uretir; dokunma,
surukleme, basili tutma ve pinch gibi jestler `GestureEngine` icinde bir kez
yazilir. `adb input` cok parmakli olay desteklemedigi icin kendi jestlerini
dogrudan komutlara cevirir.
"""

from __future__ import annotations

import math
import random
import time
from typing import Callable, Protocol

from loguru import logger

from cocganimetbotu.device.base import KEYCODES, NotSupported
from cocganimetbotu.geometry import NPoint, Size, clamp01, interpolate_path, to_px

ACTION_DOWN = 0
ACTION_UP = 1
ACTION_MOVE = 2


class PointerSink(Protocol):
    def pointer(self, action: int, pointer_id: int, p: NPoint) -> None: ...

    def key(self, name: str) -> None: ...


class TouchBackend(Protocol):
    def tap(self, p: NPoint) -> None: ...

    def drag(self, path: list[NPoint], duration_ms: int) -> None: ...

    def hold(self, p: NPoint, duration_ms: int) -> None: ...

    def pinch(self, center: NPoint, scale: float, duration_ms: int) -> None: ...

    def key(self, name: str) -> None: ...


class GestureEngine:
    """Isaretci olaylarindan jest ureten arka uc (scrcpy kontrol kanali gibi)."""

    MOVE_STEP = 0.01          # surukleme sirasinda olaylar arasi en buyuk mesafe (normalize)
    MIN_EVENT_INTERVAL = 0.004

    def __init__(
        self,
        sink: PointerSink,
        sleep: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
        press_ms: tuple[int, int] = (40, 90),
    ) -> None:
        self.sink = sink
        self.sleep = sleep
        self.rng = rng or random.Random()
        self.press_ms = press_ms

    def tap(self, p: NPoint, press_ms: float | None = None) -> None:
        """press_ms: basili tutma suresi; verilmezse press_ms araligindan (menu dugmeleri)."""
        self.sink.pointer(ACTION_DOWN, 0, p)
        ms = self.rng.uniform(*self.press_ms) if press_ms is None else press_ms
        self.sleep(max(ms, 0.0) / 1000.0)
        self.sink.pointer(ACTION_UP, 0, p)

    def hold(self, p: NPoint, duration_ms: int) -> None:
        self.sink.pointer(ACTION_DOWN, 0, p)
        self.sleep(max(duration_ms, 0) / 1000.0)
        self.sink.pointer(ACTION_UP, 0, p)

    def drag(self, path: list[NPoint], duration_ms: int) -> None:
        if len(path) < 2:
            raise ValueError("surukleme icin en az iki nokta gerekli")
        pts = interpolate_path(path, self.MOVE_STEP)
        interval = max(duration_ms / 1000.0 / (len(pts) - 1), self.MIN_EVENT_INTERVAL)
        self.sink.pointer(ACTION_DOWN, 0, pts[0])
        for p in pts[1:]:
            self.sleep(interval)
            self.sink.pointer(ACTION_MOVE, 0, p)
        self.sink.pointer(ACTION_UP, 0, pts[-1])

    def pinch(self, center: NPoint, scale: float, duration_ms: int = 400, radius: float = 0.12) -> None:
        if scale <= 0:
            raise ValueError("scale pozitif olmali")
        cx, cy = center
        # Iki parmak, merkezden capraz yonde simetrik hareket eder.
        dx, dy = radius / math.sqrt(2), radius / math.sqrt(2)
        start_r, end_r = (1.0, scale) if scale < 1 else (1.0 / scale, 1.0)
        steps = max(8, int(duration_ms / 16))

        def at(r: float, sign: int) -> NPoint:
            return clamp01(cx + sign * dx * r), clamp01(cy + sign * dy * r)

        self.sink.pointer(ACTION_DOWN, 0, at(start_r, -1))
        self.sink.pointer(ACTION_DOWN, 1, at(start_r, +1))
        for k in range(1, steps + 1):
            self.sleep(duration_ms / 1000.0 / steps)
            r = start_r + (end_r - start_r) * k / steps
            self.sink.pointer(ACTION_MOVE, 0, at(r, -1))
            self.sink.pointer(ACTION_MOVE, 1, at(r, +1))
        self.sink.pointer(ACTION_UP, 1, at(end_r, +1))
        self.sink.pointer(ACTION_UP, 0, at(end_r, -1))

    def key(self, name: str) -> None:
        self.sink.key(name)


class AdbInputTouch:
    """`adb shell input` ile dokunma. Yavastir (komut basina 100-300 ms), yedek yoldur."""

    def __init__(self, shell: Callable[[str], str], size: Size) -> None:
        self.shell = shell
        self.size = size

    def _px(self, p: NPoint) -> tuple[int, int]:
        return to_px(p, self.size)

    def tap(self, p: NPoint) -> None:
        x, y = self._px(p)
        self.shell(f"input tap {x} {y}")

    def hold(self, p: NPoint, duration_ms: int) -> None:
        x, y = self._px(p)
        self.shell(f"input swipe {x} {y} {x} {y} {int(duration_ms)}")

    def drag(self, path: list[NPoint], duration_ms: int) -> None:
        if len(path) < 2:
            raise ValueError("surukleme icin en az iki nokta gerekli")
        if len(path) > 2:
            logger.warning("adb input yalnizca duz surukleme destekler; ilk ve son nokta kullanildi")
        (x1, y1), (x2, y2) = self._px(path[0]), self._px(path[-1])
        self.shell(f"input swipe {x1} {y1} {x2} {y2} {int(duration_ms)}")

    def pinch(self, center: NPoint, scale: float, duration_ms: int) -> None:
        raise NotSupported("adb input cok parmakli jest (pinch) desteklemez; input=scrcpy kullanin")

    def key(self, name: str) -> None:
        code = KEYCODES.get(name.upper())
        if code is None:
            raise ValueError(f"bilinmeyen tus: {name}")
        self.shell(f"input keyevent {code}")
