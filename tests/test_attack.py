"""Faz 2 saldiri akisi ve FarmBot: gercek ekran goruntuleriyle sahte cihazda uctan uca.

Senaryo: koy -> savas menusu -> Eslesme Bul -> ordu paneli -> Saldir! -> bulutlar -> zayif us (Ileri)
-> bulutlar -> zengin us -> (sahte konuslandirma) -> savas -> Teslim Ol -> onay -> sonuc -> koy.
"""

from pathlib import Path

import pytest

from cocganimetbotu.brain.deploy import DeployReport
from cocganimetbotu.config import CONFIG_DIR, AttackConfig, load_config
from cocganimetbotu.device.fake_device import FakeDevice, Scenario
from cocganimetbotu.model.screens import Screen
from cocganimetbotu.orchestration import BotContext
from cocganimetbotu.orchestration.attack import AccountExhausted, AttackRunner, StopFarming
from cocganimetbotu.orchestration.farm import FarmBot, FarmState
from cocganimetbotu.orchestration.navigator import Navigator
from cocganimetbotu.imageio import imread
from cocganimetbotu.perception.digits import DigitReader

ROOT = Path(__file__).parent.parent
F = Path(__file__).parent / "fixtures" / "screens"

IMG = {
    "home": F / "home/after_search_return.jpg",
    "attack": F / "attack_menu/attack_1.jpg",
    "army_attack": F / "army_attack/pre_attack_1.jpg",
    "searching": F / "searching/clouds_text.jpg",
    "scout_low": F / "scouting/scout_22s.jpg",        # 378962 + 468414 < 1M
    "scout_rich": F / "scouting/scout_dead_base.jpg",  # 1117978 + 1032190
    "battle": F / "battle/battle_surrender.jpg",       # kalan ganimet 140/46/134
    "confirm": F / "surrender_confirm/surrender_1.jpg",
    "result": F / "battle_result/defeat_loot_1.jpg",   # 1117950 / 1032180 / 9620
    "home_after": F / "home/after_attack.jpg",
    "update": F / "play_update/play_update.jpg",
    "battle_star": F / "battle/battle_star_end_button.jpg",   # yildiz alindi: "Savasi Bitir"
    "end_confirm": F / "surrender_confirm/end_confirm_1.jpg",  # "Savasi bitirelim mi?"
    "shade": F / "unknown/notification_shade.jpg",
}


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.now += dt


@pytest.fixture(scope="module")
def cfg():
    return load_config(CONFIG_DIR / "default.yaml")   # config/local.yaml testleri etkilemesin


@pytest.fixture(scope="module")
def reader():
    return DigitReader.load(ROOT / "assets" / "digits")


@pytest.fixture(scope="module")
def rects(cfg):
    """Her cipanin kendi goruntusundeki gercek konumu (sahte cihazin dokunma bolgeleri)."""
    from cocganimetbotu.perception.templates import TemplateMatcher

    m = TemplateMatcher.load(ROOT / cfg.paths.ui_registry, ROOT, (1280, 720))
    where = {
        "home.attack_button": "home", "attack.find_match": "attack", "army.start_attack_button": "army_attack",
        "scout.next_button": "scout_low", "battle.end_button": "scout_low", "battle.surrender_button": "battle",
        "dialog.ok_button": "confirm", "result.return_home": "result",
    }
    out = {}
    for anchor, screen in where.items():
        match = m.find(imread(IMG[screen]), anchor)
        assert match.ok, (anchor, match.score)
        r = match.rect
        out[anchor] = [r.x1, r.y1, r.x2, r.y2]
    return out


