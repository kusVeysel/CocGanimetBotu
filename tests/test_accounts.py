"""Hesap degistirme: siralama mantigi, hesap listesini tarama, sahte cihazda gecis, FarmBot ve notlar.

Liste goruntulerindeki hesap adlari sahtedir (HESAPA1...HESAPF6); gercek hesap kodlari depoda tutulmaz.
"""

from pathlib import Path

import cv2
import numpy as np
import pytest
from loguru import logger

from cocganimetbotu.config import CONFIG_DIR, PROJECT_ROOT, AccountsConfig, AppConfig, BotConfig, load_config
from cocganimetbotu.device.fake_device import FakeDevice, Scenario
from cocganimetbotu.imageio import imread, imwrite
from cocganimetbotu.model.screens import Screen
from cocganimetbotu.notes import note, section, setup_notes
from cocganimetbotu.orchestration import BotContext, Navigator, Recovery, TapNotAllowed
from cocganimetbotu.orchestration.accounts import (
    NAME_BOX,
    PROFILE_BUTTONS,
    PROFILE_FRAME,
    AccountRotation,
    AccountSwitcher,
    AllAccountsExhausted,
    is_full,
    list_moved,
    same_account,
    saved_accounts,
)
from cocganimetbotu.orchestration.attack import AccountExhausted, SessionStats
from cocganimetbotu.orchestration.farm import FarmBot, FarmState
from cocganimetbotu.perception.hud import Loot
from cocganimetbotu.perception.templates import TemplateMatcher

F = Path(__file__).parent / "fixtures" / "screens"
NAMES = [f"hesap{i}" for i in range(1, 7)]
ACCOUNTS = AccountsConfig(enabled=True)


def _r(x1, y1, x2, y2):
    return [x1 / 1280, y1 / 720, x2 / 1280, y2 / 720]


PROFILE = _r(20, 30, 118, 130)
SETTINGS_TAB = _r(940, 30, 1085, 92)
SWITCH = _r(816, 110, 871, 164)
SETTINGS_X = _r(1097, 36, 1143, 82)
LIST_X = _r(0, 0, 128, 108)
ROW0 = _r(602, 117, 1255, 222)           # list_top: ilk satir (hesap1)
ROW1 = _r(602, 246, 1255, 351)           # list_top: ikinci satir (hesap2)
ROW_LAST = _r(602, 507, 1255, 612)       # list_bottom: son satir (hesap6)
WELCOME_OK = _r(580, 566, 730, 634)
EVENT_X = _r(1066, 57, 1119, 109)

IMG = {
    "home": F / "home/home_nav.jpg",
    "profile": F / "profile_popup/profile_tab.jpg",
    "settings": F / "settings/settings_1.jpg",
    "list_top": F / "account_list/list_top.jpg",
    "list_bottom": F / "account_list/list_bottom.jpg",
    "list_sliding": F / "account_list/list_sliding_in.jpg",
    "logo": F / "supercell_logo/boot2_f01.jpg",
    "loading": F / "loading/boot2_f03.jpg",
    "welcome": F / "welcome_back/welcome_back.jpg",
    "event": F / "popup/event_popup.jpg",
    "home2": F / "home/after_switch.jpg",
}
ALLOW = ["home.profile_button", "home.profile_button_a", "home.profile_button_b", "home.profile_button_c",
         "profile.settings_tab", "settings.switch_button", "account_list.scroll", "account.*",
         "profile.close_x", "account_list.close_x", "popup.close_x", "popup.close_x_info", "popup.welcome_ok"]

# Satirlarin "Belediye Binasi:" etiketlerinin sol ust koseleri (x=706): list_top 4, list_bottom 5 tam satir.
TOP_ROWS = [188, 317, 446, 575]          # hesap1..hesap4
BOTTOM_ROWS = [62, 191, 320, 449, 578]   # hesap2..hesap6


def name_crop(shot: str, label_y: int, label_x: int = 706) -> np.ndarray:
    x1, y1, x2, y2 = NAME_BOX
    return imread(IMG[shot])[label_y + y1:label_y + y2, label_x + x1:label_x + x2].copy()


def known_accounts() -> dict[str, np.ndarray]:
    crops = [name_crop("list_top", y) for y in TOP_ROWS] + [name_crop("list_bottom", y) for y in BOTTOM_ROWS[-2:]]
    return dict(zip(NAMES, crops))


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.now += dt


