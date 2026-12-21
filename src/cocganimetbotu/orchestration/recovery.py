"""Kurtarma merdiveni: oyunu bilinen bir oyun ekranina geri getirir.

Basamaklar (README §7.3):
  1. Oyun ekranindaysak (koy, savas menusu, ordu paneli) bitti.
  2. Gecici ekranlar (Supercell logosu, yukleme, Play indirmesi): bekle; boot_timeout asilirsa uygulamayi yeniden baslat.
  3. Google Play "Guncelleme var": dokunmadan dur, operatore haber ver.
  4. LDPlayer reklam penceresi: yalnizca BACK (reklama asla dokunulmaz).
  4b. "Dokun!" odul sandigi: sandiga dokun (birkac kez), cikan odulde "Devam et".
  5. Tanimsiz ekran: oyun on planda degilse baslat; degilse unknown_grace kadar bekle,
     sonra BACK (en fazla max_back_presses), sonra uygulamayi yeniden baslat (en fazla max_app_restarts).
  6. Hala olmadiysa OperatorNeeded.
  Koy ustundeki pencereler (duyuru, bina bilgisi, "Tekrar hos geldin") ve yarim kalan hesap degistirme ekranlari
  X ya da "Tamam" ile kapatilir (en fazla MAX_POPUP_CLOSES).
  Baglanti koptu: TEKRAR DENE'ye kurtarma basina bir kez dokunulur; duzelmezse retryable OperatorNeeded
  (FarmBot sogumaya gecer: oyunu kapatir, bekler, yeniden dener).
"""

from __future__ import annotations

from loguru import logger

from cocganimetbotu.model.screens import GAME_SCREENS, TRANSIENT_SCREENS, Screen
from cocganimetbotu.orchestration.context import BotContext, Observation, OperatorNeeded

CHEST_POINT = (0.489, 0.472)   # sandigin ortasi (1280x720'de 626, 340)
MAX_CHEST_TAPS = 12            # sandik 4 dokunusta acilir; fazlasi bir terslik demek
MAX_RETRY_TAPS = 1             # "Baglanti koptu": kurtarma basina bir kez TEKRAR DENE, duzelmezse soguma
RETRY_WAIT_S = 5.0             # yeniden baglanma / yukleme icin bekleme
MAX_POPUP_CLOSES = 8           # art arda acilan duyurular icin pay; fazlasi bir terslik demek


