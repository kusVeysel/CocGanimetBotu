"""Gezinme, kurtarma ve acilis (FarmBot BOOT): gercek ekran goruntuleriyle sahte cihazda."""

from pathlib import Path

import pytest

from cocganimetbotu.config import AppConfig, BotConfig
from cocganimetbotu.device.base import DeviceDisconnected
from cocganimetbotu.device.fake_device import FakeDevice, Scenario
from cocganimetbotu.model.screens import Screen
from cocganimetbotu.orchestration.farm import FarmBot, FarmState
from cocganimetbotu.config import AttackConfig
from cocganimetbotu.orchestration import (
    BotContext,
    Navigator,
    NavigationError,
    OperatorNeeded,
    Recovery,
    TapNotAllowed,
)

F = Path(__file__).parent / "fixtures" / "screens"

# Gercek dugme konumlari (normalize); sahte cihaz bu bolgelere dokunulunca ekrani degistirir.
ATTACK_BTN = [0.019, 0.836, 0.116, 0.978]
ARMY_BTN = [0.020, 0.905, 0.136, 0.983]
CLOSE_X = [0.948, 0.061, 0.986, 0.128]

IMAGES = {
    "home": F / "home/home_nav.jpg",
    "attack": F / "attack_menu/attack_1.jpg",
    "army": F / "army_panel/army_full.jpg",
    "logo": F / "supercell_logo/boot2_f01.jpg",
    "loading": F / "loading/boot2_f03.jpg",
    "shade": F / "unknown/notification_shade.jpg",
    "launcher": F / "unknown/launcher.jpg",
    "update": F / "play_update/play_update.jpg",
    "ad": F / "ld_ad/ld_ad_popup.jpg",
    "chest": F / "reward_chest/chest_1.jpg",
    "chest2": F / "reward_chest/chest_2.jpg",
    "item": F / "reward_item/item_1.jpg",
}


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.now += dt


def _game_screens(**overrides) -> dict:
    screens = {
        "home": {"image": str(IMAGES["home"]), "on_tap": [{"rect": ATTACK_BTN, "goto": "attack"}]},
        "attack": {"image": str(IMAGES["attack"]), "on_tap": [{"rect": ARMY_BTN, "goto": "army"}],
                   "on_key": {"BACK": "home"}},
        "army": {"image": str(IMAGES["army"]), "on_tap": [{"rect": CLOSE_X, "goto": "attack"}],
                 "on_key": {"BACK": "attack"}},
    }
    screens.update(overrides)
    return screens


def make(start="home", stopped=None, bot: BotConfig | None = None, **screens):
    clock = FakeClock()
    scenario = Scenario.model_validate({"start": start, "stopped": stopped, "screens": _game_screens(**screens)})
    dev = FakeDevice(scenario, clock=clock)
    cfg = bot or BotConfig()
    ctx = BotContext.from_config(AppConfig(bot=cfg), dev, clock=clock, sleep=clock.sleep)
    return dev, ctx, clock


def taps_and_keys(dev: FakeDevice) -> list[tuple[str, str]]:
    return [(a.kind, a.screen) for a in dev.actions if a.kind in ("tap", "key", "start_app", "stop_app")]


def test_path_finding():
    _, ctx, _ = make()
    nav = Navigator(ctx)
    assert [e.arg for e in nav.path(Screen.HOME, Screen.ARMY_PANEL)] == ["home.attack_button", "attack.army_button"]
    assert [e.arg for e in nav.path(Screen.ARMY_PANEL, Screen.HOME)] == ["common.close_x", "BACK"]
    assert nav.path(Screen.HOME, Screen.HOME) == []


def test_goto_army_panel_and_back_home():
    dev, ctx, _ = make()
    nav = Navigator(ctx)
    assert nav.goto(Screen.ARMY_PANEL).screen == Screen.ARMY_PANEL
    assert nav.goto(Screen.HOME).screen == Screen.HOME
    assert taps_and_keys(dev) == [("tap", "home"), ("tap", "attack"), ("tap", "army"), ("key", "attack")]


def test_taps_hit_button_centres():
    dev, ctx, _ = make()
    Navigator(ctx).goto(Screen.ARMY_PANEL)
    for action, rect in zip(dev.actions_of("tap"), [ATTACK_BTN, ARMY_BTN]):
        x, y = action.args[0]
        assert rect[0] < x < rect[2] and rect[1] < y < rect[3]


def test_tap_outside_allowlist_is_refused():
    dev, ctx, _ = make()
    with pytest.raises(TapNotAllowed):
        ctx.tap_anchor("home.build_button")
    assert dev.actions_of("tap") == []


