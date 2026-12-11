"""Rakam okuma (OCR): gercek ekran goruntulerinde kesif ganimeti, kendi kaynaklar, sonuc ekrani."""

from pathlib import Path

import pytest

from cocganimetbotu.imageio import imread
from cocganimetbotu.perception.digits import DigitReader
from cocganimetbotu.perception.hud import read_own_resources, read_result_loot, read_scout_loot

ROOT = Path(__file__).parent.parent
F = Path(__file__).parent / "fixtures" / "screens"


@pytest.fixture(scope="module")
def reader() -> DigitReader:
    return DigitReader.load(ROOT / "assets" / "digits")


SCOUT = {
    # etkinlik (hepsi sari)
    "scouting/scout_22s.jpg": (378962, 468414, 3896),
    "scouting/scout_dead_base.jpg": (1117978, 1032190, 9648),
    "scouting/scout_piggy.jpg": (950846, 576184, 3790),
    # normal (altin sarimsi, iksir pembemsi, kara iksir gri)
    "scouting/scout_pale_1.jpg": (983955, 925130, 10945),
    "scouting/scout_pale_2.jpg": (600508, 1175781, 6077),
    # savas sirasinda kalan ganimet ayni yerde
    "battle/battle_deploying.jpg": (762260, 724798, 8872),
    "battle/battle_surrender.jpg": (140, 46, 134),
}

OWN = {
    "scouting/scout_dead_base.jpg": (1565346, 2659150, 30262),
    "home/after_attack.jpg": (2683296, 3691330, 39882),
    "home/home_nav.jpg": (1542376, 2637136, 54944),
    "home/boost_timer.jpg": (1542376, 2637136, 29944),
}


@pytest.mark.parametrize("name,expected", SCOUT.items())
def test_scout_loot(reader, name, expected):
    loot = read_scout_loot(reader, imread(F / name))
    assert (loot.gold, loot.elixir, loot.dark) == expected
    assert loot.confidence >= 0.75


@pytest.mark.parametrize("name,expected", OWN.items())
def test_own_resources(reader, name, expected):
    loot = read_own_resources(reader, imread(F / name))
    assert (loot.gold, loot.elixir, loot.dark) == expected


def test_result_loot(reader):
    loot = read_result_loot(reader, imread(F / "battle_result/defeat_loot_1.jpg"))
    assert (loot.gold, loot.elixir, loot.dark) == (1117950, 1032180, 9620)


def test_non_loot_screen_is_incomplete(reader):
    loot = read_scout_loot(reader, imread(F / "home/home_nav.jpg"))
    assert not loot.complete or loot.confidence < 0.75
