"""Harici ikili dosyalarin indirilmesi ve dogrulanmasi."""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path

from loguru import logger

from cocganimetbotu.config import AppConfig


def scrcpy_server_url(version: str) -> str:
    return f"https://github.com/Genymobile/scrcpy/releases/download/v{version}/scrcpy-server-v{version}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def scrcpy_server_ok(cfg: AppConfig) -> bool:
    path = cfg.resolve(cfg.scrcpy.server_path)
    if not path.exists():
        return False
    return not cfg.scrcpy.sha256 or sha256_file(path) == cfg.scrcpy.sha256.lower()


def ensure_scrcpy_server(cfg: AppConfig, force: bool = False) -> Path:
    dst = cfg.resolve(cfg.scrcpy.server_path)
    if not force and scrcpy_server_ok(cfg):
        return dst
    url = scrcpy_server_url(cfg.scrcpy.version)
    logger.info("indiriliyor: {}", url)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "cocganimetbotu-fetch-deps"})
    with urllib.request.urlopen(req, timeout=60) as resp, tmp.open("wb") as f:
        while chunk := resp.read(1 << 16):
            f.write(chunk)
    digest = sha256_file(tmp)
    expected = (cfg.scrcpy.sha256 or "").lower()
    if expected and digest != expected:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"SHA-256 uyusmuyor: beklenen {expected}, gelen {digest}")
    if not expected:
        logger.warning("scrcpy.sha256 tanimli degil; indirilen dosyanin ozeti: {}", digest)
    tmp.replace(dst)
    return dst
