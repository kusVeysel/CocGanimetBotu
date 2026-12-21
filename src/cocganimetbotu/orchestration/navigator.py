"""Ekranlar arasi gezinme: kenar listesi uzerinde en kisa yolu bulur, her adimi dogrular."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Literal

from loguru import logger

from cocganimetbotu.model.screens import GAME_SCREENS, Screen
from cocganimetbotu.orchestration.context import BotContext, NavigationError, Observation
from cocganimetbotu.orchestration.recovery import Recovery


@dataclass(frozen=True)
class Edge:
    src: Screen
    dst: Screen
    kind: Literal["tap", "key"]
    arg: str           # cipa adi ya da tus adi


# Menu gezinme grafigi. Arama (Eslesme Bul) bilerek burada degil: altin harcar, yalnizca
# saldiri akisi (orchestration/attack.py) bilincli olarak baslatir.
EDGES: tuple[Edge, ...] = (
    Edge(Screen.HOME, Screen.ATTACK_MENU, "tap", "home.attack_button"),
    Edge(Screen.ATTACK_MENU, Screen.ARMY_PANEL, "tap", "attack.army_button"),
    Edge(Screen.ARMY_PANEL, Screen.ATTACK_MENU, "tap", "common.close_x"),
    Edge(Screen.ARMY_ATTACK, Screen.ATTACK_MENU, "tap", "common.close_x"),
    Edge(Screen.ATTACK_MENU, Screen.HOME, "key", "BACK"),
)

# Savas akisindaki ekranlar: buralardan menulere grafla degil, exit_battle ile cikilir.
BATTLE_FLOW = frozenset({Screen.SCOUTING, Screen.BATTLE, Screen.SURRENDER_CONFIRM, Screen.BATTLE_RESULT})


class Navigator:
    def __init__(self, ctx: BotContext, recovery: Recovery | None = None, edges: tuple[Edge, ...] = EDGES) -> None:
        self.ctx = ctx
        self.recovery = recovery or Recovery(ctx)
        self.edges = edges

    def path(self, src: Screen, dst: Screen) -> list[Edge]:
        if src == dst:
            return []
        prev: dict[Screen, Edge] = {}
        queue = deque([src])
        while queue:
            cur = queue.popleft()
            for e in self.edges:
                if e.src == cur and e.dst not in prev and e.dst != src:
                    prev[e.dst] = e
                    if e.dst == dst:
                        out = [e]
                        while out[0].src != src:
                            out.insert(0, prev[out[0].src])
                        return out
                    queue.append(e.dst)
        raise NavigationError(f"{src.value} -> {dst.value} icin yol yok")

    def step(self, edge: Edge, obs: Observation) -> Observation | None:
        """Tek bir kenari uygular ve hedef ekrani bekler; olmazsa None."""
        logger.debug("gecis: {} -> {} ({} {})", edge.src.value, edge.dst.value, edge.kind, edge.arg)
        if edge.kind == "tap":
            self.ctx.tap_anchor(edge.arg, obs)
        else:
            self.ctx.press(edge.arg)
        return self.ctx.wait_for({edge.dst}, self.ctx.cfg.transition_timeout_s)

    def exit_battle(self, obs: Observation) -> Observation | None:
        """Kesif/savas/sonuc ekranindan koye doner. Birlik birakildiysa teslim olur (ganimet korunur)."""
        ctx, t = self.ctx, self.ctx.cfg.transition_timeout_s
        s = obs.screen
        if s == Screen.SCOUTING:
            ctx.tap_anchor("battle.end_button", obs)
            return ctx.wait_for({Screen.HOME, Screen.BATTLE_RESULT}, 15)
        if s == Screen.BATTLE and obs.cls.matches["battle.end_button"].ok:
            # Yildiz alindiysa "Teslim Ol" yerine "Savasi Bitir" gorunur ve "Savasi bitirelim mi?" onayi acar.
            ctx.tap_anchor("battle.end_button", obs)
            return ctx.wait_for({Screen.HOME, Screen.BATTLE_RESULT, Screen.SURRENDER_CONFIRM, Screen.REWARD_CHOICE}, t)
        if s == Screen.BATTLE:
            # Teslim Ol'dan sonra "Bir odul sec!" acilabilir (savas dongusu karta dokunur).
            ctx.tap_anchor("battle.surrender_button", obs)
            return ctx.wait_for({Screen.SURRENDER_CONFIRM, Screen.BATTLE_RESULT, Screen.REWARD_CHOICE}, t)
        if s == Screen.SURRENDER_CONFIRM:
            ctx.tap_anchor("dialog.ok_button", obs)
            return ctx.wait_for({Screen.BATTLE_RESULT}, t)
        if s == Screen.BATTLE_RESULT:
            ctx.tap_anchor("result.return_home", obs)
            return ctx.wait_for({Screen.HOME}, 20)
        return None

    def goto(self, target: Screen, max_steps: int = 10) -> Observation:
        if target not in GAME_SCREENS or target in BATTLE_FLOW:
            raise ValueError(f"{target.value} bir gezinme hedefi degil")
        failures = 0
        obs = self.ctx.observe()
        for _ in range(max_steps):
            if obs.screen == target:
                return obs
            if obs.screen not in GAME_SCREENS:
                obs = self.recovery.recover()
                continue
            if obs.screen in BATTLE_FLOW:
                try:
                    nxt = self.exit_battle(obs)
                except NavigationError as exc:
                    logger.warning("savastan cikis basarisiz: {}", exc)
                    nxt = None
                if nxt is None:
                    failures += 1
                    self.ctx.count("nav_failures")
                    if failures >= 3:
                        raise NavigationError(f"{obs.screen.value} ekranindan cikilamadi")
                    obs = self.ctx.observe()
                else:
                    obs = nxt
                continue
            edge = self.path(obs.screen, target)[0]
            try:
                nxt = self.step(edge, obs)
            except NavigationError as exc:
                logger.warning("gecis basarisiz: {}", exc)
                nxt = None
            if nxt is None:
                failures += 1
                self.ctx.count("nav_failures")
                if failures >= 3:
                    raise NavigationError(f"{target.value} ekranina ulasilamadi")
                obs = self.ctx.observe()
                continue
            obs = nxt
        raise NavigationError(f"{target.value} ekranina {max_steps} adimda ulasilamadi")