# -- siralama mantigi -----------------------------------------------------


def test_rotation_starts_at_first_when_current_unknown():
    r = AccountRotation(["a", "b", "c"])
    r.mark_current("dolu")              # baslangic hesabi bilinmiyor: isaretlenecek bir ad yok
    assert r.exhausted == {} and r.next_target() == "a"


def test_rotation_cycles_and_skips_exhausted():
    r = AccountRotation(["a", "b", "c"], current="b")
    assert r.next_target() == "c"
    r.exhausted["c"] = "dolu"
    assert r.next_target() == "a"
    r.current = "c"
    assert r.next_target() == "a"       # dongusel: listenin basina doner


def test_rotation_ends_when_every_account_exhausted():
    r = AccountRotation(["a", "b"], current="a")
    r.mark_current("dolu")
    assert r.next_target() == "b"
    r.current = "b"
    r.mark_current("dolu")
    assert r.next_target() is None
    assert r.summary() == "a: dolu, b: dolu"


def test_full_means_gold_or_elixir_over_limit():
    cfg = AccountsConfig(switch_at=20_000_000)
    assert is_full(Loot(20_000_000, 1, 0, 1.0), cfg)
    assert is_full(Loot(5, 21_000_000, 0, 1.0), cfg)
    assert not is_full(Loot(19_999_999, 19_999_999, 0, 1.0), cfg)
    assert not is_full(Loot(None, None, None, 0.0), cfg)


# -- kisisel bilgi ve ayarlar --------------------------------------------


def test_no_account_identity_in_repo_config():
    # Hesaplar calisirken bulunur: ayarlarda ad listesi, kayit defterinde hesap sablonu olmamali.
    cfg = load_config(CONFIG_DIR / "default.yaml")
    assert cfg.accounts.enabled and cfg.accounts.switch_at == 20_000_000
    assert "names" not in AccountsConfig.model_fields
    with pytest.raises(ValueError):
        AccountsConfig(names=["x", "y"])
    matcher = TemplateMatcher.load(PROJECT_ROOT / "data/ui_registry.yaml", PROJECT_ROOT, (1280, 720))
    assert [n for n in matcher.names() if n.startswith("account.")] == []
    assert not list((PROJECT_ROOT / "assets/templates").glob("*/account.*.png"))
    ignored = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert f"{cfg.accounts.store.as_posix()}/" in ignored.splitlines()


def test_allowlist_prefix_pattern():
    dev = FakeDevice(Scenario.model_validate({"start": "h", "screens": {"h": {"image": str(IMG["home"])}}}))
    ctx = BotContext.from_config(AppConfig(bot=BotConfig(tap_allowlist=["account.*"])), dev)
    assert ctx.allowed("account.hesap3")
    assert not ctx.allowed("accountx") and not ctx.allowed("home.profile_button")
    with pytest.raises(TapNotAllowed):
        ctx.drag("account_list.scroll", [(0.5, 0.8), (0.5, 0.3)], 500)


# -- liste satirlari ------------------------------------------------------


@pytest.fixture(scope="module")
def matcher():
    return TemplateMatcher.load(PROJECT_ROOT / "data/ui_registry.yaml", PROJECT_ROOT, (1280, 720))


@pytest.mark.parametrize("shot,rows", [("list_top", TOP_ROWS), ("list_bottom", BOTTOM_ROWS)])
def test_row_labels_found_on_every_full_row(matcher, shot, rows):
    found = matcher.find_all(imread(IMG[shot]), "account_list.row_label")
    assert [(round(m.rect.x1 * 1280), round(m.rect.y1 * 720)) for m in found] == [(706, y) for y in rows]


def test_list_end_divider_only_at_bottom(matcher):
    assert matcher.find(imread(IMG["list_bottom"]), "account_list.other_ids") is not None
    assert matcher.find(imread(IMG["list_top"]), "account_list.other_ids") is None


def test_name_crops_tell_accounts_apart():
    acc = known_accounts()
    for i, a in enumerate(NAMES):
        for j, b in enumerate(NAMES):
            assert same_account(acc[a], acc[b]) == (i == j), (a, b)
    # Ayni hesap iki farkli karede (liste kaydirildiktan sonra) ayni sayilir.
    assert same_account(name_crop("list_top", 317), name_crop("list_bottom", 62))


