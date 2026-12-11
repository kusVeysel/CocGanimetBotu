import math
import random

import pytest

from cocganimetbotu.geometry import Rect, interpolate_path, jitter, path_length, to_norm, to_px


def test_to_px_and_back_stays_on_same_pixel():
    size = (1280, 720)
    for px in [(0, 0), (639, 359), (1279, 719), (100, 700)]:
        assert to_px(to_norm(px, size), size) == px


def test_to_px_clamps_out_of_range():
    assert to_px((1.0, 1.0), (1280, 720)) == (1279, 719)
    assert to_px((-0.2, 1.7), (1280, 720)) == (0, 719)


def test_rect_validation_and_helpers():
    r = Rect(0.1, 0.2, 0.3, 0.6)
    assert r.contains((0.2, 0.4))
    assert not r.contains((0.31, 0.4))
    assert r.center == pytest.approx((0.2, 0.4))
    with pytest.raises(ValueError):
        Rect(0.5, 0.2, 0.4, 0.6)
    with pytest.raises(ValueError):
        Rect.from_list([0.1, 0.2, 0.3])


def test_rect_px_roundtrip():
    size = (1280, 720)
    r = Rect.from_px(100, 50, 199, 149, size)
    assert r.to_px(size) == (100, 50, 200, 150)


def test_rect_from_px_accepts_reversed_corners():
    size = (1280, 720)
    assert Rect.from_px(199, 149, 100, 50, size) == Rect.from_px(100, 50, 199, 149, size)


def test_rect_expand_clamps():
    r = Rect(0.01, 0.01, 0.99, 0.99).expand(0.05)
    assert r.to_list() == [0.0, 0.0, 1.0, 1.0]


def test_jitter_stays_within_radius():
    rng = random.Random(1)
    for _ in range(500):
        x, y = jitter((0.5, 0.5), 0.01, rng)
        assert math.dist((x, y), (0.5, 0.5)) <= 0.01 + 1e-12


def test_jitter_zero_radius_is_identity():
    assert jitter((0.3, 0.4), 0.0) == (0.3, 0.4)


def test_interpolate_path_respects_step_and_endpoints():
    pts = [(0.0, 0.0), (0.1, 0.0), (0.1, 0.05)]
    out = interpolate_path(pts, 0.01)
    assert out[0] == pts[0] and out[-1] == pytest.approx(pts[-1])
    assert all(math.dist(a, b) <= 0.01 + 1e-12 for a, b in zip(out, out[1:]))
    assert path_length(out) == pytest.approx(path_length(pts))