def test_dropped_tap_is_retried():
    # Ilk dokunma oyuna ulasmiyor (ayni goruntude kaliyor), ikincisi calisiyor.
    dev, ctx, _ = make(home={"image": str(IMAGES["home"]), "on_tap": [{"rect": ATTACK_BTN, "goto": "home2"}]},
                       home2={"image": str(IMAGES["home"]), "on_tap": [{"rect": ATTACK_BTN, "goto": "attack"}]})
    assert Navigator(ctx).goto(Screen.ATTACK_MENU).screen == Screen.ATTACK_MENU
    assert len(dev.actions_of("tap")) == 2
    assert ctx.stats["nav_failures"] == 1


def test_boot_from_stopped_app_through_logo_and_loading():
    dev, ctx, clock = make(
        start="logo", stopped="launcher",
        logo={"image": str(IMAGES["logo"]), "after": {"seconds": 2, "goto": "loading"}},
        loading={"image": str(IMAGES["loading"]), "after": {"seconds": 5, "goto": "home"}},
        launcher={"image": str(IMAGES["launcher"])},
    )
    dev.stop_app()
    dev.actions.clear()
    result = FarmBot(ctx, None, AttackConfig(), max_attacks=0).run()
    assert result.history == [FarmState.BOOT, FarmState.HOME, FarmState.STOP]
    kinds = [a.kind for a in dev.actions if a.kind != "capture"]
    assert kinds[0] == "start_app" and kinds.count("start_app") == 1
    assert dev.actions_of("tap") == []
    assert ctx.last.screen == Screen.HOME


def test_unknown_overlay_closed_with_back():
    dev, ctx, _ = make(start="shade", shade={"image": str(IMAGES["shade"]), "on_key": {"BACK": "home"}})
    obs = Recovery(ctx).recover()
    assert obs.screen == Screen.HOME
    assert [a.args for a in dev.actions_of("key")] == [("BACK",)]


def test_unknown_waits_grace_period_before_acting():
    dev, ctx, clock = make(start="shade", shade={"image": str(IMAGES["shade"]), "after": {"seconds": 2, "goto": "home"}})
    assert Recovery(ctx).recover().screen == Screen.HOME
    assert dev.actions_of("key") == []  # kendiliginden kapandi, BACK'e gerek kalmadi


def test_ld_ad_closed_with_back_never_tapped():
    dev, ctx, _ = make(start="ad", ad={"image": str(IMAGES["ad"]), "on_key": {"BACK": "home"}})
    assert Recovery(ctx).recover().screen == Screen.HOME
    assert dev.actions_of("tap") == []


def test_ld_ad_has_own_back_budget():
    # Tanimsiz ekranda BACK hakki bitse bile ardindan cikan reklam kendi BACK hakkiyla kapatilir.
    dev, ctx, _ = make(start="shade", bot=BotConfig(max_back_presses=1),
                       shade={"image": str(IMAGES["shade"]), "on_key": {"BACK": "ad"}},
                       ad={"image": str(IMAGES["ad"]), "on_key": {"BACK": "home"}})
    assert Recovery(ctx).recover().screen == Screen.HOME
    assert [a.args for a in dev.actions_of("key")] == [("BACK",), ("BACK",)]


def test_stuck_unknown_escalates_to_restart_then_operator():
    dev, ctx, _ = make(start="shade", bot=BotConfig(max_back_presses=2, max_app_restarts=2),
                       shade={"image": str(IMAGES["shade"])})
    with pytest.raises(OperatorNeeded):
        Recovery(ctx).recover()
    kinds = [a.kind for a in dev.actions if a.kind in ("key", "stop_app", "start_app")]
    assert kinds == ["key", "key", "stop_app", "start_app", "key", "key", "stop_app", "start_app", "key", "key"]


def test_endless_loading_restarts_app():
    dev, ctx, _ = make(start="loading", bot=BotConfig(boot_timeout_s=30, max_app_restarts=1),
                       loading={"image": str(IMAGES["loading"])})
    with pytest.raises(OperatorNeeded):
        Recovery(ctx).recover()
    assert len(dev.actions_of("stop_app")) == 1


def test_dropped_tap_is_retried():
    dev, ctx, _ = make(attack={"image": str(IMAGES["attack"]), "on_tap": [{"rect": ARMY_BTN, "goto": "attack2"}],
                               "on_key": {"BACK": "home"}},
                       attack2={"image": str(IMAGES["attack"]), "on_tap": [{"rect": ARMY_BTN, "goto": "army"}],
                                "on_key": {"BACK": "home"}})
    assert Navigator(ctx).goto(Screen.ARMY_PANEL).screen == Screen.ARMY_PANEL