def scenario(rects, start="home", **overrides) -> dict:
    t = lambda a, goto: {"rect": rects[a], "goto": goto}  # noqa: E731
    screens = {
        "home": {"image": str(IMG["home"]), "on_tap": [t("home.attack_button", "attack")]},
        "home_after": {"image": str(IMG["home_after"]), "on_tap": [t("home.attack_button", "attack")]},
        "attack": {"image": str(IMG["attack"]), "on_tap": [t("attack.find_match", "army_attack")],
                   "on_key": {"BACK": "home"}},
        "army_attack": {"image": str(IMG["army_attack"]), "on_tap": [t("army.start_attack_button", "searching1")]},
        "searching1": {"image": str(IMG["searching"]), "after": {"seconds": 1.5, "goto": "scout_low"}},
        "scout_low": {"image": str(IMG["scout_low"]),
                      "on_tap": [t("scout.next_button", "searching2"), t("battle.end_button", "home")]},
        "searching2": {"image": str(IMG["searching"]), "after": {"seconds": 1.5, "goto": "scout_rich"}},
        "scout_rich": {"image": str(IMG["scout_rich"]), "on_tap": [t("battle.end_button", "home")]},
        "battle": {"image": str(IMG["battle"]), "on_tap": [t("battle.surrender_button", "confirm")]},
        "confirm": {"image": str(IMG["confirm"]), "on_tap": [t("dialog.ok_button", "result")]},
        "result": {"image": str(IMG["result"]), "on_tap": [t("result.return_home", "home_after")]},
        "update": {"image": str(IMG["update"])},
        "shade": {"image": str(IMG["shade"])},
    }
    screens.update(overrides)
    return {"start": start, "screens": screens}


class FakeDeployer:
    """Konuslandirmayi taklit eder: kesiften savas ekranina gecer."""

    def __init__(self, dev: FakeDevice, deployed: int = 117, goblin_missing: bool = False) -> None:
        self.dev, self.deployed, self.goblin_missing = dev, deployed, goblin_missing

    def deploy(self) -> DeployReport:
        if self.goblin_missing:
            return DeployReport(goblin_missing=True)
        if self.deployed:
            self.dev._go("battle")
        return DeployReport(initial=117, empty=bool(self.deployed), taps=self.deployed, hits=self.deployed,
                            points=[(0.3, 0.18)] if self.deployed else [],
                            sides={"sol ust": self.deployed} if self.deployed else {})


def make(cfg, reader, rects, attack: AttackConfig | None = None, deployed: int = 117, goblin_missing=False, **kw):
    clock = FakeClock()
    dev = FakeDevice(Scenario.model_validate(scenario(rects, **kw)), clock=clock)
    ctx = BotContext.from_config(cfg, dev, clock=clock, sleep=clock.sleep)
    nav = Navigator(ctx)
    runner = AttackRunner(ctx, nav, reader, attack or cfg.attack, deployer_factory=lambda scout: FakeDeployer(dev, deployed, goblin_missing))
    return dev, ctx, nav, runner, clock


def tapped(dev: FakeDevice) -> list[str]:
    return [a.screen for a in dev.actions if a.kind == "tap"]


def test_attack_once_full_flow(cfg, reader, rects):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects)
    rec = runner.attack_once()
    assert rec.searches == 2                                   # zayif us gecildi
    assert rec.available["gold"] == 1117978
    assert rec.gained_result == {"gold": 1117950, "elixir": 1032180, "dark": 9620, "confidence": pytest.approx(1.0)}
    # koy kaynaklari: 1565346 -> 2683296
    assert rec.gained_resources == {"gold": 2683296 - 1565346, "elixir": 3691330 - 2659150, "dark": 39882 - 30262}
    assert rec.end_reason == "bekleme bitti"
    assert dev.current_screen == "home_after"
    assert tapped(dev) == ["home", "attack", "army_attack", "scout_low", "battle", "confirm", "result"]
    assert runner.stats.attacks == 1 and runner.stats.gold == 1117950


@pytest.mark.parametrize("seed", range(5))
def test_battle_ends_randomly_7_to_10_s_after_deploy(cfg, reader, rects, seed):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects)
    runner.rng.seed(seed)
    rec = runner.attack_once()
    assert rec.end_reason == "bekleme bitti"
    # FakeDeployer aninda biter: savas suresi = bekleme + teslim dokunuslari
    assert 7.0 <= rec.battle_seconds <= 10.0 + 1.5


def test_end_after_deploy_range_validated(cfg):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        cfg.attack.model_validate({**cfg.attack.model_dump(), "end_after_deploy_s": (6, 3)})
    assert cfg.attack.end_after_deploy_s == (7.0, 10.0)