def test_named_account_found_by_its_crop():
    dev, ctx, sw = make()
    with_accounts(sw)
    frame = imread(IMG["list_bottom"])
    m = sw.locate(frame, "hesap6")
    assert m is not None and abs(m.center[1] * 720 - 534) < 6
    assert sw.locate(frame, "hesap1") is None   # listede gorunmuyor; benzer adlar (HESAPx) onu sanilmaz
    for name, y in zip(NAMES[1:], [18, 147, 276, 405, 534]):
        m = sw.locate(frame, name)
        assert m is not None and abs(m.center[1] * 720 - y) < 6, name


# -- sahte cihazda tarama ve gecis ---------------------------------------


def make(start="home", store=None, **overrides):
    screens = {
        "home": {"image": str(IMG["home"]), "on_tap": [{"rect": PROFILE, "goto": "settings"}]},
        "settings": {"image": str(IMG["settings"]),
                     "on_tap": [{"rect": SWITCH, "goto": "list_top"}, {"rect": SETTINGS_X, "goto": "home"}]},
        "list_top": {"image": str(IMG["list_top"]),
                     "on_tap": [{"rect": ROW1, "goto": "logo"}, {"rect": LIST_X, "goto": "settings"}],
                     "on_drag": "list_bottom"},
        "list_bottom": {"image": str(IMG["list_bottom"]),
                        "on_tap": [{"rect": ROW_LAST, "goto": "logo"}, {"rect": LIST_X, "goto": "settings"}]},
        "logo": {"image": str(IMG["logo"]), "after": {"seconds": 1.5, "goto": "loading"}},
        "loading": {"image": str(IMG["loading"]), "after": {"seconds": 3, "goto": "welcome"}},
        "welcome": {"image": str(IMG["welcome"]), "on_tap": [{"rect": WELCOME_OK, "goto": "event"}]},
        "event": {"image": str(IMG["event"]), "on_tap": [{"rect": EVENT_X, "goto": "home2"}]},
        "home2": {"image": str(IMG["home2"])},
    }
    screens.update(overrides)
    clock = FakeClock()
    dev = FakeDevice(Scenario.model_validate({"start": start, "screens": screens}), clock=clock)
    ctx = BotContext.from_config(AppConfig(bot=BotConfig(tap_allowlist=ALLOW)), dev, clock=clock, sleep=clock.sleep)
    nav = Navigator(ctx)
    return dev, ctx, AccountSwitcher(ctx, nav, nav.recovery, ACCOUNTS, store=store)


def with_accounts(sw, current=None):
    sw.accounts = known_accounts()
    sw.rotation = AccountRotation(list(NAMES), current=current)
    return sw


def tapped(dev):
    return [a.screen for a in dev.actions_of("tap")]


def test_discover_walks_list_saves_crops_and_returns_home(tmp_path):
    dev, ctx, sw = make(store=tmp_path / "hesaplar")
    (tmp_path / "hesaplar").mkdir()
    (tmp_path / "hesaplar" / "hesap9.png").write_bytes(b"eski")   # onceki taramadan kalan silinir
    assert sw.discover() == NAMES
    assert sw.discovered and sw.rotation.names == NAMES and sw.current is None
    expected = known_accounts()
    for n in NAMES:
        assert same_account(sw.accounts[n], expected[n]), n
    # Listeyi bir kez kaydirdi; bolucu gorununce durdu; liste ve ayarlar kapatilip koye donuldu.
    assert len(dev.actions_of("drag")) == 1
    assert tapped(dev) == ["home", "settings", "list_bottom", "settings"]
    assert ctx.last.screen == Screen.HOME
    assert sorted(p.name for p in (tmp_path / "hesaplar").iterdir()) == [f"{n}.png" for n in NAMES]


def test_discover_waits_for_sliding_list_to_settle():
    dev, ctx, sw = make(settings={"image": str(IMG["settings"]),
                                  "on_tap": [{"rect": SWITCH, "goto": "sliding"}, {"rect": SETTINGS_X, "goto": "home"}]},
                        sliding={"image": str(IMG["list_sliding"]), "after": {"seconds": 1.2, "goto": "list_top"}})
    assert sw.discover() == NAMES   # kayarken (x=895) alinan satirlar yanlis kutudan kesilmez


