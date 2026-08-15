"""Logging and console output helpers.

The tool prints human-readable progress on ``stdout`` (through the ``ok``,
``warn`` and ``fail`` helpers) and routes diagnostics to ``stderr`` through
the ``Logger``. ``--verbose`` turns on DEBUG output which shows every
command as it is executed.
"""

from __future__ import annotations

import shlex
import sys
from enum import IntEnum
from typing import List, Optional, Sequence


class Level(IntEnum):
    DEBUG = 10
    INFO = 20
    WARNING = 30
    ERROR = 40

    def __str__(self) -> str:
        return self.name.title()


_OK = "[OK]"
_WARN = "[WARN]"
_FAIL = "[FAIL]"


def format_command(args: Sequence[str]) -> str:
    """Render a command array as a shell-like line for logs and errors."""
    return " ".join(shlex.quote(str(a)) for a in args)


class Logger:
    """Minimal level-filtered logger writing to ``stderr``."""

    def __init__(self, verbosity: int = 0) -> None:
        self.verbosity = verbosity

    def _should_emit(self, level: Level) -> bool:
        if level >= Level.WARNING:
            return True
        if level == Level.INFO:
            return self.verbosity >= 0
        return self.verbosity > 0

    def _emit(self, level: Level, message: str) -> None:
        if not self._should_emit(level):
            return
        print(f"{level}: {message}", file=sys.stderr)

    def debug(self, message: str) -> None:
        self._emit(Level.DEBUG, message)

    def info(self, message: str) -> None:
        self._emit(Level.INFO, message)

    def warning(self, message: str) -> None:
        self._emit(Level.WARNING, message)

    def error(self, message: str) -> None:
        self._emit(Level.ERROR, message)


log = Logger()


def info(message: str) -> None:
    print(message)


def ok(message: str) -> None:
    print(f"{_OK} {message}")


def warn(message: str) -> None:
    print(f"{_WARN} {message}")


def fail(message: str) -> None:
    print(f"{_FAIL} {message}", file=sys.stderr)


def section(title: str) -> None:
    print(title)
    print("─" * len(title))


def ask(prompt: str, default: Optional[str] = None) -> str:
    """Prompt the user; returns the raw answer (stripped)."""
    if default:
        prompt = f"{prompt} [{default}] "
    answer = input(prompt).strip()
    return answer or (default or "")


def ask_yes_no(prompt: str, default: bool = True) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    answer = input(f"{prompt} {suffix} ").strip().lower()
    if not answer:
        return default
    return answer in ("y", "yes")


def choose(prompt: str, options: Sequence[str]) -> Optional[str]:
    """Present a numbered menu; returns the selected value or None on abort."""
    for index, option in enumerate(options, start=1):
        print(f"{index}. {option}")
    raw = ask(prompt)
    if not raw:
        return None
    if not raw.isdigit():
        return None
    index = int(raw)
    if index < 1 or index > len(options):
        return None
    return options[index - 1]


def pluralize(count: int, singular: str, plural: Optional[str] = None) -> str:
    if count == 1:
        return singular
    return plural or singular + "s"


def status_symbol(status) -> str:
    name = str(status).lower()
    if "ok" in name or status == "OK":
        return _OK
    if "warn" in name or status == "WARN":
        return _WARN
    return _FAIL
