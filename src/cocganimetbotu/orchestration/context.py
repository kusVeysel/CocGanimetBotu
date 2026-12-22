"""Bot baglami: cihaz + algi + ayarlar + saat. Butun orkestrasyon kodu bunun uzerinden calisir."""

from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from loguru import logger

from cocganimetbotu.config import AppConfig, BotConfig
from cocganimetbotu.device.base import Device, DeviceDisconnected
from cocganimetbotu.model.screens import Screen, ScreenDefs
from cocganimetbotu.perception.screen_classifier import Classification, ScreenClassifier
from cocganimetbotu.perception.templates import TemplateMatcher
from cocganimetbotu.telemetry import Telemetry


def snapshot_saver():
    """COCGANIMETBOTU_SNAPSHOTS bir klasor gosteriyorsa teshis karelerini (kahraman birakma, odul secimi) oraya yazar.
    Kareler rakip adini icerebilir: proje disinda bir klasor verin."""
    folder = os.environ.get("COCGANIMETBOTU_SNAPSHOTS")
    if not folder:
        return None
    from cocganimetbotu.imageio import imwrite

    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)

    def save(name: str, frame) -> None:
        imwrite(out / f"{time.strftime('%H%M%S')}-{int(time.monotonic() * 1000) % 1000:03d}-{name}.png", frame)
    return save


class NavigationError(Exception):
    """Beklenen ekrana ulasilamadi; kurtarma merdiveni devreye girmeli."""


class OperatorNeeded(Exception):
    """Bot guvenle devam edemiyor; insan mudahalesi gerekli (or. oyun guncellemesi).

    retryable=True: sebep gecici olabilir (sunucu bakimi, baglanti, mola); uzun bir beklemeden sonra
    yeniden denemek guvenlidir. Play guncellemesi gibi durumlar retryable degildir.
    """

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class TapNotAllowed(Exception):
    """Izin listesinde olmayan bir cipaya dokunma girisimi."""


@dataclass(frozen=True)
class Observation:
    frame: np.ndarray
    cls: Classification
    ts: float

    @property
    def screen(self) -> Screen:
        return self.cls.screen


