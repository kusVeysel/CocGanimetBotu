"""Saldiri akisi: ara -> kesfet/degerlendir -> (Ileri | saldir) -> izle -> bitir -> sonuc -> koy.

Saldiri sonuclari bellekte (SessionStats) ve hesap verilerinde (`hesap_verileri/<hesap>/`, telemetry.py) tutulur.
"""

from __future__ import annotations

import random
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Callable, Protocol

from loguru import logger

from cocganimetbotu.brain.deploy import DeployReport, GoblinDeployer
from cocganimetbotu.config import AttackConfig
from cocganimetbotu.console import num
from cocganimetbotu.model.screens import Screen
from cocganimetbotu.notes import note
from cocganimetbotu.orchestration.context import BotContext, NavigationError, Observation, snapshot_saver
from cocganimetbotu.orchestration.navigator import Navigator
from cocganimetbotu.orchestration.recovery import MAX_CHOICE_LOOKS, MAX_CHOICE_TAPS
from cocganimetbotu.perception.deploy_zone import DeployZone
from cocganimetbotu.perception.digits import DigitReader
from cocganimetbotu.perception.hud import Loot, read_own_resources, read_result_loot, read_scout_loot
from cocganimetbotu.perception.troop_bar import read_bar


MAX_DEPLOY_FAILURES = 3       # art arda bu kadar saldirida hic birlik birakilamazsa dur
MAX_PLAUSIBLE_DROP = 200_000   # saldiri sonrasi koy kaynagi bundan fazla dustuyse okuma hatasidir
END_TEXT = {"bekleme bitti": "goblinlerden sonraki bekleme bitti", "sure": "süre doldu"}


class Deployer(Protocol):
    def deploy(self) -> DeployReport: ...


DeployerFactory = Callable[["ScoutResult"], Deployer]   # kesif -> konuslandirici


class StopFarming(Exception):
    """Saldiri dongusu guvenle devam edemez (or. altin rezervi bitti)."""


class AccountExhausted(StopFarming):
    """Bu hesapla devam edilemez (depolar dolu, altin rezervi bitti, goblin birakilamiyor).

    Hesap degistirme aciksa FarmBot siradaki hesaba gecer; kapaliysa StopFarming gibi bot durur.
    kind: storage_full | gold_reserve | deploy
    """

    def __init__(self, message: str, kind: str) -> None:
        super().__init__(message)
        self.kind = kind


@dataclass
class AttackRecord:
    started: str
    searches: int = 0
    available: dict | None = None
    gained_result: dict | None = None
    gained_resources: dict | None = None
    deployed: int = 0
    deploy_points: int = 0
    deploy_seconds: float = 0.0
    battle_seconds: float = 0.0
    end_reason: str = ""
    seconds: float = 0.0
    storage_full: list[str] | None = None
    deploy_misses: int = 0                            # hic birlik birakmayan dokunus grubu
    deploy_sides: dict = field(default_factory=dict)  # kenar -> dokunus sayisi
    zone_coverage: float | None = None                # sinir cizgisinin goruldugu yonlerin orani
    heroes: list[str] = field(default_factory=list)   # birakilip ozelligi kullanilan kahramanlar
    search_seconds: float = 0.0                       # Eslesme Bul'dan saldirilacak usse kadar
    goblins_start: int | None = None                  # kartta okunan goblin sayisi
    deploy_taps: int = 0                              # goblin dokunusu
    tail_rounds: int = 0
    heroes_found: list[str] = field(default_factory=list)
    heroes_failed: list[str] = field(default_factory=list)
    abilities: list[str] = field(default_factory=list)
    end_wait_s: float | None = None                   # son birlikten teslim olmaya kadar secilen bekleme


@dataclass
class ScoutResult:
    obs: Observation
    loot: Loot
    own: Loot

    def worth(self, cfg: AttackConfig) -> bool:
        return (
            self.loot.complete
            and self.loot.gold_elixir >= cfg.min_gold_elixir
            and (self.loot.dark or 0) >= cfg.min_dark
        )


@dataclass
class SessionStats:
    attacks: int = 0
    searches: int = 0
    gold: int = 0
    elixir: int = 0
    dark: int = 0
    full_streak: int = 0      # art arda "depo dolu" gorulen saldiri sayisi
    history: list[AttackRecord] = field(default_factory=list)