def test_discover_stops_when_scroll_brings_nothing_new():
    # Bolucu hic gorunmese de (tek ekranlik liste) kaydirma yeni satir getirmeyince tarama biter.
    dev, ctx, sw = make(list_top={"image": str(IMG["list_top"]), "on_tap": [{"rect": LIST_X, "goto": "settings"}],
                                  "on_drag": "list_top"})
    assert sw.discover() == NAMES[:4]
    assert len(dev.actions_of("drag")) == 1


def test_first_switch_from_unknown_account_tolerates_same_account():
    # Baslangic hesabi bilinmiyor: listenin ilki secilir. O zaten acik hesapsa oyun yeniden yuklenmez,
    # liste kapanip Ayarlar'a donulur; bot bunu kabul edip pencereyi kapatir ve koye doner.
    dev, ctx, sw = make(list_top={"image": str(IMG["list_top"]), "on_tap": [{"rect": ROW0, "goto": "settings2"}]},
                        settings2={"image": str(IMG["settings"]), "on_tap": [{"rect": SETTINGS_X, "goto": "home2"}]})
    with_accounts(sw)
    assert sw.switch_next() == "hesap1"
    assert ctx.last.screen == Screen.HOME and sw.current == "hesap1"
    assert tapped(dev) == ["home", "settings", "list_top", "settings2"]


def test_switch_selects_row_by_crop_and_returns_home():
    dev, ctx, sw = make()
    with_accounts(sw, current="hesap1")
    assert sw.switch_next() == "hesap2"
    assert ctx.last.screen == Screen.HOME and dev.current_screen == "home2"
    assert tapped(dev) == ["home", "settings", "list_top", "welcome", "event"]
    assert dev.actions_of("drag") == []
    assert sw.current == "hesap2" and ctx.stats["account_switches"] == 1


def test_switch_scrolls_list_to_find_last_account():
    dev, ctx, sw = make()
    with_accounts(sw, current="hesap5")
    assert sw.switch_next() == "hesap6"
    assert len(dev.actions_of("drag")) == 1
    assert tapped(dev) == ["home", "settings", "list_bottom", "welcome", "event"]


def _without(shot: str, rects, out: Path) -> str:
    """Listedeki bazi bolgeleri (ad, ayirac) zemin rengiyle orter: listede daha cok hesap varmis gibi ara kareler."""
    img = imread(IMG[shot]).copy()
    for x1, y1, x2, y2 in rects:
        img[y1:y2, x1:x2] = img[y1 - 2, x1:x2].mean(axis=0)
    imwrite(out, img)
    return str(out)


def test_switch_finds_row_far_down_long_list(tmp_path, matcher):
    # 10+ hesapli liste: hedef ancak 4. kaydirmada gorunur (eski kod en fazla 2 kez kaydiriyordu).
    div = matcher.find(imread(IMG["list_bottom"]), "account_list.other_ids").rect
    H, W = 720, 1280
    div_px = (round(div.x1 * W), round(div.y1 * H), round(div.x2 * W), round(div.y2 * H))
    x1, y1, x2, y2 = NAME_BOX
    y = BOTTOM_ROWS[-1]
    name6 = (706 + x1, y + y1, 706 + x2, y + y2)
    mid = _without("list_bottom", [div_px, name6], tmp_path / "mid.png")    # hesap6 yok, sona gelinmedi
    top = _without("list_top", [], tmp_path / "top.png")
    tap6 = [{"rect": ROW_LAST, "goto": "logo"}, {"rect": LIST_X, "goto": "settings"}]
    dev, ctx, sw = make(
        list_top={"image": str(IMG["list_top"]), "on_drag": "m1"},
        m1={"image": mid, "on_drag": "m2"}, m2={"image": top, "on_drag": "m3"},
        m3={"image": mid, "on_drag": "list_bottom"},
        list_bottom={"image": str(IMG["list_bottom"]), "on_tap": tap6})
    with_accounts(sw, current="hesap5")
    assert sw.switch_next() == "hesap6" and dev.current_screen == "home2"
    assert len(dev.actions_of("drag")) == 4


def test_switch_searches_upward_when_list_opens_at_bottom():
    # Liste altta acilirsa: ayirac gorunur, asagi aranmaz; yukari kaydirilip hesap1 bulunur.
    dev, ctx, sw = make(
        settings={"image": str(IMG["settings"]),
                  "on_tap": [{"rect": SWITCH, "goto": "list_bottom"}, {"rect": SETTINGS_X, "goto": "home"}]},
        list_bottom={"image": str(IMG["list_bottom"]), "on_drag": "list_top",
                     "on_tap": [{"rect": LIST_X, "goto": "settings"}]},
        list_top={"image": str(IMG["list_top"]), "on_tap": [{"rect": ROW0, "goto": "logo"}]})
    with_accounts(sw, current="hesap6")
    assert sw.switch_next() == "hesap1" and dev.current_screen == "home2"
    path = [d.args[0] for d in dev.actions_of("drag")]
    assert len(path) == 1 and path[0][0][1] < path[0][-1][1]     # tek kaydirma, yukari