def test_threshold_controls_next(cfg, reader, rects):
    low = cfg.attack.model_copy(update={"min_gold_elixir": 500_000})
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, attack=low, scout_low={
        "image": str(IMG["scout_low"]), "on_tap": [{"rect": rects["battle.end_button"], "goto": "home"}]})
    scout, searches = runner.find_target()
    assert searches == 1 and scout.loot.gold == 378962
    assert "scout_low" not in tapped(dev)                       # Ileri'ye basilmadi


def test_gold_reserve_stops(cfg, reader, rects):
    poor = cfg.attack.model_copy(update={"min_gold_reserve": 2_000_000})
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, attack=poor)
    with pytest.raises(StopFarming):
        runner.find_target()


def test_no_deploy_ends_without_surrender(cfg, reader, rects):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, deployed=0)
    rec = runner.attack_once()
    assert rec.end_reason == "konuslandirilamadi"
    assert "battle" not in tapped(dev) and "confirm" not in tapped(dev)   # teslim olunmadi, kalkan bozulmadi
    assert dev.current_screen == "home"
    assert runner.stats.attacks == 0 and runner.stats.history == []     # basarisiz saldiri sayilmaz


def test_missing_goblin_returns_home_and_exhausts_account(cfg, reader, rects):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, goblin_missing=True)
    with pytest.raises(AccountExhausted) as exc:
        runner.attack_once()
    assert exc.value.kind == "deploy" and "Sinsi Goblin" in str(exc.value)
    assert dev.current_screen == "home"                                 # koye donuldu
    assert "battle" not in tapped(dev) and "confirm" not in tapped(dev)   # teslim olunmadi
    assert runner.stats.attacks == 0


def test_repeated_no_deploy_stops_farming(cfg, reader, rects):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, deployed=0)
    runner.attack_once()
    runner.attack_once()
    with pytest.raises(StopFarming, match="goblin"):
        runner.attack_once()
    assert runner.stats.attacks == 0


def test_goto_home_from_battle_screens(cfg, reader, rects):
    for start, expected_taps in [("battle", ["battle", "confirm", "result"]), ("confirm", ["confirm", "result"]),
                                 ("result", ["result"]), ("scout_rich", ["scout_rich"])]:
        dev, ctx, nav, runner, clock = make(cfg, reader, rects, start=start)
        assert nav.goto(Screen.HOME).screen == Screen.HOME, start
        assert tapped(dev) == expected_taps, start


def test_farm_bot_runs_requested_attacks(cfg, reader, rects):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects)
    bot = FarmBot(ctx, reader, cfg.attack, max_attacks=2, runner=runner)
    res = bot.run()
    assert res.stop_reason == "2 saldırı tamamlandı"
    assert res.stats.attacks == 2 and res.errors == 0
    assert res.history == [FarmState.BOOT, FarmState.HOME, FarmState.ATTACK, FarmState.HOME,
                           FarmState.ATTACK, FarmState.HOME, FarmState.STOP]


def test_farm_bot_time_limit(cfg, reader, rects):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects)
    res = FarmBot(ctx, reader, cfg.attack, max_seconds=1, runner=runner).run()
    assert res.stats.attacks == 1 and res.stop_reason.startswith("süre doldu")


def test_farm_bot_stops_on_play_update(cfg, reader, rects):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, start="update")
    res = FarmBot(ctx, reader, cfg.attack, max_attacks=1, runner=runner).run()
    assert "guncelleme" in res.stop_reason and res.cooldowns == 0
    assert tapped(dev) == []


def test_farm_bot_cools_down_then_gives_up(cfg, reader, rects):
    # Ekran hep tanimsiz: BACK ve yeniden baslatma ise yaramaz -> soguma -> ... -> dur.
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, start="shade",
                                        shade={"image": str(IMG["shade"])})
    bot = FarmBot(ctx, reader, cfg.attack, max_attacks=1, runner=runner, cooldown_s=60, max_cooldowns=2)
    res = bot.run()
    assert res.cooldowns == 2 and "soguma" in res.stop_reason
    assert tapped(dev) == []
    assert dev.actions_of("stop_app")


