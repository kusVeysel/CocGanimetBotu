"""Konfigurasyon semalari ve yukleyici.

Yukleme sirasi (sonraki oncekinin ustune birlesir):
    config/default.yaml -> config/local.yaml (varsa) -> config/profiles/<profil>.yaml -> overrides
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"


class _Strict(BaseModel):
    # Yazim hatalarini sessizce yutmamak icin bilinmeyen anahtarlar hata verir.
    model_config = ConfigDict(extra="forbid")


class DeviceConfig(_Strict):
    kind: Literal["adb", "fake"] = "adb"
    emulator: Literal["ldplayer", "none"] = "ldplayer"
    serial: str = "auto"
    adb_path: str = "auto"
    reference_resolution: tuple[int, int] = (1280, 720)
    capture: Literal["scrcpy", "screencap"] = "scrcpy"
    input: Literal["scrcpy", "adb"] = "scrcpy"
    tap_jitter: float = Field(0.004, ge=0.0, le=0.05)
    fake_scenario: Path | None = None


class LDPlayerConfig(_Strict):
    install_dir: Path = Path(r"C:\LDPlayer\LDPlayer9")
    index: int = Field(0, ge=0)
    boot_timeout_s: float = 180.0


class ScrcpyConfig(_Strict):
    version: str = "5.0.1"
    server_path: Path = Path("assets/bin/scrcpy-server-v5.0.1")
    sha256: str | None = None
    max_fps: int = Field(60, ge=1, le=240)
    video_bit_rate: int = Field(8_000_000, ge=100_000)
    max_size: int = Field(0, ge=0)
    video_encoder: str | None = None
    connect_timeout_s: float = 10.0


class GameConfig(_Strict):
    package: str = "com.supercell.clashofclans"


class PathsConfig(_Strict):
    runs_dir: Path = Path("runs")
    templates_dir: Path = Path("assets/templates")
    ui_registry: Path = Path("data/ui_registry.yaml")
    screens: Path = Path("data/screens.yaml")


class BotConfig(_Strict):
    # Botun dokunabilecegi cipalar. Listede olmayan bir cipaya dokunma girisimi hata verir;
    # yeni yetenekler (egitim, arama ...) ilgili fazda bu listeye bilincli olarak eklenir.
    tap_allowlist: list[str] = ["home.attack_button", "attack.army_button", "common.close_x"]
    poll_interval_s: float = Field(0.25, gt=0)
    transition_timeout_s: float = Field(6.0, gt=0)     # bir dokunmadan sonra beklenen ekran icin
    boot_timeout_s: float = Field(120.0, gt=0)         # logo/yukleme/indirme ekranlarinda en fazla bekleme
    unknown_grace_s: float = Field(4.0, ge=0)          # tanimsiz ekranda mudahale etmeden once bekleme
    max_back_presses: int = Field(2, ge=0)
    max_app_restarts: int = Field(2, ge=0)
    tap_spread_px: float = Field(10.0, ge=0, le=30)    # dugmeye dokunurken ortadan en fazla bu kadar (x ve y) kayma
    wait_jitter: float = Field(0.3, ge=0, le=1)        # her bekleme suresi bu oranda rastgele uzar (0.3: %100-%130)


class AttackConfig(_Strict):
    min_gold_elixir: int = Field(1_000_000, ge=0)     # kesifte altin+iksir en az bu kadar olmali
    min_dark: int = Field(0, ge=0)
    max_next: int = Field(60, ge=1)                   # bir arama oturumunda en fazla "Ileri"
    min_gold_reserve: int = Field(100_000, ge=0)      # altin bunun altina inerse arama yapilmaz
    min_read_confidence: float = Field(0.75, ge=0, le=1)
    # butun goblinler ve kahramanlar birakildiktan sonra bu araliktan rastgele bir sure beklenip teslim olunur (sn)
    end_after_deploy_s: tuple[float, float] = (7.0, 10.0)
    max_battle_s: float = Field(185.0, gt=0)
    stop_when_full_attacks: int = Field(2, ge=0)      # altin+iksir bu kadar saldiridir eklenmiyorsa dur (0: kapali)
    # Konuslandirma sureleri: hepsi [en az, en cok] araligi; her dokunusta/grupta rastgele secilir.
    deploy_press_ms: tuple[float, float] = (20.0, 35.0)    # goblin birakma dokunusunun basili kalma suresi
    deploy_tap_gap_s: tuple[float, float] = (0.03, 0.06)   # iki goblin dokunusu arasi
    deploy_group_s: tuple[float, float] = (0.2, 0.35)      # her goblin grubundan sonra (sayac kontrolu oncesi)
    deploy_chunk: tuple[int, int] = (8, 12)                # bir gruptaki goblin dokunusu
    deploy_probe_chunk: tuple[int, int] = (3, 5)           # kenarda birlik cikmazken deneme grubu
    deploy_tail_chunk: tuple[int, int] = (2, 4)            # paylar bitip kart bosalmadiysa kalan gruplar
    hero_settle_s: tuple[float, float] = (0.5, 0.8)        # kahraman birakildiktan sonra kontrol oncesi
    ability_delay_s: tuple[float, float] = (0.8, 1.4)      # kahramanlar birakildiktan sonra ozellikler oncesi
    card_spread_px: float = Field(10.0, ge=0, le=30)       # karta dokunurken ortadan en fazla bu kadar kayma

    @field_validator("end_after_deploy_s", "deploy_press_ms", "deploy_tap_gap_s", "deploy_group_s", "deploy_chunk",
                     "deploy_probe_chunk", "deploy_tail_chunk", "hero_settle_s", "ability_delay_s")
    @classmethod
    def _range(cls, v, info):
        if not 0 <= v[0] <= v[1]:
            raise ValueError(f"{info.field_name}: [en az, en cok] olmali, 0 <= en az <= en cok")
        return v


class AccountsConfig(_Strict):
    """Oyun ici hesap degistirme (orchestration/accounts.py).

    Koydeki altin VEYA iksir `switch_at`e ulasinca siradaki hesaba gecilir; girilen hesap da doluysa yine gecilir.
    Butun hesaplar doluysa not birakilip bot durdurulur.

    Hesaplar ayarlara yazilmaz: bot Supercell ID listesini kendisi gezer, her satirin ad goruntusunu `store`
    klasorune (git'e girmez) hesap1.png, hesap2.png... olarak kaydeder ve hesaplari bu goruntulerle tanir.
    Liste, kullanici istediginde ya da kayit yoksa yeniden okunur; yoksa kayitli goruntuler kullanilir.
    """

    enabled: bool = False
    switch_at: int = Field(20_000_000, ge=1)
    switch_on_storage_full: bool = True   # "depolar dolu" (ganimet koye eklenmiyor) da hesap degistirir
    store: Path = Path("hesaplar")        # bulunan hesaplarin ad goruntuleri (kisisel bilgi: .gitignore'da)


class TelemetryConfig(_Strict):
    """Hesap verileri (telemetry.py): her hesap icin oturumlar, dokunuslar, saldirilar ve grafikli rapor.
    `dir` git'e girmez (.gitignore)."""

    enabled: bool = True
    dir: Path = Path("hesap_verileri")


class AppConfig(_Strict):
    device: DeviceConfig = DeviceConfig()
    ldplayer: LDPlayerConfig = LDPlayerConfig()
    scrcpy: ScrcpyConfig = ScrcpyConfig()
    game: GameConfig = GameConfig()
    paths: PathsConfig = PathsConfig()
    bot: BotConfig = BotConfig()
    attack: AttackConfig = AttackConfig()
    accounts: AccountsConfig = AccountsConfig()
    telemetry: TelemetryConfig = TelemetryConfig()

    def resolve(self, path: Path) -> Path:
        """Goreli yollari proje kokune gore cozer."""
        return path if path.is_absolute() else PROJECT_ROOT / path


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: kok eleman bir sozluk olmali")
    return data


def load_config(
    path: Path | None = None,
    profile: str | None = None,
    overrides: dict[str, Any] | None = None,
) -> AppConfig:
    data = _read_yaml(path or CONFIG_DIR / "default.yaml")
    local = CONFIG_DIR / "local.yaml"
    if path is None and local.exists():
        data = deep_merge(data, _read_yaml(local))
    if profile:
        data = deep_merge(data, _read_yaml(CONFIG_DIR / "profiles" / f"{profile}.yaml"))
    if overrides:
        data = deep_merge(data, overrides)
    return AppConfig.model_validate(data)
