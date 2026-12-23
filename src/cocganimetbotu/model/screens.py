"""Oyun ekranlari ve onlari taniyan cipa kurallari (`data/screens.yaml`)."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, model_validator


class Screen(StrEnum):
    UNKNOWN = "unknown"
    SUPERCELL_LOGO = "supercell_logo"
    LOADING = "loading"
    HOME = "home"
    ATTACK_MENU = "attack_menu"
    ARMY_PANEL = "army_panel"
    ARMY_ATTACK = "army_attack"          # "Eslesme Bul" sonrasi ordu paneli ("Saldir!" dugmeli)
    SEARCHING = "searching"              # bulut ekrani: rakip araniyor
    SCOUTING = "scouting"                # kesif: 30 sn, "Ileri" dugmesi
    BATTLE = "battle"                    # savas: "Toplam Hasar"
    SURRENDER_CONFIRM = "surrender_confirm"  # "Teslim olalim mi?" penceresi
    BATTLE_RESULT = "battle_result"      # "Kazancin" + "Eve Don"
    REWARD_CHEST = "reward_chest"        # "Dokun!" odul sandigi (kullanici izni: acilabilir)
    REWARD_CHOICE = "reward_choice"      # odul secme kartlari: basparmakli (onerilen) karta dokunulur
    REWARD_ITEM = "reward_item"          # sandiktan cikan odul, "Devam et"
    CONNECTION_LOST = "connection_lost"  # "Baglanti koptu ... TEKRAR DENE" (kurtarma basina tek dokunus)
    # Hesap degistirme (orchestration/accounts.py) ve koy ustunde acilan pencereler
    PROFILE_POPUP = "profile_popup"      # sol ustteki profil: sekmeli pencere (Profilim ... Ayarlar)
    SETTINGS = "settings"                # profil penceresinin Ayarlar sekmesi: Supercell ID + degistir dugmesi
    ACCOUNT_LIST = "account_list"        # Supercell ID "ID DEGISTIR" listesi
    WELCOME_BACK = "welcome_back"        # hesaba girince: "Tekrar hos geldin, Sef!" + Tamam
    STAR_BONUS = "star_bonus"            # gunun ilk 5 yildizindan sonra: "Yildiz Bonusu alindi!" + yesil "Al"
    POPUP = "popup"                      # koyun ustunde kirmizi X'li herhangi bir pencere (etkinlik, bina bilgisi ...)
    # Oyun disi ekranlar (Google Play / LDPlayer)
    PLAY_UPDATE = "play_update"
    PLAY_DOWNLOADING = "play_downloading"
    LD_AD = "ld_ad"


# Oyunun kendi arayuzu; bunlardan birindeysek oyun calisiyor ve tepki veriyor demektir.
GAME_SCREENS = frozenset({
    Screen.HOME, Screen.ATTACK_MENU, Screen.ARMY_PANEL, Screen.ARMY_ATTACK, Screen.SCOUTING, Screen.BATTLE,
    Screen.SURRENDER_CONFIRM, Screen.BATTLE_RESULT,
})
# Beklenince kendiliginden gecen ekranlar.
TRANSIENT_SCREENS = frozenset({Screen.SUPERCELL_LOGO, Screen.LOADING, Screen.PLAY_DOWNLOADING, Screen.SEARCHING})


class ScreenRule(BaseModel):
    """Bir ekranin taninma kosulu.

    all_of : hepsi eslesmeli
    any_of : en az biri eslesmeli (bossa kosul yok)
    none_of: hicbiri eslesmemeli
    priority: birden fazla ekran eslesirse yuksek oncelik kazanir (ust katmandaki paneller daha yuksek)
    """

    model_config = ConfigDict(extra="forbid")

    all_of: list[str] = []
    any_of: list[str] = []
    none_of: list[str] = []
    priority: int = 0

    @model_validator(mode="after")
    def _non_empty(self) -> ScreenRule:
        if not self.all_of and not self.any_of:
            raise ValueError("all_of ya da any_of bos olamaz")
        return self

    def anchors(self) -> set[str]:
        return set(self.all_of) | set(self.any_of) | set(self.none_of)


class ScreenDefs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    screens: dict[Screen, ScreenRule]

    @model_validator(mode="after")
    def _no_unknown(self) -> ScreenDefs:
        if Screen.UNKNOWN in self.screens:
            raise ValueError("'unknown' icin kural tanimlanamaz; hicbir kural eslesmezse kendiliginden secilir")
        return self

    @classmethod
    def load(cls, path: Path) -> ScreenDefs:
        with path.open(encoding="utf-8") as f:
            return cls.model_validate(yaml.safe_load(f) or {})

    def anchors(self) -> set[str]:
        return set().union(*(r.anchors() for r in self.screens.values())) if self.screens else set()