class Recovery:
    def __init__(self, ctx: BotContext) -> None:
        self.ctx = ctx

    def _restart_app(self, restarts: int) -> int:
        if restarts >= self.ctx.cfg.max_app_restarts:
            raise OperatorNeeded(f"oyun {restarts} kez yeniden baslatildi ama bilinen bir ekrana donmedi", retryable=True)
        logger.warning("oyun yeniden baslatiliyor ({}/{})", restarts + 1, self.ctx.cfg.max_app_restarts)
        self.ctx.count("app_restarts")
        self.ctx.device.stop_app()
        self.ctx.wait(2.0)
        self.ctx.device.start_app()
        return restarts + 1

    @staticmethod
    def _close_anchor(obs: Observation) -> str | None:
        """Bu ekrani kapatan dugme (X / Tamam); kapatilacak bir pencere degilse None."""
        s = obs.screen
        if s == Screen.POPUP:
            m = obs.cls.matches
            return max(("popup.close_x", "popup.close_x_info"), key=lambda a: m[a].score)
        return {
            Screen.WELCOME_BACK: "popup.welcome_ok",
            Screen.PROFILE_POPUP: "profile.close_x",
            Screen.SETTINGS: "profile.close_x",
            Screen.ACCOUNT_LIST: "account_list.close_x",
        }.get(s)

    def recover(self) -> Observation:
        ctx, cfg = self.ctx, self.ctx.cfg
        ctx.count("recoveries")
        backs = ad_backs = restarts = chest_taps = retry_taps = closes = 0
        transient_since: float | None = None
        unknown_since: float | None = None
        while True:
            obs = ctx.observe()
            s = obs.screen
            now = ctx.clock()
            if s in GAME_SCREENS:
                return obs

            if s == Screen.CONNECTION_LOST:
                # Kullanici izni (2026-11-30): TEKRAR DENE'ye tek dokunus. 2026-12-12: duzelmezse durmak yerine
                # sogumaya gecilir (kisa internet kesintisi uzun kosuyu bitirmesin).
                if retry_taps >= MAX_RETRY_TAPS:
                    raise OperatorNeeded(f"oyunun sunucu baglantisi koptu; 'TEKRAR DENE' {retry_taps} dokunusta "
                                         "duzelmedi (internet / sunucu bakimi?)", retryable=True)
                logger.warning("sunucu baglantisi koptu: 'TEKRAR DENE'ye dokunuluyor")
                ctx.count("reconnects")
                ctx.tap_anchor("dialog.retry_button", obs)
                retry_taps += 1
                unknown_since = None
                ctx.wait(RETRY_WAIT_S)
                continue

            if s == Screen.PLAY_UPDATE:
                raise OperatorNeeded("Google Play oyun guncellemesi istiyor; guncellemeyi elle onaylayin")

            if s in TRANSIENT_SCREENS:
                unknown_since = None
                transient_since = transient_since if transient_since is not None else now
                if now - transient_since > cfg.boot_timeout_s:
                    logger.warning("{} ekrani {:.0f} sn'dir gecmiyor", s.value, now - transient_since)
                    restarts = self._restart_app(restarts)
                    transient_since = None
                else:
                    ctx.wait(1.0)
                continue
            transient_since = None

            if s == Screen.LD_AD:
                if ad_backs >= cfg.max_back_presses:
                    raise OperatorNeeded("LDPlayer reklam penceresi BACK ile kapanmadi; elle kapatin")
                logger.info("LDPlayer reklami BACK ile kapatiliyor")
                ctx.press("BACK")
                ad_backs += 1  # tanimsiz ekran BACK'lerinden ayri: onlar reklamin hakkini yemesin
                ctx.wait(1.0)
                continue

            if s == Screen.REWARD_CHEST:
                if chest_taps >= MAX_CHEST_TAPS:
                    raise OperatorNeeded(f"odul sandigi {chest_taps} dokunusta acilmadi; elle bakin")
                if chest_taps == 0:
                    logger.info("odul sandigi aciliyor")
                ctx.tap_point("reward.chest", CHEST_POINT)
                chest_taps += 1
                unknown_since = None
                ctx.wait(0.8)
                continue

            if s == Screen.REWARD_ITEM:
                logger.info("sandik odulu alindi, devam ediliyor")
                ctx.count("reward_chests")
                ctx.tap_anchor("reward.continue_button", obs)
                unknown_since = None
                ctx.wait(1.5)
                continue

            close = self._close_anchor(obs)
            if close is not None:
                # Koy ustundeki pencereler (duyuru, bina bilgisi, karsilama) ve yarim kalan hesap degistirme ekranlari:
                # yalnizca X ya da "Tamam" (satin alma / "Hadi!" dugmelerine asla dokunulmaz).
                if closes >= MAX_POPUP_CLOSES:
                    raise OperatorNeeded(f"{closes} pencere kapatıldı ama köye dönülemedi ({s.value})", retryable=True)
                logger.info("{} ekranı kapatılıyor", s.value)
                ctx.count("popups_closed")
                ctx.tap_anchor(close, obs)
                closes += 1
                unknown_since = None
                ctx.wait(1.0)
                continue

            # Tanimsiz ekran
            if not ctx.device.app_in_foreground():
                logger.info("oyun on planda degil, baslatiliyor")
                ctx.count("app_starts")
                ctx.device.start_app()
                unknown_since = None
                ctx.wait(2.0)
                continue
            unknown_since = unknown_since if unknown_since is not None else now
            if now - unknown_since < cfg.unknown_grace_s:
                ctx.wait(cfg.poll_interval_s * 2)
                continue
            if backs < cfg.max_back_presses:
                logger.info("tanimsiz ekran, BACK deneniyor ({}/{})", backs + 1, cfg.max_back_presses)
                ctx.press("BACK")
                backs += 1
                unknown_since = None
                ctx.wait(1.0)
                continue
            restarts = self._restart_app(restarts)
            backs = 0
            unknown_since = None
