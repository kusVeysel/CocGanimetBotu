"""Sablon esleme: UI kayit defterindeki sablonlari kendi arama bolgelerinde arar.

Saydam (alfa kanalli) PNG sablonlar maskeli aranir: alfa 0 olan pikseller (or. hesaba gore degisen belediye binasi
resmi) karsilastirmaya girmez, yalnizca her hesapta ayni kalan kisim (dugmenin cercevesi) aranir.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from cocganimetbotu.geometry import NPoint, Rect, Size
from cocganimetbotu.imageio import imread
from cocganimetbotu.model.ui_registry import TemplateEntry, UiRegistry


@dataclass(frozen=True)
class Match:
    name: str
    score: float
    rect: Rect          # eslesen bolge (normalize)
    threshold: float

    @property
    def ok(self) -> bool:
        return self.score >= self.threshold

    @property
    def center(self) -> NPoint:
        return self.rect.center


class TemplateMatcher:
    def __init__(self, registry: UiRegistry, project_root: Path, reference_size: Size) -> None:
        self.registry = registry
        self.project_root = project_root
        self.reference_size = reference_size
        self._cache: dict[str, np.ndarray] = {}
        self._masks: dict[str, np.ndarray | None] = {}

    @classmethod
    def load(cls, registry_path: Path, project_root: Path, reference_size: Size) -> TemplateMatcher:
        return cls(UiRegistry.load(registry_path), project_root, reference_size)

    def names(self) -> list[str]:
        return sorted(self.registry.templates)

    def entry(self, name: str) -> TemplateEntry:
        try:
            return self.registry.templates[name]
        except KeyError:
            raise KeyError(f"sablon kayitli degil: {name} (cocganimetbotu template {name} ile ekleyin)") from None

    def _template(self, name: str) -> np.ndarray:
        if name not in self._cache:
            entry = self.entry(name)
            img = imread(self.project_root / entry.file, alpha=True)
            sw, sh = entry.source_resolution
            rw, rh = self.reference_size
            if (sw, sh) != (rw, rh):
                fx, fy = rw / sw, rh / sh
                img = cv2.resize(img, None, fx=fx, fy=fy, interpolation=cv2.INTER_AREA if fx < 1 else cv2.INTER_LINEAR)
            if img.ndim == 3 and img.shape[2] == 4:
                self._masks[name] = np.where(img[..., 3] > 127, 255, 0).astype(np.uint8)
                img = np.ascontiguousarray(img[..., :3])
            else:
                self._masks[name] = None
            self._cache[name] = img
        return self._cache[name]

    def _mask(self, name: str) -> np.ndarray | None:
        self._template(name)
        return self._masks[name]

    def _variants(self, name: str) -> list[tuple[np.ndarray, np.ndarray | None]]:
        """Kayitli her olcek icin (sablon, maske)."""
        key = f"{name}@scales"
        if key not in self._cache:
            tpl, mask = self._template(name), self._mask(name)
            out = []
            for s in self.entry(name).scales:
                if s == 1.0:
                    out.append((tpl, mask))
                    continue
                interp = cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR
                t = cv2.resize(tpl, None, fx=s, fy=s, interpolation=interp)
                m = None if mask is None else cv2.resize(mask, (t.shape[1], t.shape[0]), interpolation=cv2.INTER_NEAREST)
                out.append((t, m))
            self._cache[key] = out  # type: ignore[assignment]
        return self._cache[key]  # type: ignore[return-value]

    def score(self, frame: np.ndarray, name: str) -> Match:
        """Arama bolgesindeki en iyi eslesmeyi esikten bagimsiz dondurur (kayitli butun olceklerde)."""
        entry = self.entry(name)
        best = None
        for tpl, mask in self._variants(name):
            m = self.score_image(frame, tpl, entry.roi, entry.threshold, name, mask)
            if best is None or m.score > best.score:
                best = m
        return best

    def score_image(
        self, frame: np.ndarray, tpl: np.ndarray, roi, threshold: float, name: str = "?",
        mask: np.ndarray | None = None,
    ) -> Match:
        """Kayit defterinde olmayan bir goruntuyu (or. calisirken kesilen hesap adi) arama bolgesinde arar."""
        result, (x1, y1) = self._result(frame, tpl, roi, mask)
        _, best, _, loc = cv2.minMaxLoc(result)
        if not np.isfinite(best):  # duz renkli bolgelerde NaN olabilir
            best = 0.0
        return self._match(frame, tpl, x1 + loc[0], y1 + loc[1], best, threshold, name)

    def find_all(self, frame: np.ndarray, name: str, min_sep: tuple[int, int] = (40, 20)) -> list[Match]:
        """Esigi gecen butun eslesmeler (ust uste binmeyenler), yukaridan asagi sirali."""
        entry = self.entry(name)
        # En iyi eslesen olcek kullanilir (ayni ekrandaki kopyalar ayni boydadir).
        variants = self._variants(name)
        if len(variants) > 1:
            scores = [self.score_image(frame, t, entry.roi, entry.threshold, name, m).score for t, m in variants]
            tpl, mask = variants[int(np.argmax(scores))]
        else:
            tpl, mask = variants[0]
        result, (x1, y1) = self._result(frame, tpl, entry.roi, mask)
        sx, sy = min_sep
        out: list[Match] = []
        while True:
            _, best, _, (lx, ly) = cv2.minMaxLoc(result)
            if best < entry.threshold:
                break
            out.append(self._match(frame, tpl, x1 + lx, y1 + ly, best, entry.threshold, name))
            result[max(0, ly - sy):ly + sy, max(0, lx - sx):lx + sx] = -1.0
        return sorted(out, key=lambda m: m.rect.y1)

    def _result(self, frame: np.ndarray, tpl: np.ndarray, roi, mask: np.ndarray | None = None
                ) -> tuple[np.ndarray, tuple[int, int]]:
        h, w = frame.shape[:2]
        if (w, h) != self.reference_size:
            raise ValueError(f"kare {w}x{h}, referans {self.reference_size[0]}x{self.reference_size[1]} olmali")
        th, tw = tpl.shape[:2]
        x1, y1, x2, y2 = Rect.from_list(roi).to_px((w, h))
        # Arama bolgesi sablondan kucukse sablon boyuna genislet.
        x2, y2 = max(x2, min(w, x1 + tw)), max(y2, min(h, y1 + th))
        x1, y1 = min(x1, w - tw), min(y1, h - th)
        if mask is None:
            result = cv2.matchTemplate(frame[y1:y2, x1:x2], tpl, cv2.TM_CCOEFF_NORMED)
        else:
            result = cv2.matchTemplate(frame[y1:y2, x1:x2], tpl, cv2.TM_CCOEFF_NORMED, mask=mask)
        # Duz renkli bolgelerde (ve maskeli aramada) NaN / sonsuz cikabilir.
        return np.nan_to_num(result, nan=0.0, posinf=0.0, neginf=0.0), (x1, y1)

    @staticmethod
    def _match(frame, tpl, mx: int, my: int, score: float, threshold: float, name: str) -> Match:
        h, w = frame.shape[:2]
        th, tw = tpl.shape[:2]
        rect = Rect.from_px(mx, my, mx + tw - 1, my + th - 1, (w, h))
        return Match(name, float(score), rect, threshold)

    def find(self, frame: np.ndarray, name: str) -> Match | None:
        m = self.score(frame, name)
        return m if m.ok else None