def test_scroll_line_and_duration_are_random_inside_the_list():
    """Kaydirma hatti ve suresi sabit degil: her seferinde liste bolgesinde rastgele."""
    from cocganimetbotu.orchestration import accounts as A

    dev, ctx, sw = make()
    for _ in range(6):
        sw._scroll(A.SCROLL_DOWN)
        sw._scroll(A.SCROLL_UP)
    drags = dev.actions_of("drag")
    paths = [d.args[0] for d in drags]
    assert len({p[0] for p in paths}) == len(paths)                  # hicbir hat ayni degil
    for i, path in enumerate(paths):
        (x1, y1), (x2, y2) = path[0], path[-1]
        assert 0.64 <= x1 <= 0.90 and 0.64 <= x2 <= 0.90
        assert (y1 > y2) == (i % 2 == 0)                             # asagi: parmak yukari gider
        assert 0.26 <= min(y1, y2) <= 0.36 and 0.76 <= max(y1, y2) <= 0.86


def test_list_moved_detects_scroll_and_end():
    top, bottom = imread(IMG["list_top"]), imread(IMG["list_bottom"])
    assert list_moved(top, bottom) and not list_moved(top, top.copy())


def test_discover_then_switch_end_to_end():
    dev, ctx, sw = make()
    sw.discover()
    sw.rotation.current = "hesap1"
    assert sw.switch_next() == "hesap2" and dev.current_screen == "home2"


def test_profile_opened_on_other_tab_goes_to_settings_tab():
    dev, ctx, sw = make(
        home={"image": str(IMG["home"]), "on_tap": [{"rect": PROFILE, "goto": "profile"}]},
        profile={"image": str(IMG["profile"]), "on_tap": [{"rect": SETTINGS_TAB, "goto": "settings"}]},
    )
    with_accounts(sw, current="hesap1")
    sw.switch_next()
    assert tapped(dev)[:3] == ["home", "profile", "settings"]


def test_all_exhausted_raises_without_touching():
    dev, ctx, sw = make()
    with_accounts(sw)
    for n in NAMES:
        sw.rotation.exhausted[n] = "dolu"
    with pytest.raises(AllAccountsExhausted):
        sw.switch_next()
    assert dev.actions == []


def test_recovery_closes_popups_with_x_or_ok_only():
    dev, ctx, sw = make(start="welcome")
    assert Recovery(ctx).recover().screen == Screen.HOME
    assert tapped(dev) == ["welcome", "event"]
    assert ctx.stats["popups_closed"] == 2


# -- FarmBot --------------------------------------------------------------


class StubRunner:
    def __init__(self, homes, attack_errors=()):
        self.homes = list(homes)              # her HOME kontrolunde okunacak kaynaklar
        self.attack_errors = list(attack_errors)
        self.stats = SessionStats()
        self.resets = 0

    def home_resources(self):
        return self.homes.pop(0)

    def attack_once(self):
        if self.attack_errors:
            err = self.attack_errors.pop(0)
            if err is not None:
                raise err
        self.stats.attacks += 1

    def reset_account(self):
        self.resets += 1


class StubSwitcher(AccountSwitcher):
    """Dokunma yok: yalnizca karar mantigi. Tarama `found` kadar hesap bulmus gibi davranir."""

    found = 6

    def discover(self):
        self.discoveries += 1
        names = NAMES[:self.found]
        self.accounts = {n: np.zeros((1, 1, 3), np.uint8) for n in names}
        self.rotation = AccountRotation(names)
        return names

    def load(self):
        self.loads += 1
        if not self.saved:
            return []
        names = NAMES[:self.saved]
        self.accounts = {n: np.zeros((1, 1, 3), np.uint8) for n in names}
        self.rotation = AccountRotation(names)
        return names

    def switch_to(self, name):
        self.visited.append(name)


