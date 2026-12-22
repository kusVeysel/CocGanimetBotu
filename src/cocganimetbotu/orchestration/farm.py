"""Faz 2 durum makinesi: otonom ganimet dongusu.

    BOOT -> HOME -> ATTACK -> HOME -> ATTACK ...
              \\__ hata __/-> RECOVER -> HOME
          art arda hata / gecici takilma -> COOLDOWN (oyunu kapat, bekle) -> BOOT
    Durma: hedef saldiri sayisi / sure, altin rezervi, kalici OperatorNeeded (or. Play guncellemesi),
    max_cooldowns kez sogumaya ragmen suren sorun.

Hesap degistirme acikken (accounts.enabled):
    HOME (ilk kez): hesap listesi gezilir ya da kayitli hesaplar kullanilir; acik hesap isaretlenir
                    (ikiden az hesap varsa hesap degistirme kapanir)
    HOME: koyde altin VEYA iksir >= accounts.switch_at -> SWITCH
    ATTACK: depolar dolu / altin rezervi bitti / goblin birakilamiyor (AccountExhausted) -> SWITCH
    SWITCH -> siradaki tukenmemis hesap -> HOME;  hepsi tukendiyse not birakilir -> STOP

Ordu sinirsiz ve aninda doldugu icin (oyunun guncel surumu) egitim/bekleme durumu yoktur.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from loguru import logger

from cocganimetbotu.config import AccountsConfig
from cocganimetbotu.console import num
from cocganimetbotu.device.base import DeviceError
from cocganimetbotu.model.screens import Screen
from cocganimetbotu.notes import note
from cocganimetbotu.orchestration.accounts import AccountSwitcher, AllAccountsExhausted, is_full
from cocganimetbotu.orchestration.attack import AccountExhausted, AttackRunner, SessionStats, StopFarming
from cocganimetbotu.orchestration.context import BotContext, NavigationError, OperatorNeeded, TapNotAllowed
from cocganimetbotu.orchestration.navigator import Navigator
from cocganimetbotu.orchestration.recovery import Recovery
from cocganimetbotu.perception.digits import DigitReader


class FarmState(StrEnum):
    BOOT = "boot"
    HOME = "home"
    ATTACK = "attack"
    RECOVER = "recover"
    COOLDOWN = "cooldown"
    SWITCH = "switch"
    STOP = "stop"


@dataclass
class FarmResult:
    stop_reason: str = ""
    transitions: int = 0
    errors: int = 0
    cooldowns: int = 0
    account_switches: int = 0
    history: list[FarmState] = field(default_factory=list)
    stats: SessionStats | None = None


class FarmBot:
    def __init__(
        self,
        ctx: BotContext,
        reader: DigitReader,
        attack_cfg,
        max_attacks: int | None = None,
        max_seconds: float | None = None,
        stop_event: threading.Event | None = None,
        max_consecutive_errors: int = 5,
        runner: AttackRunner | None = None,
        cooldown_s: float = 600.0,
        max_cooldowns: int = 4,
        accounts: AccountsConfig | None = None,
        switcher: AccountSwitcher | None = None,
        accounts_store: Path | None = None,
        rescan_accounts: bool = True,
        current_account: int | None = None,
    ) -> None:
        self.cooldown_s = cooldown_s
        self.max_cooldowns = max_cooldowns
        self._cooldowns = 0
        self.ctx = ctx
        self.recovery = Recovery(ctx)
        self.nav = Navigator(ctx, self.recovery)
        self.runner = runner or AttackRunner(ctx, self.nav, reader, attack_cfg)
        self.accounts = accounts
        if switcher is None and accounts is not None and accounts.enabled:
            switcher = AccountSwitcher(ctx, self.nav, self.recovery, accounts, store=accounts_store)
        self.switcher = switcher
        self.rescan_accounts = rescan_accounts    # False: kayitli hesaplar (accounts.store) kullanilir
        self.current_account = current_account    # acik hesabin listedeki sirasi (1'den); None/0: bilinmiyor
        self._min_conf = getattr(attack_cfg, "min_read_confidence", 0.75)
        self.max_attacks = max_attacks
        self.max_seconds = max_seconds
        self.stop_event = stop_event or threading.Event()
        self.max_consecutive_errors = max_consecutive_errors
        self.result = FarmResult(stats=self.runner.stats)
        self._errors = 0
        self._t0 = ctx.clock()

    def _done(self) -> str | None:
        st = self.runner.stats
        if self.max_attacks is not None and st.attacks >= self.max_attacks:
            return f"{st.attacks} saldırı tamamlandı"
        if self.max_seconds is not None and self.ctx.clock() - self._t0 >= self.max_seconds:
            return f"süre doldu ({self.max_seconds / 3600:.1f} sa)"
        if self.stop_event.is_set():
            return "durduruldu"
        return None

    def _step(self, state: FarmState) -> FarmState:
        if state == FarmState.BOOT:
            tel = self.ctx.telemetry
            if not self.ctx.device.app_in_foreground():
                logger.info("oyun baslatiliyor")
                tel.emit("oyun_acildi")
                self.ctx.device.start_app()
            tel.session_start("soğumadan dönüş" if self.result.cooldowns else "açılış")
            self.recovery.recover()
            return FarmState.HOME
        if state == FarmState.HOME:
            self.nav.goto(Screen.HOME)
            reason = self._done()
            if reason:
                self.result.stop_reason = reason
                return FarmState.STOP
            if self.switcher is not None and not self.switcher.discovered:
                self._discover_accounts()
                return FarmState.HOME
            if self.switcher is not None and self._account_full():
                return FarmState.SWITCH
            return FarmState.ATTACK
        if state == FarmState.ATTACK:
            self.runner.attack_once()
            self._errors = 0  # yalnizca tamamlanan saldiri hata sayaclarini sifirlar
            self._cooldowns = 0
            return FarmState.HOME
        if state == FarmState.RECOVER:
            self.recovery.recover()
            return FarmState.HOME
        if state == FarmState.COOLDOWN:
            return self._cooldown()
        if state == FarmState.SWITCH:
            assert self.switcher is not None
            tel, t0, before = self.ctx.telemetry, self.ctx.clock(), self.switcher.current
            target = self.switcher.switch_next()
            tel.emit("hesap_degisimi", eski=before, yeni=target, sure_s=round(self.ctx.clock() - t0, 1))
            tel.set_account(target)
            self.runner.reset_account()
            self.result.account_switches += 1
            return FarmState.HOME
        raise ValueError(state)

    def _discover_accounts(self) -> None:
        """Acilista hesaplari hazirlar: istenirse ya da kayit yoksa listeyi gezer, yoksa kayitlilari kullanir.

        Ardindan kullanicinin soyledigi acik hesabi isaretler; ikiden az hesap varsa hesap degistirmeyi kapatir.
        """
        assert self.switcher is not None
        names = [] if self.rescan_accounts else self.switcher.load()
        if not names:
            names = self.switcher.discover()
        self.switcher.set_current(self.current_account)
        self.ctx.telemetry.set_account(self.switcher.current)
        if len(names) < 2:
            note("hesap değiştirme kapatıldı: listede {} hesap bulundu (en az 2 gerekir)", len(names),
                 level="WARNING")
            self.switcher = None

    def _account_full(self) -> bool:
        """Koydeki altin VEYA iksir esigi gectiyse hesabi tukenmis sayar."""
        assert self.switcher is not None
        loot = self.runner.home_resources()
        self.ctx.telemetry.emit("koy", altin=loot.gold, iksir=loot.elixir, kara=loot.dark,
                                guven=round(loot.confidence, 2))
        if loot.confidence < self._min_conf or (loot.gold is None and loot.elixir is None):
            logger.debug("köy kaynakları güvenle okunamadı ({}); hesap kontrolü atlandı", loot.as_dict())
            return False
        if is_full(loot, self.switcher.cfg):
            self.switcher.exhaust_current(f"{num(self.switcher.cfg.switch_at)} sınırına ulaştı", loot)
            return True
        logger.info("hesap {}: {} altın · {} iksir", self.switcher.label(), num(loot.gold), num(loot.elixir))
        return False

    def _exhausted(self, exc: AccountExhausted) -> FarmState:
        """Saldiri bu hesapla devam edemiyor: hesap degistirme aciksa siradakine gec, degilse dur."""
        sw = self.switcher
        if sw is not None and (exc.kind != "storage_full" or sw.cfg.switch_on_storage_full):
            sw.exhaust_current(str(exc))
            return FarmState.SWITCH
        logger.error("bot durdu: {}", exc)
        self.result.stop_reason = str(exc)
        return FarmState.STOP

    def _cooldown(self) -> FarmState:
        """Gecici takilmalar (bakim, baglanti, mola): oyunu kapat, bekle, bastan basla."""
        self._cooldowns += 1
        self.result.cooldowns += 1
        self.ctx.count("cooldowns")
        logger.warning("soguma {}/{}: oyun kapatiliyor, {:.0f} dk bekleniyor",
                       self._cooldowns, self.max_cooldowns, self.cooldown_s / 60)
        self.ctx.telemetry.emit("soguma", sira=self._cooldowns, dk=round(self.cooldown_s / 60, 1))
        self.ctx.telemetry.session_end("soğuma: oyun kapatıldı")
        try:
            self.ctx.device.stop_app()
        except DeviceError as exc:
            logger.warning("oyun kapatilamadi: {}", exc)
        deadline = self.ctx.clock() + self.cooldown_s
        while self.ctx.clock() < deadline:
            if self.stop_event.is_set():
                self.result.stop_reason = "durduruldu"
                return FarmState.STOP
            self.ctx.wait(min(5.0, deadline - self.ctx.clock()))
        self._errors = 0
        return FarmState.BOOT

    def _escalate(self, reason: str) -> FarmState:
        if self._cooldowns >= self.max_cooldowns:
            self.result.stop_reason = f"{self._cooldowns} sogumadan sonra hala sorun var: {reason}"
            logger.error("bot durdu: {}", self.result.stop_reason)
            return FarmState.STOP
        return FarmState.COOLDOWN

    def run(self, start: FarmState = FarmState.BOOT, max_transitions: int = 100_000) -> FarmResult:
        state = start
        while state != FarmState.STOP:
            if self.result.transitions >= max_transitions:
                self.result.stop_reason = f"{max_transitions} gecis siniri"
                break
            if self.stop_event.is_set():
                self.result.stop_reason = "durduruldu"
                break
            self.result.history.append(state)
            self.result.transitions += 1
            try:
                state = self._step(state)
            except OperatorNeeded as exc:
                self.ctx.telemetry.emit("hata", durum=state.value, mesaj=str(exc), gecici=exc.retryable)
                if exc.retryable:
                    logger.warning("gecici takilma: {}", exc)
                    state = self._escalate(str(exc))
                else:
                    logger.error("bot durdu: {}", exc)
                    self.result.stop_reason = str(exc)
                    state = FarmState.STOP
            except AllAccountsExhausted as exc:
                note("bot kapatılıyor: {}", exc, level="WARNING")
                self.result.stop_reason = "bütün hesaplar tükendi"
                state = FarmState.STOP
            except AccountExhausted as exc:
                state = self._exhausted(exc)
            except (TapNotAllowed, StopFarming) as exc:
                logger.error("bot durdu: {}", exc)
                self.result.stop_reason = str(exc)
                state = FarmState.STOP
            except (NavigationError, DeviceError) as exc:
                self._errors += 1
                self.result.errors += 1
                self.ctx.count("errors")
                self.ctx.telemetry.emit("hata", durum=state.value, mesaj=str(exc))
                logger.warning("{} durumunda hata ({}/{}): {}", state.value, self._errors, self.max_consecutive_errors, exc)
                if self._errors >= self.max_consecutive_errors:
                    state = self._escalate(f"art arda {self._errors} hata: {exc}")
                else:
                    state = FarmState.RECOVER
        self.result.history.append(FarmState.STOP)
        self.ctx.telemetry.session_end(self.result.stop_reason or "bot durdu")
        return self.result