class BotContext:
    def __init__(
        self,
        device: Device,
        classifier: ScreenClassifier,
        cfg: BotConfig,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.device = device
        self.classifier = classifier
        self.cfg = cfg
        self.clock = clock
        self.sleep = sleep
        self.last: Observation | None = None
        self.stats: dict[str, int] = {}
        self._last_known: Screen | None = None
        self.rng = random.Random()
        self.telemetry = Telemetry.disabled()   # hesap verileri (farm acar); kapaliyken hicbir sey yazmaz

    @classmethod
    def from_config(cls, cfg: AppConfig, device: Device, **kwargs) -> BotContext:
        root = cfg.resolve(Path("."))
        matcher = TemplateMatcher.load(cfg.resolve(cfg.paths.ui_registry), root, device.reference_size)
        classifier = ScreenClassifier(matcher, ScreenDefs.load(cfg.resolve(cfg.paths.screens)))
        return cls(device, classifier, cfg.bot, **kwargs)

    def count(self, key: str) -> None:
        self.stats[key] = self.stats.get(key, 0) + 1

    def _px(self, p: tuple[float, float]) -> tuple[float, float]:
        w, h = self.device.reference_size
        return (round(p[0] * w, 1), round(p[1] * h, 1))

    def _record_tap(self, kind: str, name: str, p: tuple[float, float], press_ms: float | None = None,
                    center: tuple[float, float] | None = None, template: str | None = None) -> None:
        """Dokunusu hesap verilerine yazar. center: hedefin (sablonun) ortasi, kaymayi gostermek icin; template:
        dokunulan sablonun adi (raporda dokunuslar sablonun uzerinde gosterilir)."""
        x, y = self._px(p)
        cx, cy = self._px(center) if center is not None else (None, None)
        self.telemetry.emit("dokunus", tur=kind, ad=name, x=x, y=y, cx=cx, cy=cy, sablon=template,
                            ms=round(press_ms, 1) if press_ms is not None else None)

    # -- algi -------------------------------------------------------------

    def _restart_stream(self, why: str) -> bool:
        restart = getattr(self.device, "restart_stream", None)
        if restart is None:
            return False
        logger.warning("{}; akis yeniden baslatiliyor", why)
        self.count("stream_restarts")
        self.telemetry.emit("akis_koptu", neden=why)
        restart()
        return True

    def capture(self, after: float | None = None) -> np.ndarray:
        """Kare alir; scrcpy akisi koptuysa bir kez yeniden baslatip tekrar dener."""
        try:
            return self.device.capture(after=after).image
        except DeviceDisconnected as exc:
            if not self._restart_stream(f"goruntu akisi koptu ({exc})"):
                raise
            return self.device.capture(after=after).image

    def tap_field(self, point: tuple[float, float], jitter: float | None = None, press_ms: float | None = None,
                  label: str = "saha", center: tuple[float, float] | None = None, template: str | None = None) -> None:
        """Savas alanina dokunma (birlik birakma). Kontrol kanali koptuysa akisi yeniden baslatip bir kez dener.
        label hesap verilerinde dokunusun turu olur (goblin, kahraman, kart); kartta center/template kartin ortasi
        ve sablonu."""
        self._record_tap(label, template or label, point, press_ms, center, template)
        try:
            self.device.tap(point, jitter=jitter, press_ms=press_ms)
        except DeviceDisconnected as exc:
            if not self._restart_stream(f"dokunma kanali koptu ({exc})"):
                raise
            self.device.tap(point, jitter=jitter, press_ms=press_ms)

    def observe(self, fresh: bool = True) -> Observation:
        """Yeni bir kare alip siniflandirir. `fresh`: son eylemden sonra uretilmis kare bekle."""
        image = self.capture(self.clock() if fresh else None)
        cls = self.classifier.classify(image)
        obs = Observation(image, cls, self.clock())
        prev = self.last.screen if self.last else None
        if cls.screen != prev:
            if cls.screen == Screen.UNKNOWN:
                # Menu acilis/kapanis animasyonlari kisa sureli 'unknown' uretir; bu normaldir.
                logger.debug("ekran: {} -> {}", prev.value if prev else "-", cls.describe())
            else:
                if cls.screen != self._last_known:
                    self.telemetry.emit("ekran", ad=cls.screen.value,
                                        onceki=self._last_known.value if self._last_known else None)
                    logger.opt(colors=True).info("<dim>ekran: {} → {}</dim>",
                                                 self._last_known.value if self._last_known else "-", cls.screen.value)
                logger.debug("skorlar: {}", cls.describe())
                self._last_known = cls.screen
        self.last = obs
        return obs

    # -- eylem ------------------------------------------------------------

    def tap_anchor(self, anchor: str, obs: Observation | None = None) -> None:
        """Gorunen bir cipaya dokunur. Yalnizca izin listesindeki cipalar kabul edilir."""
        self._check_allowed(anchor)
        obs = obs or self.observe()
        match = obs.cls.matches.get(anchor) or self.classifier.matcher.score(obs.frame, anchor)
        if not match.ok:
            raise NavigationError(f"'{anchor}' ekranda gorunmuyor (skor {match.score:.2f})")
        p = self.spread(match.center)
        logger.debug("dokun: {} @ ({:.3f}, {:.3f})", anchor, *p)
        self.count("taps")
        self._record_tap("dugme", anchor, p, center=match.center, template=anchor)
        self.device.tap(p, jitter=0.0)

    def tap_point(self, name: str, point: tuple[float, float]) -> None:
        """Ekranda bulunmus bir noktaya dokunur (or. listede bulunan hesap satiri, sablona gore hesaplanan kart
        ortasi); ad yine izin listesinde olmali. Nokta da +-tap_spread_px kaydirilir."""
        self._check_allowed(name)
        p = self.spread(point)
        logger.debug("dokun: {} @ ({:.3f}, {:.3f})", name, *p)
        self.count("taps")
        self._record_tap("nokta", name, p, center=point)
        self.device.tap(p, jitter=0.0)

    def spread(self, point: tuple[float, float]) -> tuple[float, float]:
        """Noktayi x ve y'de +-tap_spread_px (referans cozunurlukte) rastgele kaydirir."""
        r = self.cfg.tap_spread_px
        w, h = self.device.reference_size
        x = point[0] + self.rng.uniform(-r, r) / w
        y = point[1] + self.rng.uniform(-r, r) / h
        return (min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0))

    def drag(self, name: str, path: list[tuple[float, float]], duration_ms: int) -> None:
        """Izinli bir surukleme (or. liste kaydirma); ad izin listesinde olmali."""
        self._check_allowed(name)
        logger.debug("surukle: {} {} -> {}", name, path[0], path[-1])
        self.count("drags")
        (x1, y1), (x2, y2) = self._px(path[0]), self._px(path[-1])
        self.telemetry.emit("surukleme", ad=name, x1=x1, y1=y1, x2=x2, y2=y2, ms=duration_ms)
        self.device.drag(path, duration_ms)

    def allowed(self, name: str) -> bool:
        """Izin listesi: tam ad ya da 'onek.*' deseni (or. account.* -> account.hesap3)."""
        return any(name == a or (a.endswith(".*") and name.startswith(a[:-1])) for a in self.cfg.tap_allowlist)

    def _check_allowed(self, name: str) -> None:
        if not self.allowed(name):
            raise TapNotAllowed(f"'{name}' dokunma izin listesinde yok (bot.tap_allowlist)")

    def press(self, key: str) -> None:
        logger.debug("tus: {}", key)
        self.count("keys")
        self.telemetry.emit("tus", ad=key)
        self.device.key(key)

    def wait(self, seconds: float) -> None:
        """Bekler; sure her seferinde %100 ile %(100 + wait_jitter) arasinda rastgele uzar (sabit bir ritim
        olusmasin). Kisalmaz: beklemelerin cogu bir animasyonun bitmesi icin gereken en az suredir."""
        if seconds > 0:
            j = self.cfg.wait_jitter
            self.sleep(seconds * self.rng.uniform(1.0, 1.0 + j) if j else seconds)

    def wait_for(self, targets: set[Screen] | frozenset[Screen], timeout: float) -> Observation | None:
        """Hedef ekranlardan biri gorunene kadar bekler; zaman asiminda None."""
        deadline = self.clock() + timeout
        while True:
            obs = self.observe()
            if obs.screen in targets:
                return obs
            if self.clock() >= deadline:
                return None
            self.wait(self.cfg.poll_interval_s)
