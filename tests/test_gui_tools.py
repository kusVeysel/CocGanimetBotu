"""Etkilesimli araclarin dongulerini, OpenCV GUI cagrilarini taklit ederek test eder."""

import numpy as np

import cv2
from cocganimetbotu.geometry import Rect
from cocganimetbotu.model.ui_registry import UiRegistry, save_template
from cocganimetbotu.tools import template_capture


class FakeGui:
    """Her waitKey cagrisinda siradaki adimi uygular: ("mouse", olay, x, y) ya da ("key", tus)."""

    def __init__(self, monkeypatch, module, steps):
        self.steps = list(steps)
        self.callback = None
        self.shown = 0
        for name, fn in {
            "namedWindow": lambda *a, **k: None,
            "setMouseCallback": self._set_cb,
            "imshow": self._imshow,
            "waitKey": self._wait_key,
            "getWindowProperty": lambda *a: 1.0,
            "destroyWindow": lambda *a: None,
        }.items():
            monkeypatch.setattr(module.cv2, name, fn)

    def _set_cb(self, _win, cb):
        self.callback = cb

    def _imshow(self, _win, img):
        assert img.shape == (720, 1280, 3)
        self.shown += 1

    def _wait_key(self, _ms):
        while self.steps:
            step = self.steps.pop(0)
            if step[0] == "mouse":
                self.callback(step[1], step[2], step[3], 0, None)
                continue
            return ord(step[1]) if isinstance(step[1], str) else step[1]
        return ord("q")


def test_template_capture_drag_and_save(monkeypatch, tmp_path):
    frame = np.zeros((720, 1280, 3), np.uint8)
    frame[600:700, 20:140] = (0, 0, 255)
    steps = [
        ("mouse", cv2.EVENT_LBUTTONDOWN, 20, 600),
        ("mouse", cv2.EVENT_MOUSEMOVE, 80, 650),
        ("mouse", cv2.EVENT_LBUTTONUP, 139, 699),
        ("key", -1),  # bir dongu turu: secim islenir
        ("key", 13),  # Enter
    ]
    FakeGui(monkeypatch, template_capture, steps)

    def save(img, rect):
        return save_template(
            name="home.attack_button",
            frame=img,
            rect=rect,
            project_root=tmp_path,
            templates_dir=tmp_path / "t",
            registry_path=tmp_path / "r.yaml",
        )

    entry = template_capture.run_template_capture(lambda: frame, "home.attack_button", save)

    assert entry is not None
    assert Rect.from_list(entry.roi).contains((0.05, 0.9))
    png = cv2.imread(str(tmp_path / entry.file))
    assert png.shape == (100, 120, 3) and tuple(png[50, 60]) == (0, 0, 255)
    assert "home.attack_button" in UiRegistry.load(tmp_path / "r.yaml").templates


def test_template_capture_requires_selection(monkeypatch, tmp_path):
    FakeGui(monkeypatch, template_capture, [("key", "s"), ("key", "q")])
    called = []
    result = template_capture.run_template_capture(
        lambda: np.zeros((720, 1280, 3), np.uint8), "x", lambda f, r: called.append(r)
    )
    assert result is None and called == []
