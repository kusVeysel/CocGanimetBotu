"""Sablon esleme: UI kayit defterindeki sablonlari kendi arama bolgelerinde arar."""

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
            img = imread(self.project_root / entry.file)
            sw, sh = entry.source_resolution
            rw, rh = self.reference_size
            if (sw, sh) != (rw, rh):
                fx, fy = rw / sw, rh / sh
                img = cv2.resize(img, None, fx=fx, fy=fy, interpolation=cv2.INTER_AREA if fx < 1 else cv2.INTER_LINEAR)
            self._cache[name] = img
        return self._cache[name]

    def score(self, frame: np.ndarray, name: str) -> Match:
        """Arama bolgesindeki en iyi eslesmeyi esikten bagimsiz dondurur."""
        h, w = frame.shape[:2]
        if (w, h) != self.reference_size:
            raise ValueError(f"kare {w}x{h}, referans {self.reference_size[0]}x{self.reference_size[1]} olmali")
        entry = self.entry(name)
        tpl = self._template(name)
        th, tw = tpl.shape[:2]
        x1, y1, x2, y2 = Rect.from_list(entry.roi).to_px((w, h))
        # Arama bolgesi sablondan kucukse sablon boyuna genislet.
        x2, y2 = max(x2, min(w, x1 + tw)), max(y2, min(h, y1 + th))
        x1, y1 = min(x1, w - tw), min(y1, h - th)
        roi = frame[y1:y2, x1:x2]
        result = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
        _, best, _, loc = cv2.minMaxLoc(result)
        if not np.isfinite(best):  # duz renkli bolgelerde NaN olabilir
            best = 0.0
        mx, my = x1 + loc[0], y1 + loc[1]
        rect = Rect.from_px(mx, my, mx + tw - 1, my + th - 1, (w, h))
        return Match(name, float(best), rect, entry.threshold)

    def find(self, frame: np.ndarray, name: str) -> Match | None:
        m = self.score(frame, name)
        return m if m.ok else None
