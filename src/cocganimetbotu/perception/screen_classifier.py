"""Ekran siniflandirici: hangi ekranda oldugumuzu cipa sablonlariyla bulur."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from cocganimetbotu.model.screens import Screen, ScreenDefs
from cocganimetbotu.perception.templates import Match, TemplateMatcher


@dataclass(frozen=True)
class Classification:
    screen: Screen
    matches: dict[str, Match] = field(default_factory=dict)
    candidates: tuple[Screen, ...] = ()

    def score(self, anchor: str) -> float:
        m = self.matches.get(anchor)
        return m.score if m else 0.0

    def describe(self) -> str:
        parts = [f"{n}={m.score:.2f}{'*' if m.ok else ''}" for n, m in sorted(self.matches.items())]
        return f"{self.screen.value} [{', '.join(parts)}]"


class ScreenClassifier:
    def __init__(self, matcher: TemplateMatcher, defs: ScreenDefs) -> None:
        missing = defs.anchors() - set(matcher.names())
        if missing:
            raise KeyError(f"screens.yaml'daki cipalar kayit defterinde yok: {sorted(missing)}")
        self.matcher = matcher
        self.defs = defs

    def classify(self, frame: np.ndarray) -> Classification:
        matches = {name: self.matcher.score(frame, name) for name in sorted(self.defs.anchors())}

        def ok(name: str) -> bool:
            return matches[name].ok

        candidates = []
        for screen, rule in self.defs.screens.items():
            if not all(ok(a) for a in rule.all_of):
                continue
            if rule.any_of and not any(ok(a) for a in rule.any_of):
                continue
            if any(ok(a) for a in rule.none_of):
                continue
            mean = float(np.mean([matches[a].score for a in rule.all_of + rule.any_of]))
            candidates.append((rule.priority, mean, screen))
        candidates.sort(reverse=True)
        best = candidates[0][2] if candidates else Screen.UNKNOWN
        return Classification(best, matches, tuple(c[2] for c in candidates))
