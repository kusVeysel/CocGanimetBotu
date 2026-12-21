"""Sistem notlari: `notlar/YYYY-MM-DD.md` dosyalarina uyari, hata ve onemli olaylar.

Konsol gunlugunun hepsi yazilmaz; yalnizca:
  - UYARI ve HATA seviyesindeki her satir,
  - `note(...)` ile bilerek not edilen bilgiler (kosu baslangici, hesap degisimi, durma nedeni, kosu ozeti).
Her gun icin ayri dosya; ayni gunun kosulari ayni dosyaya eklenir.
"""

from __future__ import annotations

import datetime as dt
import threading
from pathlib import Path

from loguru import logger

from cocganimetbotu.config import PROJECT_ROOT

NOTES_DIR = PROJECT_ROOT / "notlar"

_LABEL = {"WARNING": "UYARI", "ERROR": "HATA", "CRITICAL": "HATA", "SUCCESS": "BİLGİ", "INFO": "BİLGİ", "DEBUG": "AYRINTI"}


def note(message: str, *args, level: str = "INFO") -> None:
    """Konsola yazar ve notlara da ekler (seviyesi ne olursa olsun)."""
    logger.bind(note=True).opt(depth=1).log(level, message, *args)


def _wanted(record) -> bool:
    return record["level"].no >= logger.level("WARNING").no or bool(record["extra"].get("note"))


class NotesWriter:
    """loguru alicisi: kaydi gunun not dosyasina ekler."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._lock = threading.Lock()

    def path_for(self, day: dt.date) -> Path:
        return self.directory / f"{day:%Y-%m-%d}.md"

    def __call__(self, message) -> None:
        record = message.record
        when: dt.datetime = record["time"]
        label = _LABEL.get(record["level"].name, record["level"].name)
        text = str(record["message"]).replace("\n", "\n  ")
        line = f"- `{when:%H:%M:%S}` **{label}** {text}\n"
        exc = record["exception"]
        if exc is not None and exc.type is not None:
            line += f"  - istisna: `{exc.type.__name__}: {exc.value}`\n"
        self.append(when.date(), line)

    def append(self, day: dt.date, text: str) -> None:
        path = self.path_for(day)
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            new = not path.exists()
            with path.open("a", encoding="utf-8") as f:
                if new:
                    f.write(f"# CocGanimetBotu notları · {day:%Y-%m-%d}\n\n")
                f.write(text)


def setup_notes(directory: Path = NOTES_DIR) -> int:
    """Not alicisini ekler; loguru alici kimligini dondurur (logger.remove ile kaldirilabilir)."""
    return logger.add(NotesWriter(directory), level="DEBUG", filter=_wanted, format="{message}", catch=True)


def section(title: str, directory: Path = NOTES_DIR) -> None:
    """Not dosyasina bir kosu basligi ekler (konsola yazmaz)."""
    now = dt.datetime.now()
    NotesWriter(directory).append(now.date(), f"\n## {now:%H:%M:%S} · {title}\n\n")
