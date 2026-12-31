"""Nastavení programu v uživatelské složce."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths

MAX_RECENT = 8


def config_dir() -> Path:
    """Složka s nastavením a vlastními materiály. ``STABILIZER_CONFIG`` ji přesměruje, třeba v testech."""
    own = os.environ.get("STABILIZER_CONFIG")
    if own:
        return Path(own)
    root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericConfigLocation)
    return Path(root) / "STABILIZER"


def materials_file() -> Path:
    return config_dir() / "materials.json"


class Settings:
    def __init__(self) -> None:
        self._store = QSettings(str(config_dir() / "settings.ini"), QSettings.Format.IniFormat)

    def text(self, key: str, default: str = "") -> str:
        return str(self._store.value(key, default))

    def flag(self, key: str, default: bool = True) -> bool:
        return self.text(key, "1" if default else "0") in ("1", "true")

    def set(self, key: str, value: str | bool) -> None:
        self._store.setValue(key, ("1" if value else "0") if isinstance(value, bool) else value)

    def raw(self, key: str):
        return self._store.value(key)

    def set_raw(self, key: str, value) -> None:
        self._store.setValue(key, value)

    def recent(self) -> list[str]:
        return [p for p in self.text("recent").split("|") if p]

    def add_recent(self, path: str) -> None:
        paths = [path, *(p for p in self.recent() if p != path)]
        self.set("recent", "|".join(paths[:MAX_RECENT]))
