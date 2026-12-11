"""Ekrandaki sayilarin yerleri (1280x720 referansinda olculup normalize edildi) ve okuyuculari."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from cocganimetbotu.geometry import Rect
from cocganimetbotu.perception.digits import Color, DigitReader, Reading, read_best

REF = (1280, 720)


def _r(x1: int, y1: int, x2: int, y2: int) -> Rect:
    return Rect.from_px(x1, y1, x2 - 1, y2 - 1, REF)


# Kesif ve savas ekraninin sol ustu: "Mevcut ganimet" (sola dayali). Renk duruma gore degisir:
# etkinlikte hepsi sari, normalde altin sarimsi, iksir pembemsi, kara iksir acik gri.
SCOUT_LOOT: dict[str, Rect] = {
    "gold": _r(62, 89, 330, 118),
    "elixir": _r(62, 129, 330, 158),
    "dark": _r(62, 169, 330, 198),
}
# Koy, kesif ve savas ekraninin sag ustu: kendi kaynaklarimiz (beyaz rakamlar, saga dayali).
OWN_RESOURCES: dict[str, Rect] = {
    "gold": _r(1000, 24, 1228, 54),
    "elixir": _r(1000, 72, 1228, 102),
    "dark": _r(1060, 121, 1228, 151),
}

# Savas sonu ekrani: "Kazancin" satirlari (sari rakamlar, ikonun soluna dayali).
RESULT_LOOT: dict[str, Rect] = {
    "gold": _r(430, 312, 675, 344),
    "elixir": _r(430, 364, 675, 394),
    "dark": _r(430, 412, 675, 442),
}


@dataclass(frozen=True)
class Loot:
    gold: int | None
    elixir: int | None
    dark: int | None
    confidence: float

    @property
    def complete(self) -> bool:
        return None not in (self.gold, self.elixir, self.dark)

    @property
    def gold_elixir(self) -> int:
        return (self.gold or 0) + (self.elixir or 0)

    def as_dict(self) -> dict:
        return {"gold": self.gold, "elixir": self.elixir, "dark": self.dark, "confidence": round(self.confidence, 3)}


LOOT_COLORS: tuple[Color, ...] = ("yellow", "pale")


def _read_set(reader: DigitReader, frame: np.ndarray, rois: dict[str, Rect], colors: tuple[Color, ...]) -> Loot:
    readings: dict[str, Reading] = {k: read_best(reader, frame, r, colors) for k, r in rois.items()}
    conf = min(r.confidence for r in readings.values())
    return Loot(readings["gold"].value, readings["elixir"].value, readings["dark"].value, conf)


def read_scout_loot(reader: DigitReader, frame: np.ndarray) -> Loot:
    return _read_set(reader, frame, SCOUT_LOOT, LOOT_COLORS)


def read_own_resources(reader: DigitReader, frame: np.ndarray) -> Loot:
    return _read_set(reader, frame, OWN_RESOURCES, ("white",))


def read_result_loot(reader: DigitReader, frame: np.ndarray) -> Loot:
    return _read_set(reader, frame, RESULT_LOOT, LOOT_COLORS)