def farm(homes, attack_errors=(), accounts=ACCOUNTS, max_attacks=None, found=6, saved=0, **kwargs):
    dev, ctx, _ = make()
    runner = StubRunner(homes, attack_errors)
    nav = Navigator(ctx)
    sw = StubSwitcher(ctx, nav, nav.recovery, accounts)
    sw.visited, sw.discoveries, sw.found, sw.loads, sw.saved = [], 0, found, 0, saved
    bot = FarmBot(ctx, None, None, runner=runner, switcher=sw, max_attacks=max_attacks, **kwargs)
    return bot, runner, sw


FULL = Loot(20_500_000, 3_000_000, 0, 1.0)
LOW = Loot(1_000_000, 2_000_000, 0, 1.0)


def test_farm_discovers_accounts_once_at_start():
    bot, runner, sw = farm([LOW, LOW], max_attacks=2)
    bot.run(start=FarmState.HOME)
    assert sw.discoveries == 1 and runner.stats.attacks == 2


def test_farm_disables_switching_when_fewer_than_two_accounts():
    bot, runner, sw = farm([], max_attacks=1, found=1)
    res = bot.run(start=FarmState.HOME)
    assert bot.switcher is None and sw.visited == [] and res.stats.attacks == 1


def test_farm_switches_when_home_over_20m_and_stops_when_all_full():
    bot, runner, sw = farm([FULL] * 7)
    res = bot.run(start=FarmState.HOME)
    # Baslangic hesabi + 6 hesabin hepsi dolu: listedeki 6 hesap sirayla gezilir, sonra durulur.
    assert sw.visited == NAMES
    assert res.stop_reason == "bütün hesaplar tükendi"
    assert runner.stats.attacks == 0 and res.account_switches == 6
    assert set(sw.rotation.exhausted) == set(NAMES)


def test_farm_attacks_on_account_below_limit():
    bot, runner, sw = farm([FULL, LOW, LOW], max_attacks=2)
    res = bot.run(start=FarmState.HOME)
    assert sw.visited == ["hesap1"] and runner.stats.attacks == 2
    assert res.stop_reason == "2 saldırı tamamlandı"


def test_unreadable_resources_do_not_switch():
    bot, runner, sw = farm([Loot(None, None, None, 0.0), LOW], max_attacks=1)
    bot.run(start=FarmState.HOME)
    assert sw.visited == [] and runner.stats.attacks == 1


def test_storage_full_switches_account():
    full = AccountExhausted("depolar dolu", "storage_full")
    bot, runner, sw = farm([LOW, LOW, LOW], attack_errors=[full], max_attacks=1)
    sw.discover()
    sw.rotation.current = "hesap1"
    res = bot.run(start=FarmState.HOME)
    assert sw.visited == ["hesap2"] and sw.rotation.exhausted == {"hesap1": "depolar dolu"}
    assert runner.resets == 1 and res.stats.attacks == 1


def test_storage_full_stops_when_switch_on_storage_full_disabled():
    acc = AccountsConfig(enabled=True, switch_on_storage_full=False)
    bot, runner, sw = farm([LOW], attack_errors=[AccountExhausted("depolar dolu", "storage_full")], accounts=acc)
    res = bot.run(start=FarmState.HOME)
    assert sw.visited == [] and res.stop_reason == "depolar dolu"


def test_without_switcher_account_exhausted_stops_like_before():
    dev, ctx, _ = make()
    runner = StubRunner([], [AccountExhausted("altın rezervi bitti", "gold_reserve")])
    res = FarmBot(ctx, None, None, runner=runner).run(start=FarmState.ATTACK)
    assert res.stop_reason == "altın rezervi bitti" and res.history[-1] == FarmState.STOP


def test_farm_uses_saved_accounts_without_scanning():
    bot, runner, sw = farm([LOW], max_attacks=1, saved=6, rescan_accounts=False)
    bot.run(start=FarmState.HOME)
    assert sw.loads == 1 and sw.discoveries == 0 and runner.stats.attacks == 1


def test_farm_scans_when_asked_or_nothing_saved():
    bot, runner, sw = farm([LOW], max_attacks=1, saved=6, rescan_accounts=True)
    bot.run(start=FarmState.HOME)
    assert sw.loads == 0 and sw.discoveries == 1
    bot, runner, sw = farm([LOW], max_attacks=1, saved=0, rescan_accounts=False)
    bot.run(start=FarmState.HOME)
    assert sw.loads == 1 and sw.discoveries == 1      # kayit yok: mecburen okunur


