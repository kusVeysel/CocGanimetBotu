"""UI kayit defteri: sablonlar ve arama bolgeleri (`data/ui_registry.yaml`).

Oyun guncellemesinde duzenlenmesi gereken tek yer burasidir (README §6.3).
Sablon goruntuleri `assets/templates/<set>/<ad>.png` altinda tutulur.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from cocganimetbotu.geometry import Rect, Size
from cocganimetbotu.imageio import imwrite

NAME_RE = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")


class TemplateEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str                                   # proje kokune gore yol
    roi: tuple[float, float, float, float]      # normalize arama bolgesi
    threshold: float = Field(0.85, gt=0.0, le=1.0)
    source_resolution: tuple[int, int]
    # Boyutu degisebilen ogeler (or. acilirken buyuyen odul kartlari) icin birkac olcekte aranir; en iyisi alinir.
    scales: tuple[float, ...] = (1.0,)

    @field_validator("scales")
    @classmethod
    def _valid_scales(cls, v):
        if not v or any(not 0.5 <= s <= 2.0 for s in v):
            raise ValueError("scales: 0.5 ile 2.0 arasinda en az bir olcek olmali")
        return v

    @field_validator("roi")
    @classmethod
    def _valid_roi(cls, v):
        Rect.from_list(v)
        return v


class UiRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    templates: dict[str, TemplateEntry] = {}

    @classmethod
    def load(cls, path: Path) -> UiRegistry:
        if not path.exists():
            return cls()
        with path.open(encoding="utf-8") as f:
            return cls.model_validate(yaml.safe_load(f) or {})

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.model_dump(mode="json")
        data["templates"] = dict(sorted(data["templates"].items()))
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
        tmp.replace(path)


def save_template(
    *,
    name: str,
    frame: np.ndarray,
    rect: Rect,
    project_root: Path,
    templates_dir: Path,
    registry_path: Path,
    template_set: str = "default",
    roi_margin: float = 0.03,
    threshold: float = 0.85,
) -> TemplateEntry:
    """Kareden sablonu kirpar, PNG olarak yazar ve kayit defterine ekler/gunceller."""
    if not NAME_RE.match(name):
        raise ValueError(f"gecersiz sablon adi '{name}': kucuk harf, rakam, '_' ve '.' kullanin (or. home.attack_button)")
    if not re.match(r"^[a-z0-9_]+$", template_set):
        raise ValueError(f"gecersiz sablon seti adi: {template_set}")
    h, w = frame.shape[:2]
    size: Size = (w, h)
    x1, y1, x2, y2 = rect.to_px(size)
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        raise ValueError("bos secim")
    out = imwrite(templates_dir / template_set / f"{name}.png", crop)
    try:
        rel = out.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        rel = out.resolve().as_posix()
    entry = TemplateEntry(
        file=rel,
        roi=tuple(rect.expand(roi_margin).to_list()),  # type: ignore[arg-type]
        threshold=threshold,
        source_resolution=size,
    )
    registry = UiRegistry.load(registry_path)
    registry.templates[name] = entry
    registry.save(registry_path)
    return entry
