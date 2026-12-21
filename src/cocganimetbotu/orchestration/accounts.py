"""Oyun ici hesap degistirme.

Kural (2026-12-21 kullanici karari):
  - Koydeki altin VEYA iksir `accounts.switch_at`e (20M) ulasinca siradaki hesaba gecilir.
  - Girilen hesap da doluysa yine gecilir. Depolar dolu, altin rezervi bitmis ya da goblin birakilamayan hesap da
    "tukenmis" sayilir.
  - Butun hesaplar tukenince not birakilip bot durdurulur.

Hesaplar hicbir dosyaya elle yazilmaz (hesap kodlari kisisel bilgidir). Bot acilista "ID DEGISTIR" listesini
gezer: her satiri herkeste ayni olan "Belediye Binasi:" yazisindan bulur, ustundeki ad yazisinin goruntusunu keser
ve hesaplari bu goruntulerle tanir. Goruntuler `accounts.store` klasorune (git'e girmez) hesap1.png, hesap2.png...
olarak yazilir; loglarda ve notlarda hesaplar yalnizca bu sira adlariyla anilir. "DIGER KIMLIKLER" bolumunun
altindaki satirlar alinmaz.

Yol: koy -> sol ustteki profil -> (gerekirse) Ayarlar sekmesi -> mavi degistir dugmesi -> "ID DEGISTIR" listesi ->
hesap satiri -> Supercell logosu / yukleme -> (karsilama penceresi, duyurular) -> koy.
Listede o an hangi hesabin acik oldugu gorunmez; bot girdigi hesabi kendisi takip eder. Baslangictaki hesap
bilinmez: ilk gecis listedeki ilk hesaba yapilir (baslangic hesabi o ise yeniden yuklenir, zarari yok).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from loguru import logger

from cocganimetbotu.config import AccountsConfig
from cocganimetbotu.console import num
from cocganimetbotu.imageio import imwrite
from cocganimetbotu.model.screens import Screen
from cocganimetbotu.notes import note
from cocganimetbotu.orchestration.context import BotContext, NavigationError, Observation
from cocganimetbotu.orchestration.navigator import Navigator
from cocganimetbotu.orchestration.recovery import Recovery
from cocganimetbotu.perception.hud import Loot
from cocganimetbotu.perception.templates import Match

# Sabit noktalar (1280x720'de olculdu)
PROFILE_POINT = (68 / 1280, 80 / 720)          # sol ustteki belediye binasi simgesi + seviye
SETTINGS_TAB_POINT = (1012 / 1280, 60 / 720)   # profil penceresinde "Ayarlar" sekmesi
# Listeyi kaydirma: parmak asagidan yukari -> liste asagi kayar (alttaki hesaplar gorunur).
SCROLL_DOWN = [(0.78, 0.82), (0.78, 0.30)]
SCROLL_UP = [(0.78, 0.30), (0.78, 0.82)]
SCROLL_MS = 700
RELOAD_SCREENS = frozenset({Screen.SUPERCELL_LOGO, Screen.LOADING})

ROW_LABEL = "account_list.row_label"     # "Belediye Binasi:" (her satirda, ad yazisinin iki satir alti)
LIST_END = "account_list.other_ids"      # "DIGER KIMLIKLER" bolucusu
# Ad yazisinin kutusu, "Belediye Binasi:" sablonunun sol ust kosesine gore (piksel, 1280x720).
# Ust satir hesap adi; hemen altindaki oyuncu adi satiri kutuya girmez.
NAME_BOX = (-6, -58, 354, -30)
LIST_ROI = (0.45, 0.0, 1.0, 1.0)
# Iki ad goruntusu ayni hesap mi: hem goruntu benzerligi hem de yazi piksellerinin ortusmesi yuksek olmali.
# Olculen (fixture'lar): ayni hesap 0.999 / 0.976+, iki harfi farkli adlar 0.952 / 0.882.
SAME_SCORE = 0.97
SAME_INK = 0.93
INK_LEVEL = 150                          # bundan koyu pikseller yazi sayilir
MAX_SCROLLS = 12
ACCOUNT_PREFIX = "hesap"


class AllAccountsExhausted(Exception):
    """Gecilecek hesap kalmadi: hepsi dolu ya da kullanilamaz."""


@dataclass
class AccountRotation:
    """Hangi hesaba gecilecegine karar veren saf mantik (dokunma yok)."""

    names: list[str]
    current: str | None = None                       # None: baslangic hesabi (listede hangisi oldugu bilinmiyor)
    exhausted: dict[str, str] = field(default_factory=dict)   # hesap -> neden
    switches: int = 0

    def mark_current(self, reason: str) -> None:
        if self.current is not None:
            self.exhausted[self.current] = reason

    def next_target(self) -> str | None:
        """Mevcut hesaptan sonraki (dongusel) tukenmemis hesap; hepsi tukendiyse None."""
        start = self.names.index(self.current) + 1 if self.current in self.names else 0
        for k in range(len(self.names)):
            name = self.names[(start + k) % len(self.names)]
            if name not in self.exhausted and name != self.current:
                return name
        return None

    def summary(self) -> str:
        return ", ".join(f"{n}: {self.exhausted.get(n, '-')}" for n in self.names)


def is_full(loot: Loot, cfg: AccountsConfig) -> bool:
    return any(v is not None and v >= cfg.switch_at for v in (loot.gold, loot.elixir))


def same_account(a: np.ndarray, b: np.ndarray) -> bool:
    """Iki ad goruntusu ayni hesabin mi? Birkac piksellik kaymaya dayanikli."""
    if a.shape != b.shape:
        return False
    score = cv2.matchTemplate(a, b[3:-3, 3:-3], cv2.TM_CCOEFF_NORMED).max()
    return bool(np.isfinite(score) and score >= SAME_SCORE and ink_overlap(a, b) >= SAME_INK)


def ink_overlap(a: np.ndarray, b: np.ndarray, shift: int = 3) -> float:
    """Yazi piksellerinin en iyi hizadaki kesisim/birlesim orani (0..1)."""
    ia = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY) < INK_LEVEL
    ib = cv2.cvtColor(b, cv2.COLOR_BGR2GRAY) < INK_LEVEL
    best = 0.0
    for dy in range(-shift, shift + 1):
        for dx in range(-shift, shift + 1):
            moved = np.roll(np.roll(ib, dy, 0), dx, 1)
            union = int((ia | moved).sum())
            best = max(best, (ia & moved).sum() / union if union else 1.0)
    return float(best)


class AccountSwitcher:
    """Hesaplari bulur ve hesap degistirme akisini yurutur; her adimi ekranda dogrular."""

    def __init__(
        self, ctx: BotContext, nav: Navigator, recovery: Recovery, cfg: AccountsConfig, store: Path | None = None
    ) -> None:
        self.ctx = ctx
        self.nav = nav
        self.recovery = recovery
        self.cfg = cfg
        self.store = store
        self.accounts: dict[str, np.ndarray] = {}   # hesapN -> ad goruntusu
        self.rotation = AccountRotation([])

    @property
    def discovered(self) -> bool:
        return bool(self.accounts)

    # -- karar ------------------------------------------------------------

    @property
    def current(self) -> str | None:
        return self.rotation.current

    def label(self, name: str | None = None) -> str:
        name = name if name is not None else self.rotation.current
        return name or "başlangıç hesabı"

    def exhaust_current(self, reason: str, loot: Loot | None = None) -> None:
        """Mevcut hesabi tukenmis say ve nedenini not et."""
        self.rotation.mark_current(reason)
        values = f" (altın {num(loot.gold)}, iksir {num(loot.elixir)})" if loot is not None else ""
        note("hesap {} tükendi: {}{}", self.label(), reason, values)

    def switch_next(self) -> str:
        """Siradaki tukenmemis hesaba gecer; yoksa AllAccountsExhausted."""
        target = self.rotation.next_target()
        if target is None:
            raise AllAccountsExhausted(f"bütün hesaplar tükendi ({self.rotation.summary()})")
        note("hesap değiştiriliyor: {} → {}", self.label(), target)
        self.switch_to(target)
        self.rotation.current = target
        self.rotation.switches += 1
        self.ctx.count("account_switches")
        return target

    # -- hesaplari bulma --------------------------------------------------

    def discover(self) -> list[str]:
        """Hesap listesini bastan sona gezip hesaplari bulur; listeyi kapatip koye doner.

        Hesaplar listedeki sirayla hesap1, hesap2... adini alir.
        """
        ctx = self.ctx
        self._open_list()
        found: list[np.ndarray] = []
        for step in range(MAX_SCROLLS + 1):
            if step:
                ctx.drag("account_list.scroll", SCROLL_DOWN, SCROLL_MS)
                ctx.wait(0.8)   # kaydirma ataleti
            obs = self._settled_list()
            new = 0
            for crop in self._row_names(obs.frame):
                if not any(same_account(crop, k) for k in found):
                    found.append(crop)
                    new += 1
            if ctx.classifier.matcher.find(obs.frame, LIST_END) is not None or (step and new == 0):
                break
        self.recovery.recover()                # listeyi ve ayarlar penceresini kapatir
        self.nav.goto(Screen.HOME)
        names = [f"{ACCOUNT_PREFIX}{i + 1}" for i in range(len(found))]
        self.accounts = dict(zip(names, found))
        self.rotation = AccountRotation(names)
        where = self._save()
        note("hesap listesi tarandı: {} hesap bulundu{}", len(names), f" (ad görüntüleri: {where})" if where else "")
        return names

    def _row_names(self, frame: np.ndarray) -> list[np.ndarray]:
        """Karede tamamen gorunen hesap satirlarinin ad goruntuleri (bolucunun altindakiler haric)."""
        h, w = frame.shape[:2]
        matcher = self.ctx.classifier.matcher
        end = matcher.find(frame, LIST_END)
        end_y = end.rect.y1 * h if end is not None else h
        out = []
        for m in matcher.find_all(frame, ROW_LABEL):
            lx, ly = round(m.rect.x1 * w), round(m.rect.y1 * h)
            if ly >= end_y:
                continue
            x1, y1, x2, y2 = lx + NAME_BOX[0], ly + NAME_BOX[1], lx + NAME_BOX[2], ly + NAME_BOX[3]
            if x1 < 0 or y1 < 0 or x2 > w:
                continue
            out.append(frame[y1:y2, x1:x2].copy())
        return out

    def _settled_list(self, tries: int = 8) -> Observation:
        """Liste kaymayi bitirene kadar bekler: satirlar iki karede ayni yerde olmali."""
        ctx = self.ctx
        prev = None
        for _ in range(tries):
            obs = ctx.observe()
            if obs.screen != Screen.ACCOUNT_LIST:
                raise NavigationError(f"hesap listesi kapandı ({obs.screen.value})")
            h, w = obs.frame.shape[:2]
            rows = [(round(m.rect.x1 * w), round(m.rect.y1 * h))
                    for m in ctx.classifier.matcher.find_all(obs.frame, ROW_LABEL)]
            if rows and rows == prev:
                return obs
            prev = rows
            ctx.wait(0.3)
        raise NavigationError("hesap listesi durmadı ya da listede satır yok")

    def _save(self) -> Path | None:
        if self.store is None:
            return None
        self.store.mkdir(parents=True, exist_ok=True)
        for old in self.store.glob(f"{ACCOUNT_PREFIX}*.png"):
            old.unlink()
        for name, img in self.accounts.items():
            imwrite(self.store / f"{name}.png", img)
        return self.store

    # -- akis -------------------------------------------------------------

    def switch_to(self, name: str) -> Observation:
        if name not in self.accounts:
            raise KeyError(f"bilinmeyen hesap: {name} (bulunanlar: {', '.join(self.accounts) or '-'})")
        ctx = self.ctx
        self._open_list()
        obs, point = self._find_row(name)
        ctx.tap_point(f"account.{name}", point)
        self._await_reload(name)
        self.recovery.recover()                # logo, yukleme, karsilama ve duyuru pencereleri
        return self.nav.goto(Screen.HOME)

    def _open_list(self) -> Observation:
        ctx, t = self.ctx, self.ctx.cfg.transition_timeout_s
        obs = self._open_settings()
        ctx.tap_anchor("settings.switch_button", obs)
        obs = ctx.wait_for({Screen.ACCOUNT_LIST}, t + 4)
        if obs is None:
            raise NavigationError("değiştir düğmesinden sonra hesap listesi açılmadı")
        ctx.wait(1.0)   # liste sagdan kayarak gelir; satirlar yerine otursun
        return obs

    def _open_settings(self) -> Observation:
        ctx, t = self.ctx, self.ctx.cfg.transition_timeout_s
        self.nav.goto(Screen.HOME)
        ctx.tap_point("home.profile_button", PROFILE_POINT)
        obs = ctx.wait_for({Screen.SETTINGS, Screen.PROFILE_POPUP}, t)
        if obs is None:
            raise NavigationError("profile dokununca profil penceresi açılmadı")
        if obs.screen == Screen.PROFILE_POPUP:
            ctx.tap_point("profile.settings_tab", SETTINGS_TAB_POINT)
            obs = ctx.wait_for({Screen.SETTINGS}, t)
            if obs is None:
                raise NavigationError("Ayarlar sekmesi açılmadı")
        ctx.wait(0.3)   # pencere acilma animasyonu; degistir dugmesi gorunmuyorsa tap_anchor hata verir
        return ctx.observe()

    def _find_row(self, name: str) -> tuple[Observation, tuple[float, float]]:
        """Hesap satirini listede bulur; gorunmuyorsa once asagi, sonra yukari kaydirir."""
        ctx = self.ctx
        moves = [SCROLL_DOWN, SCROLL_DOWN, SCROLL_UP, SCROLL_UP, SCROLL_UP]
        for move in [None, *moves]:
            if move is not None:
                ctx.drag("account_list.scroll", move, SCROLL_MS)
                ctx.wait(0.8)   # kaydirma ataleti
            obs = ctx.observe()
            if obs.screen != Screen.ACCOUNT_LIST:
                raise NavigationError(f"hesap listesi kapandı ({obs.screen.value})")
            m = self.locate(obs.frame, name)
            if m is not None:
                # Liste hala kayiyor olabilir: ayni yerde ikinci kez gorulmeli.
                ctx.wait(0.3)
                obs2 = ctx.observe()
                m2 = self.locate(obs2.frame, name)
                if m2 is not None and abs(m2.center[1] - m.center[1]) < 0.01:
                    return obs2, m2.center
        raise NavigationError(f"hesap listesinde {name} bulunamadı")

    def locate(self, frame: np.ndarray, name: str) -> Match | None:
        """Hesabin ad yazisini karede arar; benzer ama farkli bir ad bu hesap sanilmaz."""
        img = self.accounts[name]
        m = self.ctx.classifier.matcher.score_image(frame, img, LIST_ROI, SAME_SCORE, name)
        if not m.ok:
            return None
        h, w = frame.shape[:2]
        x1, y1 = round(m.rect.x1 * w), round(m.rect.y1 * h)
        found = frame[y1:y1 + img.shape[0], x1:x1 + img.shape[1]]
        return m if found.shape == img.shape and ink_overlap(found, img) >= SAME_INK else None

    def _await_reload(self, name: str, timeout: float = 20.0) -> None:
        """Hesap secildikten sonra oyunun yeniden yuklenmesini bekler.

        Zaten acik olan hesap secilirse oyun yeniden yuklenmeyebilir; liste kapanip ayarlar/koy gorunur.
        """
        ctx = self.ctx
        deadline = ctx.clock() + timeout
        while ctx.clock() < deadline:
            obs = ctx.observe()
            if obs.screen in RELOAD_SCREENS:
                return
            ctx.wait(ctx.cfg.poll_interval_s)
        if ctx.last is not None and ctx.last.screen in (Screen.SETTINGS, Screen.PROFILE_POPUP, Screen.HOME):
            logger.info("{} zaten açık hesap olabilir: oyun yeniden yüklenmedi", name)
            return
        raise NavigationError(f"{name} seçildikten sonra oyun yeniden yüklenmedi "
                              f"({ctx.last.screen.value if ctx.last else '-'})")
