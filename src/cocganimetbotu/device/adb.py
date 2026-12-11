"""ADB sunucusu ve seri numarasi cozumleme.

LDPlayer kendi `adb.exe`sini kullanir. Farkli surumdeki iki adb istemcisi ayni
sunucuyu birbirine kapattirir ("adb server version doesn't match"), bu yuzden
adbutils de ayni adb.exe'ye yonlendirilir (`ADBUTILS_ADB_PATH`).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from loguru import logger

from cocganimetbotu.config import AppConfig
from cocganimetbotu.device.base import DeviceError

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ADB_PORT = 5037


def resolve_adb_path(cfg: AppConfig) -> Path:
    if cfg.device.adb_path != "auto":
        path = Path(cfg.device.adb_path)
        if not path.exists():
            raise DeviceError(f"adb bulunamadi: {path}")
        return path
    if cfg.device.emulator == "ldplayer":
        ld_adb = cfg.ldplayer.install_dir / "adb.exe"
        if ld_adb.exists():
            return ld_adb
    found = shutil.which("adb")
    if found:
        return Path(found)
    raise DeviceError("adb bulunamadi: device.adb_path ayarini verin ya da adb'yi PATH'e ekleyin")


def prepare_adb(cfg: AppConfig):
    """adb sunucusunu dogru adb.exe ile baslatir ve bir AdbClient dondurur."""
    adb_path = resolve_adb_path(cfg)
    os.environ["ADBUTILS_ADB_PATH"] = str(adb_path)
    from adbutils import AdbClient  # ortam degiskeni ayarlandiktan sonra

    subprocess.run([str(adb_path), "start-server"], capture_output=True, timeout=30, creationflags=_NO_WINDOW)
    return AdbClient(host="127.0.0.1", port=ADB_PORT, socket_timeout=30), adb_path


def candidate_serials(cfg: AppConfig) -> list[str]:
    if cfg.device.serial != "auto":
        return [cfg.device.serial]
    if cfg.device.emulator == "ldplayer":
        i = cfg.ldplayer.index
        return [f"emulator-{5554 + 2 * i}", f"127.0.0.1:{5555 + 2 * i}"]
    return []


def online_serials(client) -> list[str]:
    return [d.serial for d in client.list() if d.state == "device"]


def resolve_serial(cfg: AppConfig, client) -> str:
    candidates = candidate_serials(cfg)
    online = online_serials(client)
    for serial in candidates:
        if serial in online:
            return serial
    for serial in candidates:
        if ":" in serial:
            try:
                logger.debug("adb connect {}", serial)
                client.connect(serial, timeout=5)
            except Exception as e:
                logger.debug("adb connect basarisiz: {}", e)
    online = online_serials(client)
    for serial in candidates:
        if serial in online:
            return serial
    if not candidates and len(online) == 1:
        return online[0]
    raise DeviceError(
        f"cihaz bulunamadi. Aranan: {candidates or 'herhangi biri'}, bagli: {online or 'yok'}. "
        "Emulator acik mi? LDPlayer ayarlarinda 'ADB hata ayiklama: yerel baglanti' acik olmali."
    )
