from pathlib import Path

import cv2
import numpy as np
import pytest

from cocganimetbotu.geometry import Rect
from cocganimetbotu.model.ui_registry import UiRegistry, save_template
from cocganimetbotu.perception.templates import TemplateMatcher


def _noise(w: int, h: int, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 255, (h // 8, w // 8, 3), dtype=np.uint8)
    return cv2.resize(img, (w, h), interpolation=cv2.INTER_LINEAR)


def _registry(tmp_path: Path, frame: np.ndarray, rect: Rect, name: str = "test.button") -> TemplateMatcher:
    reg = tmp_path / "ui.yaml"
    save_template(name=name, frame=frame, rect=rect, project_root=tmp_path,
                  templates_dir=tmp_path / "tpl", registry_path=reg, roi_margin=0.05)
    return TemplateMatcher.load(reg, tmp_path, (1280, 720))


def test_finds_template_at_its_place(tmp_path):
    frame = _noise(1280, 720)
    rect = Rect.from_px(100, 600, 199, 679, (1280, 720))
    m = _registry(tmp_path, frame, rect)
    match = m.score(frame, "test.button")
    assert match.ok and match.score > 0.99
    assert match.rect.to_px((1280, 720)) == rect.to_px((1280, 720))
    assert m.find(frame, "test.button") is not None


def _home_frames():
    from cocganimetbotu.imageio import imread

    root = Path(__file__).parents[1]
    m = TemplateMatcher.load(root / "data/ui_registry.yaml", root, (1280, 720))
    return m, [(f.name, imread(f)) for f in sorted((root / "tests/fixtures/screens/home").glob("*.jpg"))]


def _badge(frame):
    """Profil dugmesinin sag ust kosesine kirmizi bildirim rozeti ("1") cizer (2026-12-22 gecesi canli goruldu)."""
    f = frame.copy()
    cv2.rectangle(f, (90, 32), (117, 58), (40, 40, 220), -1)
    cv2.putText(f, "1", (98, 53), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return f


def _at_profile(match):
    x, y = match.center
    return abs(x * 1280 - 69) <= 3 and abs(y * 720 - 80) <= 3


def test_masked_profile_button_found_on_every_account():
    """Cerceve sablonu: icindeki belediye binasi hesaba gore degisir; maskeli sablon yalnizca cerceveye bakar,
    bildirim rozetinin ciktigi kose de maskeli."""
    m, frames = _home_frames()
    assert m._mask("home.profile_button") is not None
    for name, frame in frames:
        for f in (frame, _badge(frame)):
            match = m.find(f, "home.profile_button")
            assert match is not None and _at_profile(match), name


def test_each_village_matches_one_profile_template_even_with_badge():
    """Her koy, kendi belediye binasinin sablonuyla bulunur (yildiz ve rozet kosesi maskeli); rozet puani dusurmez."""
    m, frames = _home_frames()
    names = ("home.profile_button_a", "home.profile_button_b", "home.profile_button_c")
    for name, frame in frames:
        for f in (frame, _badge(frame)):
            best = max((m.score(f, n) for n in names), key=lambda x: x.score)
            assert best.ok and best.score > 0.95 and _at_profile(best), (name, best.score)


def test_finds_shifted_template_inside_roi_but_not_outside(tmp_path):
    frame = _noise(1280, 720)
    rect = Rect.from_px(400, 300, 479, 359, (1280, 720))
    m = _registry(tmp_path, frame, rect)
    patch = frame[300:360, 400:480].copy()

    shifted = _noise(1280, 720, seed=2)
    shifted[310:370, 420:500] = patch            # arama bolgesi icinde (+20, +10)
    match = m.score(shifted, "test.button")
    assert match.ok
    assert match.rect.to_px((1280, 720))[:2] == (420, 310)

    far = _noise(1280, 720, seed=3)
    far[20:80, 1000:1080] = patch                 # arama bolgesinin cok disinda
    assert m.find(far, "test.button") is None


def test_template_from_other_resolution_is_rescaled(tmp_path):
    big = _noise(2560, 1440)
    m = _registry(tmp_path, big, Rect.from_px(200, 1200, 399, 1359, (2560, 1440)))
    small = cv2.resize(big, (1280, 720), interpolation=cv2.INTER_AREA)
    assert m.score(small, "test.button").score > 0.95


def test_flat_region_gives_zero_not_nan(tmp_path):
    frame = _noise(1280, 720)
    m = _registry(tmp_path, frame, Rect.from_px(100, 100, 159, 159, (1280, 720)))
    flat = np.zeros((720, 1280, 3), np.uint8)
    match = m.score(flat, "test.button")
    assert match.score == 0.0 and not match.ok


def test_wrong_frame_size_and_unknown_name(tmp_path):
    frame = _noise(1280, 720)
    m = _registry(tmp_path, frame, Rect.from_px(100, 100, 159, 159, (1280, 720)))
    with pytest.raises(ValueError):
        m.score(np.zeros((360, 640, 3), np.uint8), "test.button")
    with pytest.raises(KeyError):
        m.score(frame, "yok.boyle")


def test_roi_smaller_than_template_is_widened(tmp_path):
    frame = _noise(1280, 720)
    m = _registry(tmp_path, frame, Rect.from_px(1200, 650, 1279, 719, (1280, 720)))
    reg = m.registry
    reg.templates["test.button"].roi = (0.97, 0.97, 1.0, 1.0)  # sablondan kucuk, kenarda
    assert TemplateMatcher(reg, tmp_path, (1280, 720)).score(frame, "test.button").score > 0.99


def test_registry_roundtrip_keeps_threshold(tmp_path):
    frame = _noise(1280, 720)
    _registry(tmp_path, frame, Rect.from_px(10, 10, 59, 59, (1280, 720)))
    reg = UiRegistry.load(tmp_path / "ui.yaml")
    reg.templates["test.button"].threshold = 0.7
    reg.save(tmp_path / "ui.yaml")
    assert TemplateMatcher.load(tmp_path / "ui.yaml", tmp_path, (1280, 720)).entry("test.button").threshold == 0.7


def test_pulsing_thumb_found_at_other_scales():
    """Odul secimindeki basparmak buyuyup kuculuyor (canli skor 0.85'e dustu): birkac olcekte aranir."""
    from cocganimetbotu.imageio import imread

    root = Path(__file__).parents[1]
    m = TemplateMatcher.load(root / "data/ui_registry.yaml", root, (1280, 720))
    frame = imread(root / "tests/fixtures/screens/reward_choice/choice_1.jpg")
    assert len(m.find_all(frame, "reward.recommended")) == 1
    for k in (0.93, 1.07):
        f = frame.copy()
        y1, y2, x1, x2 = 170, 270, 400, 510                      # basparmagin cevresi
        patch = cv2.resize(frame[y1:y2, x1:x2], None, fx=k, fy=k, interpolation=cv2.INTER_LINEAR)
        ph, pw = patch.shape[:2]
        cy, cx = (y1 + y2) // 2 - ph // 2, (x1 + x2) // 2 - pw // 2
        f[cy:cy + ph, cx:cx + pw] = patch
        tpl = m._template("reward.recommended")
        single = float(cv2.matchTemplate(f, tpl, cv2.TM_CCOEFF_NORMED).max())
        found = m.find_all(f, "reward.recommended")
        assert single < 0.85 and len(found) == 1 and found[0].ok, (k, single)   # tek olcekte kacardi
