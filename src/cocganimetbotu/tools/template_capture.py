"""Etkilesimli sablon kirpma: karede bir dikdortgen secilir, sablon ve arama
bolgesi UI kayit defterine yazilir."""

from __future__ import annotations

from typing import Callable

import cv2
import numpy as np

from cocganimetbotu.geometry import Rect, Size
from cocganimetbotu.model.ui_registry import TemplateEntry

WINDOW = "CocGanimetBotu - sablon kirpma"
HELP = "surukle: sec | s/Enter: kaydet | f/bosluk: yeni kare | r: sifirla | q: cik"


def _text(img: np.ndarray, text: str, y: int) -> None:
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)


def run_template_capture(
    get_frame: Callable[[], np.ndarray],
    name: str,
    save: Callable[[np.ndarray, Rect], TemplateEntry],
) -> TemplateEntry | None:
    frame = get_frame()
    size: Size = (frame.shape[1], frame.shape[0])
    sel: dict[str, tuple[int, int] | None] = {"a": None, "b": None}
    dragging = {"on": False}

    def on_mouse(event, x, y, _flags, _param):
        if event == cv2.EVENT_LBUTTONDOWN:
            sel["a"], sel["b"], dragging["on"] = (x, y), (x, y), True
        elif event == cv2.EVENT_MOUSEMOVE and dragging["on"]:
            sel["b"] = (x, y)
        elif event == cv2.EVENT_LBUTTONUP and dragging["on"]:
            sel["b"], dragging["on"] = (x, y), False

    cv2.namedWindow(WINDOW, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(WINDOW, on_mouse)
    status = ""
    saved: TemplateEntry | None = None
    try:
        while saved is None:
            view = frame.copy()
            rect = None
            if sel["a"] and sel["b"] and abs(sel["a"][0] - sel["b"][0]) > 2 and abs(sel["a"][1] - sel["b"][1]) > 2:
                rect = Rect.from_px(*sel["a"], *sel["b"], size)
                x1, y1, x2, y2 = rect.to_px(size)
                cv2.rectangle(view, (x1, y1), (x2 - 1, y2 - 1), (0, 255, 255), 1)
                _text(view, f"{name}: {x2 - x1}x{y2 - y1} px", 24)
            else:
                _text(view, f"'{name}' icin bir bolge secin", 24)
            _text(view, HELP, size[1] - 14)
            if status:
                _text(view, status, 50)
            cv2.imshow(WINDOW, view)

            key = cv2.waitKey(30) & 0xFF
            if key in (ord("q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
            if key == ord("r"):
                sel["a"] = sel["b"] = None
            elif key in (ord("f"), ord(" ")):
                frame = get_frame()
                status = "yeni kare alindi"
            elif key in (ord("s"), 13):
                if rect is None:
                    status = "once bir bolge secin"
                else:
                    try:
                        saved = save(frame, rect)
                    except ValueError as e:
                        status = f"hata: {e}"
    finally:
        cv2.destroyWindow(WINDOW)
    return saved