def test_farm_bot_cooldown_recovers(cfg, reader, rects):
    # Ilk acilista takili ekran; soguma sonrasi oyun normal acilir ve saldiri yapilir.
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, start="shade")
    bot = FarmBot(ctx, reader, cfg.attack, max_attacks=1, runner=runner, cooldown_s=60)
    orig_stop = dev.stop_app

    def stop_then_fix():
        orig_stop()
        # 2 yeniden baslatma (kurtarma) + 1 soguma: bundan sonra oyun duzgun acilsin
        if len(dev.actions_of("stop_app")) == cfg.bot.max_app_restarts + 1:
            object.__setattr__(dev.scenario, "start", "home")

    dev.stop_app = stop_then_fix
    res = bot.run()
    assert res.cooldowns == 1
    assert res.stats.attacks == 1 and res.stop_reason == "1 saldırı tamamlandı"


def test_next_ignores_flicker_back_to_old_scout(cfg, reader, rects):
    # Canli gozlem: Ileri'den sonra kesif ekrani bir an tanimsiz, sonra yine kesif gorunup bulutlara gecer.
    dev, ctx, nav, runner, clock = make(
        cfg, reader, rects,
        scout_low={"image": str(IMG["scout_low"]), "on_tap": [{"rect": rects["scout.next_button"], "goto": "fade1"}]},
        fade1={"image": str(F / "unknown/clouds_plain.jpg"), "after": {"seconds": 0.1, "goto": "fade2"}},
        fade2={"image": str(IMG["scout_low"]), "after": {"seconds": 0.3, "goto": "searching2"}},
    )
    scout, searches = runner.find_target()
    assert searches == 2 and scout.loot.gold == 1117978
    assert tapped(dev) == ["home", "attack", "army_attack", "scout_low"]   # eski kareye tekrar Ileri basilmadi


def test_farm_bot_stops_when_storages_full(cfg, reader, rects):
    # Saldiri sonrasi koy kaynaklari degismiyor (after_search_return ~ kesifteki kaynaklar): depolar dolu.
    full_home = {"image": str(IMG["home"]), "on_tap": [{"rect": rects["home.attack_button"], "goto": "attack"}]}
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, home_after=full_home)
    res = FarmBot(ctx, reader, cfg.attack, max_attacks=5, runner=runner).run()
    assert res.stats.attacks == 2 and "depoları dolu" in res.stop_reason
    assert res.stats.history[-1].storage_full == ["gold", "elixir"]


def test_storage_not_full_when_loot_added(cfg, reader, rects):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects)
    rec = runner.attack_once()
    assert rec.storage_full == [] and runner.stats.full_streak == 0


def test_star_battle_ends_through_end_confirm(cfg, reader, rects):
    from cocganimetbotu.perception.templates import TemplateMatcher

    m = TemplateMatcher.load(ROOT / cfg.paths.ui_registry, ROOT, (1280, 720))
    end = m.find(imread(IMG["battle_star"]), "battle.end_button").rect
    ok = m.find(imread(IMG["end_confirm"]), "dialog.ok_button").rect
    dev, ctx, nav, runner, clock = make(
        cfg, reader, rects, start="battle_star",
        battle_star={"image": str(IMG["battle_star"]), "on_tap": [{"rect": [end.x1, end.y1, end.x2, end.y2], "goto": "end_confirm"}]},
        end_confirm={"image": str(IMG["end_confirm"]), "on_tap": [{"rect": [ok.x1, ok.y1, ok.x2, ok.y2], "goto": "result"}]},
    )
    assert nav.goto(Screen.HOME).screen == Screen.HOME
    assert tapped(dev) == ["battle_star", "end_confirm", "result"]


def test_random_edge_deploy_is_recorded(cfg, reader, rects):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects)
    rec = runner.attack_once()
    assert rec.deploy_sides == {"sol ust": 117} and rec.deploy_misses == 0


def test_implausible_own_drop_is_ignored():
    from cocganimetbotu.orchestration.attack import AttackRecord, AttackRunner

    rec = AttackRecord(started="x", gained_result={"gold": 360_000, "elixir": 600_000, "dark": 4000},
                       gained_resources={"gold": None, "elixir": 600_000, "dark": 4000})
    assert AttackRunner._storage_full(rec) == []          # altin bilinmiyor: dolu sayilmaz
    rec.gained_resources = {"gold": 1000, "elixir": 600_000, "dark": 4000}
    assert AttackRunner._storage_full(rec) == ["gold"]