def test_farm_known_current_account_skips_wasted_reload():
    # Kullanici "su an 3. hesap acik" dedi: dolu hesaptan sonra dogrudan hesap4'e gecilir, hesap3 tukenmis sayilir.
    bot, runner, sw = farm([FULL, LOW], max_attacks=1, saved=6, rescan_accounts=False, current_account=3)
    bot.run(start=FarmState.HOME)
    assert sw.visited == ["hesap4"] and sw.rotation.exhausted == {"hesap3": "20.000.000 sınırına ulaştı"}


def test_set_current_ignores_unknown_number():
    dev, ctx, sw = make()
    with_accounts(sw)
    assert sw.set_current(2) == "hesap2" and sw.current == "hesap2"
    assert sw.set_current(9) is None and sw.current == "hesap2"
    assert sw.set_current(0) is None


def test_load_reads_saved_crops_in_list_order(tmp_path):
    for name, img in known_accounts().items():
        imwrite(tmp_path / f"{name}.png", img)
    (tmp_path / "hesap10.png").write_bytes((tmp_path / "hesap1.png").read_bytes())
    (tmp_path / "notlar.png").write_bytes(b"x")                     # hesapN olmayan dosya alinmaz
    assert [f.stem for f in saved_accounts(tmp_path)] == NAMES + ["hesap10"]
    (tmp_path / "hesap10.png").unlink()
    dev, ctx, sw = make(store=tmp_path)
    assert sw.load() == NAMES and dev.actions == []                  # liste gezilmez, dokunma yok
    sw.rotation.current = "hesap1"
    assert sw.switch_next() == "hesap2" and dev.current_screen == "home2"
    assert saved_accounts(tmp_path / "yok") == [] and saved_accounts(None) == []


def test_account_missing_from_list_is_skipped():
    # Kayitli hesap2 artik listede yok: bulunamaz, atlanir; liste kapatilip hesap3'e gecilir.
    row2 = _r(602, 375, 1255, 480)        # list_top: ucuncu satir (hesap3)
    dev, ctx, sw = make(list_top={"image": str(IMG["list_top"]),
                                  "on_tap": [{"rect": row2, "goto": "logo"}, {"rect": LIST_X, "goto": "settings"}],
                                  "on_drag": "list_bottom"})
    with_accounts(sw, current="hesap1")
    sw.accounts["hesap2"] = np.random.default_rng(0).integers(0, 255, sw.accounts["hesap2"].shape, np.uint8)
    assert sw.switch_next() == "hesap3"
    assert sw.rotation.exhausted == {"hesap2": "listede bulunamadı"} and dev.current_screen == "home2"


def test_startup_questions(tmp_path, monkeypatch):
    import typer

    import cocganimetbotu.__main__ as cli

    # Kayit yok: sorulmadan okunur; etkilesimsizde acik hesap sorulmaz.
    assert cli._account_questions(tmp_path, None, None, interactive=False) == (True, None)
    for name in NAMES:
        (tmp_path / f"{name}.png").write_bytes(b"x")
    assert cli._account_questions(tmp_path, None, None, interactive=False) == (False, None)
    # Secenekle verilen cevaplar sorulmaz.
    monkeypatch.setattr(typer, "prompt", lambda *a, **k: pytest.fail("sorulmamali"))
    assert cli._account_questions(tmp_path, True, 2, interactive=True) == (True, 2)
    # Etkilesimli: once okuma sorusu (bos: hayir), sonra acik hesap; gecersiz cevaplar yeniden sorulur.
    answers = iter(["", "9", "4"])
    asked = []
    monkeypatch.setattr(typer, "prompt", lambda text, **k: asked.append(text) or k["type"](next(answers))
                        if "type" in k else asked.append(text) or next(answers))
    assert cli._account_questions(tmp_path, None, None, interactive=True) == (False, 4)
    assert "[e/H]" in asked[0] and "1-6" in asked[1] and len(asked) == 3
    monkeypatch.setattr(typer, "prompt", lambda text, **k: 0)
    assert cli._account_questions(tmp_path, False, None, interactive=True) == (False, None)


@pytest.mark.parametrize("answers,expected", [(["e"], True), (["EVET"], True), (["hayır"], False), (["n"], False),
                                              (["belki", "h"], False), ([""], False)])
