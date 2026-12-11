"""Kirmizi sinir cizgisinden konuslandirma bolgesi tahmini (Faz 3)."""

import math
from pathlib import Path

import cv2
import numpy as np
import pytest

from cocganimetbotu.imageio import imread
from cocganimetbotu.perception.deploy_zone import CENTER_PX, DeployZone, iso_segments, thin_red_mask

F = Path(__file__).parent / "fixtures" / "zone"
A, B = 420.0, 420.0 * 0.73       # sentetik eskenar dortgen: yatay / dikey yari capi (izometrik egim 0.73)


def diamond_radius(angle: float) -> float:
    return 1.0 / (abs(math.cos(angle)) / A + abs(math.sin(angle)) / B)


@pytest.fixture(scope="module")
def synthetic():
    f = np.zeros((720, 1280, 3), np.uint8)
    f[:] = (60, 140, 90)                                   # cimen (BGR)
    cx, cy = CENTER_PX
    pts = np.array([(cx - A, cy), (cx, cy - B), (cx + A, cy), (cx, cy + B)], np.int32)
    cv2.polylines(f, [pts], True, (40, 40, 200), 1)       # ince kirmizi sinir
    cv2.rectangle(f, (600, 280), (680, 330), (30, 30, 210), -1)   # kalin kirmizi bina: cizgi sayilmamali
    return f


def test_thin_red_mask_keeps_lines_drops_blobs(synthetic):
    m = thin_red_mask(synthetic)
    assert m[290:320, 610:670].sum() == 0                 # dolu bina silindi
    assert m.sum() > 0
    segs = iso_segments(m)
    assert segs and all(0.6 <= abs((y2 - y1) / (x2 - x1)) <= 0.9 for x1, y1, x2, y2 in segs if x2 != x1)


def test_synthetic_diamond_radius(synthetic):
    z = DeployZone.from_frame(synthetic)
    assert z.coverage > 0.5
    for deg in (-150, -120, -60, -30, 150, 30):           # gorunen kenarlar (alt kose arayuz altinda)
        a = math.radians(deg)
        assert z.detected_at(a), deg
        assert abs(z.radius_at(a) - diamond_radius(a)) < 8, (deg, z.radius_at(a), diamond_radius(a))


def test_empty_frame_has_no_zone():
    z = DeployZone.from_frame(np.full((720, 1280, 3), (60, 140, 90), np.uint8))
    assert z.coverage == 0 and not z.detected_at(0.0)


# Gercek kesif karesi (PNG; JPEG cizgiyi bozar) ve ayni saldirida deneme dokunuslariyla bulunan ilk gecerli
# noktalar: (x, y, yaricap_px). Gercek sinir (r-24, r] araliginda.
TRUTH = [(0.6925, 0.185, 308), (0.1281, 0.4417, 476), (0.8719, 0.4417, 476), (0.7075, 0.7183, 332),
         (0.7625, 0.2783, 356)]


def test_real_scout_matches_probe_truth():
    z = DeployZone.from_frame(imread(F / "scout_png_1.png"))
    assert z.coverage > 0.35
    for x, y, r in TRUTH:
        a = math.atan2(y * 720 - CENTER_PX[1], x * 1280 - CENTER_PX[0])
        assert z.detected_at(a)
        assert -30 < z.radius_at(a) - r < 20, (x, y, r, z.radius_at(a))