def test_result_read_stops_after_agreeing_frames(cfg, reader, rects):
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, start="result")
    t0 = clock()
    loot = runner._read_result()
    assert loot is not None and loot.gold == 1117950 and loot.confidence == 1.0
    assert clock() - t0 < 1.0                                 # 6 kare yerine 3 kare (her biri 0.2 sn bekleme)


def test_field_tap_restarts_stream_once(cfg):
    from cocganimetbotu.device.base import DeviceDisconnected

    class Dev:
        reference_size = (1280, 720)

        def __init__(self):
            self.calls, self.restarts = [], 0

        def tap(self, p, jitter=None, press_ms=None):
            self.calls.append((p, jitter, press_ms))
            if len(self.calls) == 1:
                raise DeviceDisconnected("scrcpy: sunucu sureci sonlandi")

        def restart_stream(self):
            self.restarts += 1

    dev = Dev()
    ctx = BotContext(dev, classifier=None, cfg=cfg.bot)
    ctx.tap_field((0.5, 0.2), jitter=0.002, press_ms=25)
    assert dev.restarts == 1 and dev.calls[-1] == ((0.5, 0.2), 0.002, 25)


def test_capture_restarts_stream_once(cfg):
    import numpy as np
    from cocganimetbotu.device.base import DeviceDisconnected, Frame

    class Dev:
        reference_size = (1280, 720)

        def __init__(self):
            self.n, self.restarts = 0, 0

        def capture(self, after=None):
            self.n += 1
            if self.n == 1:
                raise DeviceDisconnected("scrcpy: sunucu sureci sonlandi")
            return Frame(np.zeros((720, 1280, 3), np.uint8), 1, 0.0)

        def restart_stream(self):
            self.restarts += 1

    dev = Dev()
    ctx = BotContext(dev, classifier=None, cfg=cfg.bot)
    assert ctx.capture(after=1.0).shape == (720, 1280, 3) and dev.restarts == 1


def test_default_deployer_uses_context_paths(cfg, reader, rects):
    """Gercek konuslandirici kareyi ve dokunmayi BotContext uzerinden alir (akis kopunca yeniden baslatma)."""
    dev, ctx, nav, runner, clock = make(cfg, reader, rects, start="scout_rich")
    calls = []
    labels = []
    ctx.tap_field = lambda p, jitter=None, press_ms=None, label="saha": (calls.append(press_ms), labels.append(label))
    from cocganimetbotu.orchestration.attack import ScoutResult
    from cocganimetbotu.perception.hud import Loot
    obs = ctx.observe()
    d = runner._default_deployer(ScoutResult(obs, Loot(1, 1, 1, 1.0), Loot(1, 1, 1, 1.0)))
    d.tap((0.5, 0.1))
    d.tap_card((0.5, 0.9))
    d.tap_hero((0.5, 0.2))
    lo, hi = cfg.attack.deploy_press_ms
    assert len(calls) == 3 and all(lo <= c <= hi for c in calls)   # basili kalma suresi her dokunusta rastgele
    assert labels == ["goblin", "kart", "kahraman"]                 # hesap verilerinde dokunus turu
    assert d.grab(0.0).shape == (720, 1280, 3)


def test_reward_choice_during_battle_taps_recommended_card(cfg, reader, rects):
    """Teslim Ol'dan sonra "Bir odul sec!" acilirsa basparmakli karta dokunulur, sonra teslim olunur
    (2026-12-22 canli: ekran tanindi ama savas dongusu dokunmadan 11 sn bekledi)."""
    card1 = [0.218, 0.242, 0.380, 0.674]
    t = lambda a, goto: {"rect": rects[a], "goto": goto}  # noqa: E731
    dev, ctx, nav, runner, clock = make(
        cfg, reader, rects,
        battle={"image": str(IMG["battle"]), "on_tap": [t("battle.surrender_button", "choice")]},
        choice={"image": str(F / "reward_choice/choice_1.jpg"), "on_tap": [{"rect": card1, "goto": "battle2"}]},
        battle2={"image": str(IMG["battle"]), "on_tap": [t("battle.surrender_button", "confirm")]},
    )
    rec = runner.attack_once()
    assert rec.end_reason == "bekleme bitti"
    taps = tapped(dev)
    assert taps.count("choice") == 1 and taps.index("choice") < taps.index("battle2") < taps.index("confirm")
    assert ctx.stats.get("reward_choices") == 1