def test_yes_no_accepts_turkish(monkeypatch, answers, expected):
    import typer

    import cocganimetbotu.__main__ as cli

    it = iter(answers)
    monkeypatch.setattr(typer, "prompt", lambda *a, **k: next(it))
    assert cli._yes_no("soru?") is expected


# -- notlar -----------------------------------------------------------------


def test_notes_keep_warnings_and_marked_info_only(tmp_path):
    sink = setup_notes(tmp_path)
    try:
        logger.info("siradan bilgi")
        logger.debug("ayrinti")
        logger.warning("dikkat: {}", 1)
        note("hesap değiştiriliyor: {} → {}", "A", "B")
        try:
            raise ValueError("bozuk")
        except ValueError:
            logger.exception("hata oldu")
    finally:
        logger.remove(sink)
    section("koşu başladı", tmp_path)
    files = list(tmp_path.glob("*.md"))
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert text.startswith("# CocGanimetBotu notları")
    assert "siradan bilgi" not in text and "ayrinti" not in text
    assert "**UYARI** dikkat: 1" in text
    assert "**BİLGİ** hesap değiştiriliyor: A → B" in text
    assert "**HATA** hata oldu" in text and "ValueError: bozuk" in text
    assert "## " in text and "koşu başladı" in text


def test_profile_button_uses_village_template_then_falls_back_to_frame(tmp_path):
    """Koy gorunumu biliniyorsa onun sablonu; belediye binasi bilinmeyen bir sekle donmusse cerceve sablonu."""
    dev, ctx, sw = make()
    home = imread(IMG["home"])
    obs = ctx.observe()
    assert sw._profile_button(obs) in PROFILE_BUTTONS

    # Binayi (cerceve sablonunun bakmadigi pikseller) aynalayarak bilinmeyen bir gorunum yap (or. yukseltme).
    frame_tpl = cv2.imread(str(PROJECT_ROOT / "assets/templates/default/home.profile_button.png"), cv2.IMREAD_UNCHANGED)
    inside = frame_tpl[:, :, 3] < 128
    unknown = home.copy()
    box = unknown[31:128, 18:118]
    box[inside] = box[:, ::-1][inside]
    path = tmp_path / "unknown.png"
    imwrite(path, unknown)
    dev, ctx, sw = make(home={"image": str(path), "on_tap": [{"rect": PROFILE, "goto": "settings"}]})
    assert sw._profile_button(ctx.observe()) == PROFILE_FRAME
    with_accounts(sw, current="hesap1")
    sw.switch_next()
    assert tapped(dev)[:2] == ["home", "settings"]


def test_farm_writes_account_data_per_account(tmp_path):
    """Hesap verileri: dokunuslar ve oturumlar acik hesabin klasorune; hesap degisince yenisine."""
    from cocganimetbotu.telemetry import Telemetry, load_events

    bot, runner, sw = farm([FULL, LOW, LOW], max_attacks=2)
    bot.ctx.telemetry = Telemetry(tmp_path)
    sw.discover()
    sw.rotation.current = "hesap1"
    bot.ctx.telemetry.set_account("hesap1")
    bot.run(start=FarmState.BOOT)
    h1 = [e["k"] for e in load_events(tmp_path / "hesap1")]
    h2 = [e["k"] for e in load_events(tmp_path / "hesap2")]
    assert h1[0] == "oturum_basladi" and "hesap_tukendi" in h1 and "hesap_degisimi" in h1
    assert h1[-1] == "oturum_bitti"
    assert h2[0] == "oturum_basladi" and h2[-1] == "oturum_bitti" and h2.count("koy") == 2


def test_button_tap_is_recorded_with_template_center(tmp_path):
    """Hesap verileri: dugme dokunusu sablonun adi ve ortasiyla yazilir (raporda sablonun ustunde gosterilir)."""
    from cocganimetbotu.telemetry import Telemetry, load_events

    dev, ctx, sw = make()
    ctx.telemetry = Telemetry(tmp_path)
    ctx.telemetry.set_account("hesap1")
    ctx.tap_anchor("home.profile_button")
    tap = [e for e in load_events(tmp_path / "hesap1") if e["k"] == "dokunus"][0]
    assert tap["tur"] == "dugme" and tap["sablon"] == "home.profile_button"
    assert abs(tap["x"] - tap["cx"]) <= 10.1 and abs(tap["y"] - tap["cy"]) <= 10.1
    assert abs(tap["cx"] - 68) <= 4 and abs(tap["cy"] - 80) <= 4