def test_unexpected_popup_during_navigation_is_recovered():
    # X'e basinca beklenmedik bir pencere aciliyor; kurtarma BACK ile kapatip yola devam etmeli.
    dev, ctx, _ = make(army={"image": str(IMAGES["army"]), "on_tap": [{"rect": CLOSE_X, "goto": "shade"}]},
                       shade={"image": str(IMAGES["shade"]), "on_key": {"BACK": "attack"}})
    nav = Navigator(ctx)
    nav.goto(Screen.ARMY_PANEL)
    assert nav.goto(Screen.HOME).screen == Screen.HOME
    assert [a.screen for a in dev.actions_of("key")] == ["shade", "attack"]
    assert ctx.stats["recoveries"] == 1


def test_three_failed_transitions_raise():
    # Savas dugmesi hic calismiyor: goto 3 basarisiz denemeden sonra hata verir (sonsuz dongu yok).
    dev, ctx, _ = make(home={"image": str(IMAGES["home"])})
    with pytest.raises(NavigationError):
        Navigator(ctx).goto(Screen.ATTACK_MENU)
    assert len(dev.actions_of("tap")) == 3


class _FlakyDevice(FakeDevice):
    """Ilk capture'da akis kopar; restart_stream sonrasi duzelir."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.broken = True
        self.restarts = 0

    def capture(self, after=None, timeout=1.0):
        if self.broken:
            raise DeviceDisconnected("kopuk")
        return super().capture(after, timeout)

    def restart_stream(self):
        self.restarts += 1
        self.broken = False


def test_stream_restart_on_disconnect():
    clock = FakeClock()
    dev = _FlakyDevice(Scenario.model_validate({"start": "home", "screens": _game_screens()}), clock=clock)
    ctx = BotContext.from_config(AppConfig(), dev, clock=clock, sleep=clock.sleep)
    assert ctx.observe().screen == Screen.HOME
    assert dev.restarts == 1 and ctx.stats["stream_restarts"] == 1


CHEST = [0.40, 0.30, 0.58, 0.65]
CONTINUE = [0.41, 0.80, 0.57, 0.90]
REWARD_BOT = BotConfig(tap_allowlist=["reward.chest", "reward.continue_button"])


def test_reward_chest_opened_then_continue_home():
    dev, ctx, _ = make(
        start="chest", bot=REWARD_BOT,
        chest={"image": str(IMAGES["chest"]), "on_tap": [{"rect": CHEST, "goto": "chest2"}]},
        chest2={"image": str(IMAGES["chest2"]), "on_tap": [{"rect": CHEST, "goto": "item"}]},
        item={"image": str(IMAGES["item"]), "on_tap": [{"rect": CONTINUE, "goto": "home"}]},
    )
    assert Recovery(ctx).recover().screen == Screen.HOME
    assert [a.screen for a in dev.actions_of("tap")] == ["chest", "chest2", "item"]
    assert dev.actions_of("key") == []


def test_reward_chest_that_never_opens_stops_bot():
    dev, ctx, _ = make(start="chest", bot=REWARD_BOT,
                       chest={"image": str(IMAGES["chest"])})
    with pytest.raises(OperatorNeeded, match="sandigi"):
        Recovery(ctx).recover()
    assert len(dev.actions_of("tap")) == 12


def test_reward_chest_taps_need_allowlist():
    dev, ctx, _ = make(start="chest", chest={"image": str(IMAGES["chest"])})
    with pytest.raises(TapNotAllowed):
        Recovery(ctx).recover()


LOST = F / "connection_lost/home_dialog.jpg"
RETRY = [0.27, 0.59, 0.38, 0.63]
RETRY_BOT = BotConfig(tap_allowlist=["dialog.retry_button"])


def test_connection_lost_retry_once_then_home():
    dev, ctx, _ = make(start="lost", bot=RETRY_BOT,
                       lost={"image": str(LOST), "on_tap": [{"rect": RETRY, "goto": "home"}]})
    assert Recovery(ctx).recover().screen == Screen.HOME
    assert [a.screen for a in dev.actions_of("tap")] == ["lost"]


def test_connection_lost_that_persists_stops_bot():
    dev, ctx, _ = make(start="lost", bot=RETRY_BOT, lost={"image": str(LOST)})
    with pytest.raises(OperatorNeeded, match="baglantisi") as exc:
        Recovery(ctx).recover()
    assert exc.value.retryable                    # FarmBot durmaz, sogumaya gecer
    assert len(dev.actions_of("tap")) == 1


def test_connection_lost_retry_needs_allowlist():
    dev, ctx, _ = make(start="lost", lost={"image": str(LOST)})
    with pytest.raises(TapNotAllowed):
        Recovery(ctx).recover()
