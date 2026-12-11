"""Clash of Clans rakam okuyucu.

Oyunun rakamlari kalin, koyu kenarli ozel bir yazi tipiyle yazilir; genel amacli OCR burada zayiftir.
Yontem:
  1. Arama bolgesinde rakamin dolgu rengine gore maske cikar (sari: kesif ganimeti, beyaz: kaynaklar).
     Koyu kenar cizgisi rakamlari birbirinden ayirir.
  2. Bagli bilesenleri soldan saga sirala, rakam yuksekligine uymayanlari at.
  3. Her parcayi sabit boyuta getirip etiketli orneklerle karsilastir (en yakin komsu, korelasyon).
  4. Buyuk bir bosluk (or. ganimetin yanindaki ikon) ya da tanınmayan bir parca sayinin sonudur.

Ornekler `assets/digits/<rakam>/*.png` altinda ikili (0/255) goruntulerdir.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from cocganimetbotu.geometry import Rect
from cocganimetbotu.imageio import imread

Color = Literal["yellow", "white", "pale"]
GLYPH = 16  # normalize glif boyutu (kare)


def text_mask(bgr: np.ndarray, color: Color) -> np.ndarray:
    """Rakam dolgusunun ikili maskesi."""
    b, g, r = (bgr[..., i].astype(np.int16) for i in range(3))
    lo = np.minimum(np.minimum(r, g), b)
    if color == "yellow":
        m = (r > 185) & (g > 185) & (b < np.minimum(r, g) - 35)
    elif color == "white":
        m = (lo > 200) & (np.maximum(np.maximum(r, g), b) - lo < 40)
    else:  # pale: soluk tonlu her acik dolgu (sarimsi beyaz, pembemsi beyaz, acik gri)
        m = lo > 175
    return (m.astype(np.uint8)) * 255


def normalize_glyph(mask: np.ndarray) -> np.ndarray:
    """Glif maskesini en-boy oranini koruyarak GLYPHxGLYPH kareye yerlestirir."""
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return np.zeros((GLYPH, GLYPH), np.uint8)
    crop = mask[ys.min(): ys.max() + 1, xs.min(): xs.max() + 1]
    h, w = crop.shape
    scale = GLYPH / max(h, w)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    small = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA)
    out = np.zeros((GLYPH, GLYPH), np.uint8)
    x0, y0 = (GLYPH - nw) // 2, (GLYPH - nh) // 2
    out[y0: y0 + nh, x0: x0 + nw] = small
    return out


@dataclass(frozen=True)
class Glyph:
    x1: int
    x2: int
    y1: int
    y2: int
    mask: np.ndarray  # ROI boyutunda, yalnizca bu glifin pikselleri

    @property
    def width(self) -> int:
        return self.x2 - self.x1

    @property
    def height(self) -> int:
        return self.y2 - self.y1


def segment(mask: np.ndarray, min_height_frac: float = 0.7) -> list[Glyph]:
    """Maskedeki rakam adaylarini soldan saga dondurur."""
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        return []
    # Cok ince dikey parcalar (kart kenarligi gibi) rakam olamaz; en dar rakam '1' bile ~5 px.
    comps = [(stats[i], i) for i in range(1, n)
             if stats[i][cv2.CC_STAT_AREA] >= 6 and stats[i][cv2.CC_STAT_WIDTH] > 2]
    if not comps:
        return []
    tallest = float(np.median([s[cv2.CC_STAT_HEIGHT] for s, _ in comps]))
    glyphs: list[list] = []
    for s, i in sorted(comps, key=lambda c: c[0][cv2.CC_STAT_LEFT]):
        x, y, w, h = s[cv2.CC_STAT_LEFT], s[cv2.CC_STAT_TOP], s[cv2.CC_STAT_WIDTH], s[cv2.CC_STAT_HEIGHT]
        # Yatayda buyuk olcude ortusen parcalar ayni glife aittir (kirik dolgu).
        if glyphs and x < glyphs[-1][1] - 1 and min(x + w, glyphs[-1][1]) - x > 0.5 * w:
            g = glyphs[-1]
            g[0], g[1], g[2], g[3] = min(g[0], x), max(g[1], x + w), min(g[2], y), max(g[3], y + h)
            g[4].append(i)
        else:
            glyphs.append([x, x + w, y, y + h, [i]])
    out = []
    for x1, x2, y1, y2, ids in glyphs:
        if (y2 - y1) < min_height_frac * tallest:
            continue
        m = np.isin(labels, ids).astype(np.uint8) * 255
        out.append(Glyph(x1, x2, y1, y2, m))
    return out


@dataclass(frozen=True)
class Reading:
    value: int | None
    text: str
    confidence: float          # en zayif rakamin benzerligi (0..1)

    @property
    def ok(self) -> bool:
        return self.value is not None


class DigitReader:
    def __init__(self, samples: dict[str, list[np.ndarray]], min_score: float = 0.6) -> None:
        if not samples:
            raise ValueError("rakam ornegi yok (assets/digits)")
        self.labels: list[str] = []
        vecs = []
        for label, glyphs in sorted(samples.items()):
            for g in glyphs:
                self.labels.append(label)
                vecs.append(self._vec(g))
        self._mat = np.stack(vecs)
        self.min_score = min_score

    @staticmethod
    def _vec(glyph: np.ndarray) -> np.ndarray:
        v = glyph.astype(np.float32).ravel()
        v -= v.mean()
        n = np.linalg.norm(v)
        return v / n if n > 0 else v

    @classmethod
    def load(cls, directory: Path, **kw) -> DigitReader:
        samples: dict[str, list[np.ndarray]] = {}
        for p in sorted(directory.glob("*/*.png")):
            img = imread(p)
            samples.setdefault(p.parent.name, []).append(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img)
        return cls(samples, **kw)

    def classify(self, glyph_mask: np.ndarray) -> tuple[str, float]:
        scores = self._mat @ self._vec(normalize_glyph(glyph_mask))
        i = int(np.argmax(scores))
        return self.labels[i], float(scores[i])

    def read(self, frame: np.ndarray, roi: Rect, color: Color = "pale", max_gap_frac: float = 1.2) -> Reading:
        """ROI icindeki ilk sayiyi okur (bosluklarla ayrilmis binlik gruplar dahil)."""
        x1, y1, x2, y2 = roi.to_px((frame.shape[1], frame.shape[0]))
        glyphs = segment(text_mask(frame[y1:y2, x1:x2], color))
        text, worst = "", 1.0
        prev: Glyph | None = None
        for g in glyphs:
            if prev is not None and text and g.x1 - prev.x2 > max_gap_frac * prev.height:
                break  # sayi bitti (ikon ya da baska yazi basliyor)
            label, score = self.classify(g.mask)
            if score < self.min_score or not label.isdigit():
                if text:
                    break
                prev = g
                continue  # sayidan onceki gurultu
            text += label
            worst = min(worst, score)
            prev = g
        if not text:
            return Reading(None, "", 0.0)
        return Reading(int(text), text, worst)


def read_best(reader: DigitReader, frame: np.ndarray, roi: Rect, colors: tuple[Color, ...]) -> Reading:
    """Birden fazla renk maskesiyle okuyup en cok rakamli, sonra en guvenli sonucu secer."""
    readings = [reader.read(frame, roi, c) for c in colors]
    good = [r for r in readings if r.ok and r.confidence >= reader.min_score]
    pool = good or readings
    return max(pool, key=lambda r: (len(r.text), r.confidence))
