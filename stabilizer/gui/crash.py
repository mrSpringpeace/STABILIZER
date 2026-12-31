"""Neočekávaná chyba: místo tichého pokračování ji program ukáže a zapíše."""
from __future__ import annotations

import platform
import sys
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from .. import __version__
from ..i18n import tr
from .settings import config_dir

BIGGEST = 500_000        # větší záznam začne znovu [B]


def log_file() -> Path:
    return config_dir() / "errors.log"


def write_log(text: str) -> bool:
    try:
        path = log_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        fresh = not path.exists() or path.stat().st_size > BIGGEST
        with path.open("w" if fresh else "a", encoding="utf-8") as f:
            f.write(text + "\n")
        return True
    except OSError:
        return False


class CrashReport:
    """Hlásí každou chybu jednou; opakovaná, třeba při překreslování, už další okno neotevře."""

    def __init__(self) -> None:
        self.seen: set[str] = set()

    def __call__(self, kind, error, trace) -> None:
        if issubclass(kind, KeyboardInterrupt):
            sys.__excepthook__(kind, error, trace)
            return
        text = "".join(traceback.format_exception(kind, error, trace))
        last = "".join(traceback.format_tb(trace)[-1:]) + kind.__name__
        if last in self.seen:
            return
        self.seen.add(last)
        head = f"{datetime.now():%Y-%m-%d %H:%M:%S}  STABILIZER {__version__}  {platform.platform()}\n"
        logged = write_log(head + text)
        if sys.stderr:
            sys.stderr.write(text)
        if QApplication.instance():              # až po návratu z rozdělané události
            QTimer.singleShot(0, lambda: self.show(head + text, logged))

    def show(self, details: str, logged: bool) -> None:
        box = QMessageBox(QMessageBox.Icon.Critical, "STABILIZER", tr("V programu nastala neočekávaná chyba."),
                          parent=QApplication.activeWindow())
        note = tr("Výsledky mohou být neúplné. Uložte si zadání pod jiným jménem a program spusťte znovu.")
        if logged:
            note += "\n\n" + tr("Podrobnosti jsou v souboru {path}.", path=log_file())
        box.setInformativeText(note)
        box.setDetailedText(details)
        box.exec()


def install() -> None:
    sys.excepthook = CrashReport()
