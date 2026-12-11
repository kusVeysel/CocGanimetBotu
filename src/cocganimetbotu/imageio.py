"""Unicode yol guvenli goruntu okuma/yazma (cv2.imread Windows'ta ASCII disi yollarda basarisiz olur)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def imread(path: Path) -> np.ndarray:
    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"goruntu okunamadi: {path}")
    return image


def imwrite(path: Path, image: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(path.suffix or ".png", image)
    if not ok:
        raise ValueError(f"goruntu kodlanamadi: {path}")
    buf.tofile(str(path))
    return path
