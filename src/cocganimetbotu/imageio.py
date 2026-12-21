"""Unicode yol guvenli goruntu okuma/yazma (cv2.imread Windows'ta ASCII disi yollarda basarisiz olur)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def imread(path: Path, alpha: bool = False) -> np.ndarray:
    """BGR goruntu; alpha=True ve dosyada alfa kanali varsa BGRA."""
    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_UNCHANGED if alpha else cv2.IMREAD_COLOR)
    if alpha and image is not None and image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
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
