"""Gercek oyun ekran goruntuleriyle siniflandirici testi.

tests/fixtures/screens/<ekran>/*.jpg : klasor adi beklenen ekrandir.
Yeni bir ekran goruntusu yanlis siniflandirilirsa buraya eklenir ve cipalar/kurallar duzeltilir.
"""

from pathlib import Path

import numpy as np
import pytest

from cocganimetbotu.config import PROJECT_ROOT
from cocganimetbotu.geometry import Rect
from cocganimetbotu.imageio import imread
from cocganimetbotu.model.screens import Screen, ScreenDefs, ScreenRule
from cocganimetbotu.perception.screen_classifier import ScreenClassifier
from cocganimetbotu.perception.templates import Match, TemplateMatcher

FIXTURES = Path(__file__).parent / "fixtures" / "screens"
CASES = sorted(FIXTURES.glob("*/*.jpg"))


@pytest.fixture(scope="module")
def classifier() -> ScreenClassifier:
    matcher = TemplateMatcher.load(PROJECT_ROOT / "data/ui_registry.yaml", PROJECT_ROOT, (1280, 720))
    return ScreenClassifier(matcher, ScreenDefs.load(PROJECT_ROOT / "data/screens.yaml"))


def test_every_screen_has_fixtures():
    have = {p.parent.name for p in CASES}
    assert {s.value for s in Screen} <= have


@pytest.mark.parametrize("path", CASES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_real_screenshots(classifier, path):
    result = classifier.classify(imread(path))
    assert result.screen.value == path.parent.name, result.describe()


MARGIN = 0.2


@pytest.mark.parametrize("path", CASES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_rule_margin(classifier, path):
    """Dogru kural rahatca saglanmali; araya girebilecek her yanlis kural da belirgin farkla dusmeli.

    Sinirda kalan bir karar (or. 0.86'ya karsi 0.85 esik) oyunun kucuk bir degisikliginde bozulur.
    """
    defs = classifier.defs
    expected = Screen(path.parent.name)
    result = classifier.classify(imread(path))
    thr = {n: classifier.matcher.entry(n).threshold for n in result.matches}

    if expected in defs.screens:
        rule = defs.screens[expected]
        for a in rule.all_of:
            assert result.score(a) >= thr[a] + 0.05, (a, result.score(a))
    own_priority = defs.screens[expected].priority if expected in defs.screens else -1
    for screen, rule in defs.screens.items():
        if screen == expected or rule.priority < own_priority:
            continue  # alttaki ekranlarin cipalari ustteki panelin arkasindan gorunebilir
        clearly_fails = any(result.score(a) < thr[a] - MARGIN for a in rule.all_of) or (
            bool(rule.any_of) and all(result.score(a) < thr[a] - MARGIN for a in rule.any_of)
        )
        assert clearly_fails, f"{screen.value} kurali {expected.value} ekraninda sinirda: {result.describe()}"


class _StubMatcher:
    """Skorlari elle verilen sahte eslestirici (kural mantigini izole test etmek icin)."""

    def __init__(self, scores: dict[str, float]) -> None:
        self.scores = scores

    def names(self) -> list[str]:
        return list(self.scores)

    def score(self, frame, name) -> Match:
        return Match(name, self.scores[name], Rect(0, 0, 0.1, 0.1), 0.8)


def _defs(**rules) -> ScreenDefs:
    return ScreenDefs(screens={Screen(k): ScreenRule(**v) for k, v in rules.items()})


def test_priority_wins_when_panels_overlap():
    defs = _defs(home={"all_of": ["a"]}, army_panel={"all_of": ["a", "x"], "priority": 20})
    c = ScreenClassifier(_StubMatcher({"a": 0.9, "x": 0.95}), defs)  # type: ignore[arg-type]
    r = c.classify(np.zeros((720, 1280, 3), np.uint8))
    assert r.screen == Screen.ARMY_PANEL and r.candidates == (Screen.ARMY_PANEL, Screen.HOME)


def test_any_of_and_none_of():
    defs = _defs(home={"all_of": ["a"], "none_of": ["n"]}, loading={"any_of": ["b", "c"]})
    frame = np.zeros((720, 1280, 3), np.uint8)
    assert ScreenClassifier(_StubMatcher({"a": 0.9, "n": 0.9, "b": 0.1, "c": 0.85}), defs).classify(frame).screen == Screen.LOADING  # type: ignore[arg-type]
    assert ScreenClassifier(_StubMatcher({"a": 0.9, "n": 0.1, "b": 0.1, "c": 0.1}), defs).classify(frame).screen == Screen.HOME  # type: ignore[arg-type]
    assert ScreenClassifier(_StubMatcher({"a": 0.1, "n": 0.1, "b": 0.1, "c": 0.1}), defs).classify(frame).screen == Screen.UNKNOWN  # type: ignore[arg-type]


def test_rule_validation():
    with pytest.raises(ValueError):
        ScreenRule()
    with pytest.raises(ValueError):
        _defs(unknown={"all_of": ["a"]})
    with pytest.raises(KeyError):
        ScreenClassifier(_StubMatcher({"a": 1.0}), _defs(home={"all_of": ["eksik"]}))  # type: ignore[arg-type]