class AttackRunner:
    def __init__(
        self,
        ctx: BotContext,
        nav: Navigator,
        reader: DigitReader,
        cfg: AttackConfig,
        deployer_factory: DeployerFactory | None = None,
    ) -> None:
        self.ctx = ctx
        self.nav = nav
        self.reader = reader
        self.cfg = cfg
        self.deployer_factory = deployer_factory or self._default_deployer
        self.stats = SessionStats()
        self.rng = random.Random()  # savas bitirme beklemesi (testte tohumlanabilir)
        self._deploy_failures = 0   # art arda hic birlik birakilamayan saldiri
        self._hero_report: tuple | None = None   # son bildirilen kahraman durumu (notlar tekrarlanmasin)

    def _default_deployer(self, scout: "ScoutResult") -> Deployer:
        ctx = self.ctx
        zone = DeployZone.from_frame(scout.obs.frame)
        logger.debug("sinir tahmini: kapsama {:.2f}, {} parca", zone.coverage, len(zone.segments))
        cfg, rng = self.cfg, self.rng

        def press() -> float:
            return rng.uniform(*cfg.deploy_press_ms)

        return GoblinDeployer(
            zone=zone,
            # Goblin noktalari zaten rastgele; kucuk ek kayma. Kart dokunusunun kaymasi (+-10 px) deployer'da.
            tap=lambda p: ctx.tap_field(p, jitter=0.002, press_ms=press(), label="goblin"),
            tap_card=lambda p: ctx.tap_field(p, jitter=0.0, press_ms=press(), label="kart"),
            tap_hero=lambda p: ctx.tap_field(p, jitter=0.002, press_ms=press(), label="kahraman"),
            tap_card_named=lambda p, card: ctx.tap_field(p, jitter=0.0, press_ms=press(), label="kart",
                                                         center=card.center, template=card.name),
            tap_gap_s=cfg.deploy_tap_gap_s,
            settle_s=cfg.deploy_group_s,
            chunk=cfg.deploy_chunk,
            probe_chunk=cfg.deploy_probe_chunk,
            tail_chunk=cfg.deploy_tail_chunk,
            hero_settle_s=cfg.hero_settle_s,
            ability_delay_s=cfg.ability_delay_s,
            card_spread_px=cfg.card_spread_px,
            grab=lambda t: ctx.capture(after=t),
            reader=self.reader,
            bar=lambda frame: read_bar(ctx.classifier.matcher, frame),
            snap=snapshot_saver(),
            clock=ctx.clock,
            sleep=ctx.sleep,
        )

    # -- okuma ------------------------------------------------------------

    def _read_stable(self, read: Callable, tries: int = 4) -> tuple[Observation, Loot]:
        """Ardisik iki karede (ayni ekranda) ayni ve guvenli okunan degeri dondurur; olmazsa guvensiz son okumayi."""
        prev: Loot | None = None
        obs = self.ctx.observe()
        screen = obs.screen
        loot = read(self.reader, obs.frame)
        for _ in range(tries):
            if (loot.complete and loot.confidence >= self.cfg.min_read_confidence and prev is not None
                    and loot == prev and obs.screen == screen):
                return obs, loot
            prev = loot
            self.ctx.wait(0.25)
            obs = self.ctx.observe()
            loot = read(self.reader, obs.frame)
        if not (loot.complete and loot == prev):
            loot = Loot(loot.gold, loot.elixir, loot.dark, 0.0)  # tutarsiz: guven yok
        return obs, loot

    def _read_result(self, frames: int = 6, agree: int = 3) -> Loot | None:
        """Sonuc ekranindaki parilti animasyonu bazi kareleri bozar: kareler arasinda oylama."""
        votes: Counter = Counter()
        for _ in range(frames):
            obs = self.ctx.observe()
            if obs.screen != Screen.BATTLE_RESULT:
                break
            loot = read_result_loot(self.reader, obs.frame)
            if loot.complete and loot.confidence >= 0.7:
                key = (loot.gold, loot.elixir, loot.dark)
                votes[key] += 1
                if votes[key] >= agree:
                    # Parilti bozuk kareyi farkli sayi yapar; ayni sayinin `agree` kez okunmasi yeterli kanit.
                    return Loot(*key, 1.0)
            self.ctx.wait(0.2)
        if not votes:
            return None
        (g, e, d), n = votes.most_common(1)[0]
        return Loot(g, e, d, n / frames)

    def home_resources(self) -> Loot:
        """Koydeki kendi kaynaklarimiz (iki karede ayni okunmali; tutarsizsa guven 0)."""
        _, own = self._read_stable(read_own_resources)
        return own

    def reset_account(self) -> None:
        """Hesap degisince hesaba ozgu sayaclar sifirlanir (toplam kazanc korunur)."""
        self.stats.full_streak = 0
        self._deploy_failures = 0

    # -- adimlar ----------------------------------------------------------

    def start_search(self) -> ScoutResult:
        obs = self.nav.goto(Screen.ATTACK_MENU)
        ctx = self.ctx
        ctx.tap_anchor("attack.find_match", obs)
        if not ctx.wait_for({Screen.ARMY_ATTACK}, ctx.cfg.transition_timeout_s):
            raise NavigationError("Eslesme Bul sonrasi ordu paneli acilmadi")
        ctx.tap_anchor("army.start_attack_button")
        self.stats.searches += 1
        return self._await_scout()

    def _await_scout(self) -> ScoutResult:
        for _ in range(3):
            obs = self.ctx.wait_for({Screen.SCOUTING}, 45)
            if obs is None:
                raise NavigationError(f"kesif ekrani gelmedi ({self.ctx.last.screen.value if self.ctx.last else '-'})")
            self.ctx.wait(0.4)  # sayilar yerine otursun
            obs, loot = self._read_stable(read_scout_loot)
            if obs.screen == Screen.SCOUTING and loot.confidence < self.cfg.min_read_confidence:
                # Tutarsiz okuma (nadir): Ileri'ye basip iyi bir ussu kacirmadan once bir kez daha oku.
                obs, loot = self._read_stable(read_scout_loot, tries=6)
            if obs.screen == Screen.SCOUTING:
                break
            logger.debug("kesif ekrani okurken degisti ({}); yeniden bekleniyor", obs.screen.value)
        else:
            raise NavigationError("kesif ekrani kararsiz")
        own = read_own_resources(self.reader, obs.frame)
        logger.info("keşif: {} altın · {} iksir · {} kara iksir", num(loot.gold), num(loot.elixir), num(loot.dark))
        return ScoutResult(obs, loot, own)

    def _await_leave(self, screen: Screen, timeout: float = 6.0) -> None:
        """Dokunmadan sonra eski ekranin gercekten gitmesini bekler (yoksa eski kare yeni us sanilir).

        Bulut gecisinin ilk karelerinde kesif ekrani bir an tanimsiz gorunup geri gelebiliyor; bu yuzden
        ya arama bulutlari (SEARCHING) ya da art arda 3 farkli ekran karesi beklenir.
        """
        deadline = self.ctx.clock() + timeout
        away = 0
        while self.ctx.clock() < deadline:
            s = self.ctx.observe().screen
            if s == Screen.SEARCHING:
                return
            away = away + 1 if s != screen else 0
            if away >= 3:
                return
            self.ctx.wait(0.1)
        raise NavigationError(f"{screen.value} ekrani dokunmaya tepki vermedi")

    def next_base(self, scout: ScoutResult) -> ScoutResult:
        self.ctx.tap_anchor("scout.next_button", scout.obs)
        self.stats.searches += 1
        self.ctx.count("next")
        self._await_leave(Screen.SCOUTING)
        return self._await_scout()

    def find_target(self) -> tuple[ScoutResult, int]:
        """Esigi gecen bir us bulana kadar Ileri'ye basar. (kesif, arama sayisi)"""
        scout = self.start_search()
        searches = 1
        while True:
            if scout.worth(self.cfg) and scout.loot.confidence >= self.cfg.min_read_confidence:
                return scout, searches
            gold = scout.own.gold
            if gold is not None and scout.own.confidence >= 0.7 and gold < self.cfg.min_gold_reserve:
                raise AccountExhausted(f"altın rezervi bitti ({num(gold)} < {num(self.cfg.min_gold_reserve)})", "gold_reserve")
            if searches >= self.cfg.max_next:
                raise NavigationError(f"{searches} aramada esigi gecen us bulunamadi")
            scout = self.next_base(scout)
            searches += 1

    def battle(self, scout: ScoutResult, record: AttackRecord) -> None:
        """Konuslandir, izle, gerekirse teslim ol; sonuc ekranina kadar."""
        ctx, cfg = self.ctx, self.cfg
        t0 = ctx.clock()
        rep = self.deployer_factory(scout).deploy()
        record.deploy_misses = rep.misses
        record.deploy_sides = dict(rep.sides)
        record.zone_coverage = rep.zone_coverage
        record.deployed, record.deploy_points, record.deploy_seconds = rep.deployed, len(rep.points), round(rep.seconds, 1)
        record.heroes = list(rep.heroes)
        record.goblins_start, record.deploy_taps, record.tail_rounds = rep.initial, rep.taps, rep.tail_rounds
        record.heroes_found, record.heroes_failed = list(rep.heroes_found), list(rep.heroes_failed)
        record.abilities = list(rep.abilities)
        if rep.goblin_missing:
            record.end_reason = "goblin yok"
            return
        self._report_heroes(rep)
        if rep.deployed == 0:
            record.end_reason = "konuslandirilamadi"
            logger.warning("hic birlik birakilamadi; savastan cikiliyor")
            return
        # Butun goblinler ve kahramanlar birakildi: araliktan rastgele bir sure bekleyip teslim ol.
        lo, hi = cfg.end_after_deploy_s
        wait = self.rng.uniform(lo, hi)
        record.end_wait_s = round(wait, 2)
        end_at = ctx.clock() + wait
        logger.debug("goblinler bırakıldı; {:.1f} sn sonra teslim olunacak", wait)
        choice_taps = choice_looks = 0
        while True:
            obs = ctx.observe()
            now = ctx.clock()
            elapsed = now - t0
            if obs.screen == Screen.BATTLE_RESULT:
                record.end_reason = record.end_reason or "savas bitti"
                break
            if obs.screen == Screen.BATTLE:
                if now >= end_at or elapsed >= cfg.max_battle_s:
                    record.end_reason = "bekleme bitti" if now >= end_at else "sure"
                    logger.info("savaş bitiriliyor: {} ({:.1f} sn bekleme, savaş {:.0f} sn)",
                                END_TEXT[record.end_reason], wait, elapsed)
                    self.nav.exit_battle(obs)   # Teslim Ol -> onay penceresi
                    continue
                ctx.wait(min(0.5, max(0.05, end_at - now)))
                continue
            elif obs.screen == Screen.SURRENDER_CONFIRM:
                self.nav.exit_battle(obs)       # Tamam -> sonuc ekrani
                continue
            elif obs.screen == Screen.REWARD_CHOICE:
                # Savas sirasinda (or. Teslim Ol'dan sonra) "Bir odul sec!" acilabilir: onerilen karta dokun.
                # Basparmak bulunamazsa ya da secim tutmazsa beklenir; ekran suresi dolunca kendiliginden kapanir.
                if choice_taps < MAX_CHOICE_TAPS and choice_looks < MAX_CHOICE_LOOKS:
                    if self.nav.recovery.choose_reward(obs):
                        choice_taps += 1
                        ctx.wait(1.5)
                    else:
                        choice_looks += 1
                        ctx.wait(0.3)
                    continue
            elif elapsed >= cfg.max_battle_s + 30:
                raise NavigationError(f"savas ekrani kayboldu: {obs.screen.value}")
            ctx.wait(1.0)
        record.battle_seconds = round(ctx.clock() - t0, 1)

    def attack_once(self) -> AttackRecord:
        t0 = self.ctx.clock()
        record = AttackRecord(started=time.strftime("%Y-%m-%d %H:%M:%S"))
        scout, searches = self.find_target()
        record.searches = searches
        record.search_seconds = round(self.ctx.clock() - t0, 1)
        record.available = scout.loot.as_dict()
        logger.opt(colors=True).info("<magenta><b>⚔ saldırı</b></magenta> {} altın+iksir ({}. üs)",
                                     num(scout.loot.gold_elixir), searches)
        self.battle(scout, record)
        res = self.ctx.wait_for({Screen.BATTLE_RESULT, Screen.HOME}, 20)
        if res is not None and res.screen == Screen.BATTLE_RESULT:
            gained = self._read_result()
            record.gained_result = gained.as_dict() if gained else None
        self.nav.goto(Screen.HOME)
        if record.end_reason == "goblin yok":
            # Kritik: bu hesapta Sinsi Goblin yok (ordu bos ya da baska birlik). Saldiri sayilmaz; hesap
            # degistirme aciksa siradaki hesaba gecilir, degilse bot durur.
            note("Sinsi Goblin kartı bulunamadı; köye dönüldü", level="ERROR")
            self._log(record, t0, counted=False)
            raise AccountExhausted("birlik çubuğunda Sinsi Goblin kartı bulunamadı", "deploy")
        if record.end_reason == "konuslandirilamadi":
            # Saldiri sayilmaz: --attacks hedefi gercek saldirilarla dolsun. Ordu bos/kart yanlissa sonsuza dek
            # arama ucreti odememek icin birkac denemeden sonra durulur.
            self._deploy_failures += 1
            self.ctx.count("deploy_failures")
            self._log(record, t0, counted=False)
            logger.warning("saldırı sayılmadı: hiç goblin bırakılamadı ({}/{})", self._deploy_failures,
                           MAX_DEPLOY_FAILURES)
            if self._deploy_failures >= MAX_DEPLOY_FAILURES:
                raise AccountExhausted(f"art arda {self._deploy_failures} saldırıda hiç goblin bırakılamadı "
                                       "(dokunulabilir kenar yok ya da birlik çıkmadı)", "deploy")
            return record
        self._deploy_failures = 0
        # Koydeki kaynaklar: saldiri oncesiyle fark = ganimet - arama ucretleri (net).
        self.ctx.wait(0.5)
        _, own = self._read_stable(read_own_resources)
        if own.complete and own.confidence > 0 and scout.own.complete:
            record.gained_resources = {}
            for k in ("gold", "elixir", "dark"):
                d = getattr(own, k) - getattr(scout.own, k)
                # Kaynak saldiridan sonra yalnizca arama ucreti kadar azalabilir. Buyuk dusus yanlis okumadir
                # (depo doluyken sayi bir an "1" okundu: 14.4M -> 1).
                record.gained_resources[k] = d if d >= -MAX_PLAUSIBLE_DROP else None
                if d < -MAX_PLAUSIBLE_DROP:
                    logger.warning("koy {} okumasi supheli ({} -> {}); yok sayildi", k, getattr(scout.own, k), getattr(own, k))
        record.seconds = round(self.ctx.clock() - t0, 1)
        record.storage_full = self._storage_full(record)
        self._account(record)
        self._log(record, t0, counted=True)
        st = self.stats
        st.full_streak = st.full_streak + 1 if record.storage_full == ["gold", "elixir"] else 0
        if st.full_streak >= self.cfg.stop_when_full_attacks > 0:
            raise AccountExhausted(f"altın ve iksir depoları dolu ({st.full_streak} saldırıdır ganimet eklenmiyor)",
                                   "storage_full")
        return record

    def _log(self, record: AttackRecord, t0: float, counted: bool) -> None:
        """Saldiriyi hesap verilerine yazar (sayilmayanlar da: goblin yok, hic birakilamadi)."""
        if not record.seconds:
            record.seconds = round(self.ctx.clock() - t0, 1)
        data = asdict(record)
        data.pop("started", None)
        self.ctx.telemetry.emit("saldiri", sayildi=counted, **data)

    def _report_heroes(self, rep: DeployReport) -> None:
        """Kahraman uyarilari: bulunamayan ya da birakilamayan kahraman saldiriyi durdurmaz, yalnizca uyarir.
        Ayni durum her saldiride notlara yeniden yazilmaz."""
        state = (tuple(rep.heroes_found), tuple(rep.heroes_failed))
        if not rep.heroes_found:
            logger.warning("birlik çubuğunda kahraman bulunamadı; yalnızca goblinlerle saldırılıyor")
        if state == self._hero_report:
            return
        self._hero_report = state
        if not rep.heroes_found:
            note("kahraman bulunamadı; saldırı yalnızca goblinlerle sürüyor (yeni kahraman/kostüm için "
                 "hero.<ad> şablonu eklenebilir)", level="WARNING")
        elif rep.heroes_failed:
            note("kahraman bırakılamadı: {}", ", ".join(rep.heroes_failed), level="WARNING")

    @staticmethod
    def _storage_full(record: AttackRecord) -> list[str] | None:
        """Calinan ganimet koydeki kaynaga eklenmediyse o depo doludur (fazlasi kaybolur)."""
        got, net = record.gained_result, record.gained_resources
        if not got or not net:
            return None
        full = [k for k in ("gold", "elixir")
                if (got.get(k) or 0) >= 50_000 and net.get(k) is not None and net[k] < 0.1 * got[k]]
        if full:
            logger.warning("depo dolu gorunuyor: {} (calinan {}, eklenen {})", full, got, net)
        return full

    def _account(self, record: AttackRecord) -> None:
        st = self.stats
        st.attacks += 1
        st.history.append(record)
        g = record.gained_result or record.gained_resources or {}
        st.gold += g.get("gold") or 0
        st.elixir += g.get("elixir") or 0
        st.dark += g.get("dark") or 0
        logger.success("saldırı {} bitti: +{} altın  +{} iksir  +{} kara  ({:.0f} sn)  │  toplam {} altın · {} iksir",
                       st.attacks, num(g.get("gold")), num(g.get("elixir")), num(g.get("dark")), record.seconds,
                       num(st.gold), num(st.elixir))
