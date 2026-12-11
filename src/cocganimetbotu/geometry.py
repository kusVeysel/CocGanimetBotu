"""Cozunurlukten bagimsiz geometri.

Butun UI noktalari 0..1 araliginda normalize tutulur. Piksel donusumu yalnizca
cihaz katmaninda ve goruntu islemede yapilir.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

NPoint = tuple[float, float]
Size = tuple[int, int]  # (genislik, yukseklik)


def clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else 1.0 if v > 1.0 else v


def to_px(p: NPoint, size: Size) -> tuple[int, int]:
    """Normalize noktayi piksel koordinatina cevirir (piksel merkezi kurali)."""
    w, h = size
    x = min(int(clamp01(p[0]) * w), w - 1)
    y = min(int(clamp01(p[1]) * h), h - 1)
    return x, y


def to_norm(px: tuple[float, float], size: Size) -> NPoint:
    w, h = size
    return clamp01((px[0] + 0.5) / w), clamp01((px[1] + 0.5) / h)


@dataclass(frozen=True)
class Rect:
    """Normalize dikdortgen: (x1, y1) sol ust, (x2, y2) sag alt."""

    x1: float
    y1: float
    x2: float
    y2: float

    def __post_init__(self) -> None:
        if not (0.0 <= self.x1 < self.x2 <= 1.0 and 0.0 <= self.y1 < self.y2 <= 1.0):
            raise ValueError(f"gecersiz Rect: {self}")

    @classmethod
    def from_list(cls, v: list[float] | tuple[float, ...]) -> Rect:
        if len(v) != 4:
            raise ValueError("Rect icin 4 deger gerekli: [x1, y1, x2, y2]")
        return cls(*(float(x) for x in v))

    @classmethod
    def from_px(cls, x1: int, y1: int, x2: int, y2: int, size: Size) -> Rect:
        w, h = size
        xa, xb = sorted((x1, x2))
        ya, yb = sorted((y1, y2))
        return cls(xa / w, ya / h, min(xb + 1, w) / w, min(yb + 1, h) / h)

    def to_list(self, ndigits: int = 5) -> list[float]:
        return [round(v, ndigits) for v in (self.x1, self.y1, self.x2, self.y2)]

    def to_px(self, size: Size) -> tuple[int, int, int, int]:
        """Dilimleme icin piksel sinirlari: img[y1:y2, x1:x2]."""
        w, h = size
        x1 = int(math.floor(self.x1 * w))
        y1 = int(math.floor(self.y1 * h))
        x2 = max(int(math.ceil(self.x2 * w)), x1 + 1)
        y2 = max(int(math.ceil(self.y2 * h)), y1 + 1)
        return x1, y1, min(x2, w), min(y2, h)

    @property
    def center(self) -> NPoint:
        return (self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    def contains(self, p: NPoint) -> bool:
        return self.x1 <= p[0] <= self.x2 and self.y1 <= p[1] <= self.y2

    def expand(self, margin: float) -> Rect:
        return Rect(
            clamp01(self.x1 - margin),
            clamp01(self.y1 - margin),
            clamp01(self.x2 + margin),
            clamp01(self.y2 + margin),
        )


def jitter(p: NPoint, radius: float, rng: random.Random | None = None) -> NPoint:
    """Noktayi en fazla `radius` kadar rastgele kaydirir (gauss, kirpilmis)."""
    if radius <= 0:
        return p
    rng = rng or random
    angle = rng.uniform(0.0, 2.0 * math.pi)
    r = min(abs(rng.gauss(0.0, radius / 2.0)), radius)
    return clamp01(p[0] + r * math.cos(angle)), clamp01(p[1] + r * math.sin(angle))


def path_length(points: list[NPoint]) -> float:
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def interpolate_path(points: list[NPoint], step: float) -> list[NPoint]:
    """Yolu, ardisik noktalar arasi mesafe `step`i gecmeyecek sekilde sikilastirir."""
    if not points:
        return []
    if step <= 0:
        raise ValueError("step pozitif olmali")
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        n = max(1, math.ceil(math.dist(a, b) / step))
        for k in range(1, n + 1):
            t = k / n
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out
