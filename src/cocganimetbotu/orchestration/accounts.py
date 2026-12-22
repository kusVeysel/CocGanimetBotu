"""Oyun ici hesap degistirme.

Kural (2026-12-21 kullanici karari):
  - Koydeki altin VEYA iksir `accounts.switch_at`e (20M) ulasinca siradaki hesaba gecilir.
  - Girilen hesap da doluysa yine gecilir. Depolar dolu, altin rezervi bitmis ya da goblin birakilamayan hesap da
    "tukenmis" sayilir.
  - Butun hesaplar tukenince not birakilip bot durdurulur.

Hesaplar hicbir dosyaya elle yazilmaz (hesap kodlari kisisel bilgidir). Bot "ID DEGISTIR" listesini gezer
(acilista kullanici isterse ya da kayit yoksa; yoksa kayitli goruntuler kullanilir): her satiri herkeste ayni olan "Belediye Binasi:" yazisindan bulur, ustundeki ad yazisinin goruntusunu keser
ve hesaplari bu goruntulerle tanir. Goruntuler `accounts.store` klasorune (git'e girmez) hesap1.png, hesap2.png...
olarak yazilir; loglarda ve notlarda hesaplar yalnizca bu sira adlariyla anilir. "DIGER KIMLIKLER" bolumunun
altindaki satirlar alinmaz.

Yol: koy -> sol ustteki profil -> (gerekirse) Ayarlar sekmesi -> mavi degistir dugmesi -> "ID DEGISTIR" listesi ->
hesap satiri -> Supercell logosu / yukleme -> (karsilama penceresi, duyurular) -> koy.
Listede o an hangi hesabin acik oldugu gorunmez; bot girdigi hesabi kendisi takip eder. Baslangictaki hesabi
kullanici soyler (farm acilis sorusu / --aktif); soylenmezse ilk gecis listedeki ilk hesaba yapilir (baslangic
hesabi o ise yeniden yuklenir, zarari yok).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from loguru import logger

from cocganimetbotu.config import AccountsConfig
from cocganimetbotu.console import num
from cocganimetbotu.imageio import imread, imwrite
from cocganimetbotu.model.screens import Screen
from cocganimetbotu.notes import note
from cocganimetbotu.orchestration.context import BotContext, NavigationError, Observation
from cocganimetbotu.orchestration.navigator import Navigator
from cocganimetbotu.orchestration.recovery import Recovery
from cocganimetbotu.perception.hud import Loot
from cocganimetbotu.perception.templates import Match

# Profil dugmesi sablonla bulunur. Icindeki belediye binasi hesaba gore degisir: bilinen her koy gorunumunun kendi
# sablonu var (seviye yildizi ve bildirim rozetinin ciktigi sag ust kose maskeli). Hicbiri tutmazsa (or. belediye
# binasi yukseltildi) yalnizca cerceveye bakan sablon kullanilir.
PROFILE_BUTTONS = ("home.profile_button_a", "home.profile_button_b", "home.profile_button_c")
PROFILE_FRAME = "home.profile_button"
SETTINGS_TAB = "profile.settings_tab"
# Listeyi kaydirma: parmak asagidan yukari -> liste asagi kayar (alttaki hesaplar gorunur). Hat ve sure her
# kaydirmada liste bolgesinin icinde rastgele secilir.
SCROLL_DOWN = "asagi"
SCROLL_UP = "yukari"
SCROLL_X = (0.66, 0.88)
SCROLL_LOW_Y = (0.76, 0.86)
SCROLL_HIGH_Y = (0.26, 0.36)
SCROLL_MS = (600, 850)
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
SCROLL_SAFETY = 100     # yalnizca sonsuz donguye karsi; liste sonu/kaymama gorulunce zaten durulur
LIST_MOVE_DIFF = 3.0    # liste bolgesinde ortalama gri fark bunun altindaysa liste kaymadi (uca gelindi)
ACCOUNT_PREFIX = "hesap"


class AllAccountsExhausted(Exception):
    """Gecilecek hesap kalmadi: hepsi dolu ya da kullanilamaz."""


class AccountNotInList(NavigationError):
    """Kayitli bir hesap listede bulunamadi (hesap cikarilmis olabilir; liste yeniden okunmali)."""


def saved_accounts(store: Path | None) -> list[Path]:
    """`store` klasorundeki kayitli ad goruntuleri, listedeki sirayla (hesap1.png, hesap2.png, ...)."""
    if store is None or not store.is_dir():
        return []
    files = [f for f in store.glob(f"{ACCOUNT_PREFIX}*.png") if f.stem[len(ACCOUNT_PREFIX):].isdigit()]
    return sorted(files, key=lambda f: int(f.stem[len(ACCOUNT_PREFIX):]))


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


def list_moved(before: np.ndarray, after: np.ndarray) -> bool:
    """Kaydirmadan sonra liste gercekten kaydi mi? Kaymadiysa listenin ucuna gelinmistir."""
    h, w = before.shape[:2]
    x0 = int(LIST_ROI[0] * w)

    def small(frame: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(frame[:, x0:], cv2.COLOR_BGR2GRAY)
        return cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA).astype(np.int16)

    return float(np.abs(small(before) - small(after)).mean()) > LIST_MOVE_DIFF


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
        self.ctx.telemetry.emit("hesap_tukendi", neden=reason, altin=loot.gold if loot else None,
                                iksir=loot.elixir if loot else None)
        values = f" (altın {num(loot.gold)}, iksir {num(loot.elixir)})" if loot is not None else ""
        note("hesap {} tükendi: {}{}", self.label(), reason, values)

    def set_current(self, number: int | None) -> str | None:
        """Kullanicinin soyledigi acik hesabi (listedeki sirasi, 1'den) isaretler; 0/None: bilinmiyor."""
        if not number:
            return None
        name = f"{ACCOUNT_PREFIX}{number}"
        if name not in self.accounts:
            note("açık hesap olarak {}. hesap söylendi ama listede {} hesap var; bilinmiyor sayıldı",
                 number, len(self.accounts), level="WARNING")
            return None
        self.rotation.current = name
        note("açık hesap: {}", name)
        return name

    def switch_next(self) -> str:
        """Siradaki tukenmemis hesaba gecer; yoksa AllAccountsExhausted.

        Kayitli bir hesap listede bulunamazsa (hesap cikarilmis) o hesap atlanir ve sonrakine gecilir.
        """
        while True:
            target = self.rotation.next_target()
            if target is None:
                raise AllAccountsExhausted(f"bütün hesaplar tükendi ({self.rotation.summary()})")
            note("hesap değiştiriliyor: {} → {}", self.label(), target)
            try:
                self.switch_to(target)
                break
            except AccountNotInList as exc:
                note("{}; bu hesap atlandı (hesaplar yeniden okunmalı: bot açılışında 'evet' deyin)", exc,
                     level="WARNING")
                self.rotation.exhausted[target] = "listede bulunamadı"
                self.recovery.recover()        # acik kalan listeyi ve ayarlari kapat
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
        obs = None
        for step in range(SCROLL_SAFETY):
            prev = obs
            if step:
                self._scroll(SCROLL_DOWN)
                ctx.wait(0.8)   # kaydirma ataleti
            obs = self._settled_list()
            if prev is not None and not list_moved(prev.frame, obs.frame):
                break           # liste kaymadi: sona gelindi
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

    def load(self) -> list[str]:
        """Daha once kaydedilen hesaplari (`store`) okur; liste gezilmez. Kayit yoksa bos liste."""
        files = saved_accounts(self.store)
        if not files:
            return []
        names = [f.stem for f in files]
        self.accounts = {f.stem: imread(f) for f in files}
        self.rotation = AccountRotation(names)
        note("kayıtlı hesaplar kullanılıyor: {} hesap (liste yeniden okunmadı)", len(names))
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

    def _scroll(self, direction: str) -> None:
        """Listeyi kaydirir: liste bolgesinde rastgele bir dikey hat, rastgele uzunluk ve sure."""
        rng = self.ctx.rng
        x = rng.uniform(*SCROLL_X)
        low = (x + rng.uniform(-0.01, 0.01), rng.uniform(*SCROLL_LOW_Y))
        high = (x + rng.uniform(-0.01, 0.01), rng.uniform(*SCROLL_HIGH_Y))
        path = [low, high] if direction == SCROLL_DOWN else [high, low]
        self.ctx.drag("account_list.scroll", path, int(rng.uniform(*SCROLL_MS)))

    def _profile_button(self, obs: Observation) -> str:
        """Bu koyun profil dugmesi sablonu: koy gorunumlerinden en iyi tutani, yoksa cerceve sablonu."""
        matcher = self.ctx.classifier.matcher
        scores = {n: matcher.score(obs.frame, n) for n in PROFILE_BUTTONS}
        best = max(scores, key=lambda n: scores[n].score)
        if scores[best].ok:
            return best
        logger.debug("profil dugmesi: koy sablonlari tutmadi (en iyi {} {:.2f}); cerceveye bakiliyor",
                     best, scores[best].score)
        return PROFILE_FRAME

    def _open_settings(self) -> Observation:
        ctx, t = self.ctx, self.ctx.cfg.transition_timeout_s
        self.nav.goto(Screen.HOME)
        obs = ctx.observe()
        ctx.tap_anchor(self._profile_button(obs), obs)
        obs = ctx.wait_for({Screen.SETTINGS, Screen.PROFILE_POPUP}, t)
        if obs is None:
            raise NavigationError("profile dokununca profil penceresi açılmadı")
        if obs.screen == Screen.PROFILE_POPUP:
            ctx.tap_anchor(SETTINGS_TAB, obs)
            obs = ctx.wait_for({Screen.SETTINGS}, t)
            if obs is None:
                raise NavigationError("Ayarlar sekmesi açılmadı")
        ctx.wait(0.3)   # pencere acilma animasyonu; degistir dugmesi gorunmuyorsa tap_anchor hata verir
        return ctx.observe()

    def _find_row(self, name: str) -> tuple[Observation, tuple[float, float]]:
        """Hesap satirini listede bulur; hesap sayisindan bagimsizdir.

        Once liste sonu ("DIGER KIMLIKLER") gorunene ya da liste kaymayi birakana kadar asagi, bulunamazsa
        liste kaymayi birakana (en uste gelinene) kadar yukari kaydirilir. Her kaydirmadan sonra liste
        durana kadar beklenir.
        """
        ctx = self.ctx
        obs = self._settled_list()
        m = self.locate(obs.frame, name)
        if m is not None:
            return obs, m.center
        for move in (SCROLL_DOWN, SCROLL_UP):
            for _ in range(SCROLL_SAFETY):
                if move is SCROLL_DOWN and ctx.classifier.matcher.find(obs.frame, LIST_END) is not None:
                    break                       # asagida baska hesap yok
                prev = obs
                self._scroll(move)
                ctx.wait(0.5)                   # kaydirma ataleti
                obs = self._settled_list(tries=10)
                m = self.locate(obs.frame, name)
                if m is not None:
                    return obs, m.center
                if not list_moved(prev.frame, obs.frame):
                    break                       # bu yonde listenin ucuna gelindi
        raise AccountNotInList(f"hesap listesinde {name} bulunamadı")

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
