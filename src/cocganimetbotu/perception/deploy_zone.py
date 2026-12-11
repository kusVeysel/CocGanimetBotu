"""Birakma siniri: oyunun kesif/savas ekraninda cizdigi ince kirmizi cizgiden.

Oyun, birlik birakilamayan bolgenin (binalarin cevresi) dis sinirini ince (1-2 px), kirmizimsi bir cizgiyle
gosterir. Cizgi izometrik eksenlere paralel duz parcalardan olusur (|egim| ~0.73).

    1. Ince kirmizi maske: R-G belirgin, mavi dusuk; kalin bloblar (altin binalar) cikarilir.
    2. Izometrik egimli Hough parcalari: kisa gurultu ve egimsiz kenarlar elenir.
    3. Merkezden her yone isin: en distaki parca kesisimi = o yondeki sinir yaricapi R(aci).
    4. Bosluklar komsu acilardan doldurulur, tekil sicramalar medyanla bastirilir.

Kayipsiz kare gerekir: JPEG'in renk alt ornekleme ince cizgiyi bozar. Sonuc bir tahmindir; konuslandirici
birakmayi yine sayac degisimiyle dogrular.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

REF = (1280, 720)
CENTER_PX = (640.0, 318.0)
# Kirmizi cizgi aranmayacak arayuz bolgeleri (px, 1280x720): birlik cubugu, ganimet paneli, kaynaklar, dugmeler.
UI_MASK_RECTS = ((0, 576, 1280, 720), (0, 0, 350, 210), (980, 0, 1280, 165), (500, 0, 790, 78),
                 (0, 496, 620, 576), (1040, 446, 1280, 576))
ISO_SLOPE = (0.6, 0.9)


def thin_red_mask(frame: np.ndarray, d_min: int = 30, b_max: int = 110) -> np.ndarray:
    b, g, r = (frame[..., i].astype(np.int16) for i in range(3))
    m = (((r - g) > d_min) & (b < b_max) & (r > 110)).astype(np.uint8)
    dense = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    thin = m & (1 - cv2.dilate(dense, np.ones((3, 3), np.uint8)))
    h, w = thin.shape
    sx, sy = w / REF[0], h / REF[1]
    for x1, y1, x2, y2 in UI_MASK_RECTS:
        thin[int(y1 * sy):int(y2 * sy), int(x1 * sx):int(x2 * sx)] = 0
    return thin.astype(bool)


def iso_segments(mask: np.ndarray, min_len: int = 25, max_gap: int = 6) -> list[tuple[int, int, int, int]]:
    lines = cv2.HoughLinesP(mask.astype(np.uint8) * 255, 1, np.pi / 360, threshold=16,
                            minLineLength=min_len, maxLineGap=max_gap)
    out: list[tuple[int, int, int, int]] = []
    if lines is None:
        return out
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        if x1 == x2:
            continue
        if ISO_SLOPE[0] <= abs((y2 - y1) / (x2 - x1)) <= ISO_SLOPE[1]:
            out.append((int(x1), int(y1), int(x2), int(y2)))
    return out


@dataclass
class DeployZone:
    """Merkezden her yon icin tahmini sinir yaricapi (px, 1280x720 olceginde)."""

    angles: np.ndarray          # radyan, artan
    radii: np.ndarray           # px; doldurulmus ve yumusatilmis
    detected: np.ndarray        # bool: bu yonde cizgi gercekten goruldu mu
    segments: list[tuple[int, int, int, int]]

    @property
    def coverage(self) -> float:
        return float(self.detected.mean()) if len(self.detected) else 0.0

    def radius_at(self, angle: float) -> float:
        a = angle % (2 * math.pi)
        return float(np.interp(a, self.angles, self.radii, period=2 * math.pi))

    def detected_at(self, angle: float, tol_bins: int = 1) -> bool:
        """Bu yonde (+-tol_bins) cizgi gercekten goruldu mu? Doldurulan yonlerin tahmini guvenilmez."""
        n = len(self.angles)
        k = int(round((angle % (2 * math.pi)) / (2 * math.pi) * n)) % n
        return bool(self.detected[[(k + d) % n for d in range(-tol_bins, tol_bins + 1)]].any())

    @classmethod
    def from_frame(cls, frame: np.ndarray, n_angles: int = 180, r_min: float = 60, r_max: float = 760) -> DeployZone:
        h, w = frame.shape[:2]
        if (w, h) != REF:
            frame = cv2.resize(frame, REF, interpolation=cv2.INTER_AREA)
        segs = iso_segments(thin_red_mask(frame))
        canvas = np.zeros((REF[1], REF[0]), np.uint8)
        for x1, y1, x2, y2 in segs:
            cv2.line(canvas, (x1, y1), (x2, y2), 255, 3)
        angles = np.linspace(0, 2 * math.pi, n_angles, endpoint=False)
        rs = np.arange(r_min, r_max, 1.0)
        raw = np.full(n_angles, np.nan)
        for k, a in enumerate(angles):
            xs = np.round(CENTER_PX[0] + math.cos(a) * rs).astype(int)
            ys = np.round(CENTER_PX[1] + math.sin(a) * rs).astype(int)
            inside = (xs >= 0) & (xs < REF[0]) & (ys >= 0) & (ys < REF[1])
            hit = np.zeros_like(inside)
            hit[inside] = canvas[ys[inside], xs[inside]] > 0
            if hit.any():
                raw[k] = rs[np.nonzero(hit)[0][-1]]
        raw = _drop_inward_outliers(raw, window=max(3, n_angles // 36), frac=0.85)
        detected = ~np.isnan(raw)
        radii = _fill_circular(raw)
        radii = _circular_median(radii, 5)
        return cls(angles, radii, detected, segs)


    def restricted(self, min_radius) -> DeployZone:
        """min_radius(aci)'dan icerde gorulen cizgileri gorulmemis sayar ve tahmini yeniden doldurur.

        Us icindeki kirmizimsi/turuncu surlar (yuksek seviye surlar, kis temasi) izometrik ve incedir; cizgi
        sanilabiliyor. Gercek sinir neredeyse hep kaba eskenar dortgenin disindadir."""
        lim = np.array([min_radius(float(a)) for a in self.angles])
        det = self.detected & (self.radii >= lim)
        if int(det.sum()) == int(self.detected.sum()):
            return self
        raw = np.where(det, self.radii, np.nan)
        return DeployZone(self.angles, _circular_median(_fill_circular(raw), 5), det, self.segments)


def _fill_circular(v: np.ndarray) -> np.ndarray:
    ok = ~np.isnan(v)
    if not ok.any():
        return np.full_like(v, np.nan)
    idx = np.arange(len(v))
    return np.interp(idx, idx[ok], v[ok], period=len(v))


def _circular_median(v: np.ndarray, k: int) -> np.ndarray:
    if np.isnan(v).all():
        return v
    pad = k // 2
    ext = np.concatenate([v[-pad:], v, v[:pad]])
    return np.array([np.median(ext[i:i + k]) for i in range(len(v))])


def _drop_inward_outliers(v: np.ndarray, window: int, frac: float) -> np.ndarray:
    """Dis cizgi kacirilinca en distaki isabet bir duvar kenari olur: komsu acilarin en buyuk degerinin
    `frac` katindan kisa kalan olcumler atilir (tahmin disa yanli olsun; ice hata yasak bolgeye dokunmak demek)."""
    if np.isnan(v).all():
        return v
    filled = np.where(np.isnan(v), -np.inf, v)
    ext = np.concatenate([filled[-window:], filled, filled[:window]])
    env = np.array([ext[i:i + 2 * window + 1].max() for i in range(len(v))])
    out = v.copy()
    out[v < frac * env] = np.nan
    return out
