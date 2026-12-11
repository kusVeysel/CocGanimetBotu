"""LDPlayer 9 yonetimi (`ldconsole.exe`).

Kurtarma merdiveninin 4. basamagi (emulatoru yeniden baslatma) ve `doctor`
kontrolleri bu sinifi kullanir.
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from loguru import logger

from cocganimetbotu.device.base import DeviceError

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True)
class LDInstance:
    index: int
    title: str
    top_hwnd: int
    bind_hwnd: int
    android_started: bool
    pid: int
    vbox_pid: int
    width: int
    height: int
    dpi: int

    @property
    def adb_serial(self) -> str:
        return f"emulator-{5554 + 2 * self.index}"


def parse_list2(text: str) -> list[LDInstance]:
    """`ldconsole list2` ciktisi: index,baslik,ust_hwnd,bagli_hwnd,android_acik,pid,vbox_pid,w,h,dpi"""
    out: list[LDInstance] = []
    for line in text.splitlines():
        parts = line.strip().split(",")
        if len(parts) < 10:
            continue
        # Baslik virgul icerebilir: sondan 7 alan sabit, bastan 1 alan sabit.
        head, tail = parts[0], parts[-8:]
        title = ",".join(parts[1:-8])
        try:
            out.append(
                LDInstance(
                    index=int(head),
                    title=title,
                    top_hwnd=int(tail[0]),
                    bind_hwnd=int(tail[1]),
                    android_started=tail[2] == "1",
                    pid=int(tail[3]),
                    vbox_pid=int(tail[4]),
                    width=int(tail[5]),
                    height=int(tail[6]),
                    dpi=int(tail[7]),
                )
            )
        except ValueError:
            logger.debug("list2 satiri ayristirilamadi: {}", line)
    return out


class LDPlayer:
    def __init__(self, install_dir: Path, index: int = 0) -> None:
        self.install_dir = install_dir
        self.index = index
        self.console = install_dir / "ldconsole.exe"

    @property
    def adb_path(self) -> Path:
        return self.install_dir / "adb.exe"

    def available(self) -> bool:
        return self.console.exists()

    def _run(self, *args: str, timeout: float = 60.0) -> str:
        if not self.available():
            raise DeviceError(f"ldconsole bulunamadi: {self.console}")
        res = subprocess.run(
            [str(self.console), *args],
            capture_output=True,
            timeout=timeout,
            creationflags=_NO_WINDOW,
        )
        # ldconsole yerel kod sayfasiyla yazar; baslik disinda ASCII'dir.
        return res.stdout.decode("utf-8", "replace")

    def instances(self) -> list[LDInstance]:
        return parse_list2(self._run("list2"))

    def instance(self) -> LDInstance | None:
        return next((i for i in self.instances() if i.index == self.index), None)

    def is_running(self) -> bool:
        return self._run("isrunning", "--index", str(self.index)).strip() == "running"

    def launch(self) -> None:
        logger.info("LDPlayer #{} baslatiliyor", self.index)
        self._run("launch", "--index", str(self.index))

    def quit(self) -> None:
        logger.info("LDPlayer #{} kapatiliyor", self.index)
        self._run("quit", "--index", str(self.index))

    def set_resolution(self, width: int, height: int, dpi: int) -> None:
        if self.is_running():
            raise DeviceError("cozunurluk yalnizca emulator kapaliyken degistirilebilir")
        self._run("modify", "--index", str(self.index), "--resolution", f"{width},{height},{dpi}")

    def wait_booted(self, is_booted: Callable[[], bool], timeout: float) -> None:
        """Android acilana ve `is_booted()` True donene kadar bekler."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            inst = self.instance()
            if inst and inst.android_started:
                try:
                    if is_booted():
                        return
                except Exception as e:
                    logger.debug("acilis kontrolu: {}", e)
            time.sleep(2.0)
        raise DeviceError(f"LDPlayer #{self.index} {timeout:.0f} sn icinde acilmadi")

    def restart(self, is_booted: Callable[[], bool], timeout: float) -> None:
        self.quit()
        end = time.monotonic() + 30
        while self.is_running() and time.monotonic() < end:
            time.sleep(1.0)
        self.launch()
        self.wait_booted(is_booted, timeout)
