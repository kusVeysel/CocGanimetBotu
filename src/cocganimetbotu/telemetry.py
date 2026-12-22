"""Hesap verileri: botun her hesapta ne yaptigi, hesap basina olay kaydi olarak (`hesap_verileri/`).

Oyunun sunucusunun bir oyuncu hakkinda gorebildigi seyleri hesap basina kaydeder: oturumlar (oyunun acik
kaldigi sureler), her dokunus (ne, nereye, ne kadar basili, ne zaman), surukleme, tus, ekran gecisleri,
saldirilar (arama, konuslandirma, savas sureleri, ganimet, kenar dagilimi, kahramanlar), koy kaynaklari,
hesap degisimleri, hatalar ve sogumalar.

    hesap_verileri/
        hesap1/
            olaylar/2026-12-23.jsonl    her satir bir olay: {"t": unix zamani, "k": tur, ...}
            rapor.html                  grafikli ozet (cocganimetbotu report ya da kosu sonunda)
            ozet.json                   raporun sayilari
        hesap2/ ...
        index.html                      hesaplarin karsilastirmasi

Klasor git'e girmez (.gitignore): hesaplarin oyun ici davranisi kisisel veridir. Hesap adi olarak yalnizca
botun verdigi `hesapN` kullanilir.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable, TextIO

UNKNOWN_ACCOUNT = "bilinmeyen_hesap"
SAFE_NAME = re.compile(r"[^a-z0-9_]+")


def account_dir_name(name: str | None) -> str:
    """Hesap klasoru adi: `hesapN` gibi; bilinmiyorsa `bilinmeyen_hesap`."""
    if not name:
        return UNKNOWN_ACCOUNT
    return SAFE_NAME.sub("_", name.lower()).strip("_") or UNKNOWN_ACCOUNT


class Telemetry:
    """Hesap basina olay kaydi. `root` None ise hicbir sey yazmaz (testler, kayit kapali)."""

    def __init__(self, root: Path | None, now: Callable[[], float] = time.time) -> None:
        self.root = root
        self.now = now
        self.account: str = UNKNOWN_ACCOUNT
        self.in_session = False
        self._session_t0 = 0.0
        self._file: TextIO | None = None
        self._file_key: tuple[str, str] | None = None
        self.touched: set[str] = set()          # bu kosuda olay yazilan hesaplar

    @classmethod
    def disabled(cls) -> Telemetry:
        return cls(None)

    @property
    def enabled(self) -> bool:
        return self.root is not None

    # -- yazma ------------------------------------------------------------

    def _handle(self, t: float) -> TextIO:
        day = time.strftime("%Y-%m-%d", time.localtime(t))
        key = (self.account, day)
        if self._file is None or self._file_key != key:
            self._close_file()
            folder = self.root / self.account / "olaylar"
            folder.mkdir(parents=True, exist_ok=True)
            self._file = (folder / f"{day}.jsonl").open("a", encoding="utf-8")
            self._file_key = key
        return self._file

    def _close_file(self) -> None:
        if self._file is not None:
            self._file.close()
        self._file = None
        self._file_key = None

    def emit(self, kind: str, **data: Any) -> None:
        """Acik hesabin kaydina bir olay ekler."""
        if self.root is None:
            return
        t = self.now()
        row = {"t": round(t, 3), "k": kind}
        row.update({k: v for k, v in data.items() if v is not None})
        f = self._handle(t)
        f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
        f.flush()
        self.touched.add(self.account)

    def close(self, reason: str = "bot durdu") -> None:
        self.session_end(reason)
        self._close_file()

    # -- oturum ve hesap ----------------------------------------------------

    def session_start(self, reason: str) -> None:
        """Oyun acik ve hesap kullaniliyor (acilis, hesaba gecis, sogumadan donus)."""
        if self.in_session:
            return
        self.in_session = True
        self._session_t0 = self.now()
        self.emit("oturum_basladi", neden=reason)

    def session_end(self, reason: str) -> None:
        if not self.in_session:
            return
        self.emit("oturum_bitti", neden=reason, sure_s=round(self.now() - self._session_t0, 1))
        self.in_session = False

    def set_account(self, name: str | None, reason: str = "hesap değişimi") -> None:
        """Acik hesap degisti: eski hesabin oturumu kapanir, yenisininki baslar. Ayni hesapsa bir sey olmaz.

        Bot acilista hesabi bilmiyorsa olaylar once `bilinmeyen_hesap`a yazilir; hesap ogrenilince (hesap
        degismeden) oturum yeni hesapta surer."""
        folder = account_dir_name(name)
        if folder == self.account:
            return
        was_unknown = self.account == UNKNOWN_ACCOUNT
        running = self.in_session
        if running and not was_unknown:
            self.session_end(reason)
        elif running:
            self.emit("hesap_belirlendi", hesap=folder)
            self.in_session = False
        self.account = folder
        if running:
            self.session_start(reason if not was_unknown else "açılış")


def load_events(folder: Path) -> list[dict]:
    """Bir hesap klasorundeki butun olaylar (zamana gore)."""
    rows: list[dict] = []
    for f in sorted((folder / "olaylar").glob("*.jsonl")):
        with f.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue            # yarim yazilmis son satir (bot kapanirken)
    rows.sort(key=lambda r: r.get("t", 0))
    return rows
