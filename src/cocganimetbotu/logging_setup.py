"""Konsol gunlugu (dosyaya yazilmaz): saat, seviye isareti, mesaj."""

from __future__ import annotations

import sys

from loguru import logger

_ICON = {
    "DEBUG": "<dim>·</dim>",
    "INFO": "<cyan>│</cyan>",
    "SUCCESS": "<green>✔</green>",
    "WARNING": "<yellow>▲</yellow>",
    "ERROR": "<red>✖</red>",
    "CRITICAL": "<red>✖</red>",
}
_TEXT = {"DEBUG": "dim", "SUCCESS": "green", "WARNING": "yellow", "ERROR": "red", "CRITICAL": "red"}


def _format(record) -> str:
    level = record["level"].name
    msg = "{message}" if level not in _TEXT else f"<{_TEXT[level]}>{{message}}</{_TEXT[level]}>"
    return f"<dim>{{time:HH:mm:ss}}</dim> {_ICON.get(level, ' ')} {msg}\n{{exception}}"


def setup_logging(verbose: bool = False) -> None:
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if verbose else "INFO", format=_format)
