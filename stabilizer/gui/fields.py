"""Vstupní pole."""
from __future__ import annotations

import re
from collections.abc import Callable

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence, QWheelEvent
from PySide6.QtWidgets import QComboBox, QLineEdit, QWidget


def mark_invalid(field: QWidget, message: str | None) -> None:
    """Orámuje pole a vysvětlí chybu v bublině; ``None`` označení zruší."""
    field.setProperty("invalid", bool(message))
    field.setToolTip(message or "")
    field.style().unpolish(field)
    field.style().polish(field)


class CommitField(QLineEdit):
    """Změnu potvrdí Enter nebo opuštění pole. Odmítnutý text zůstane označený k opravě."""

    marked = Signal()                        # text přibyl mezi odmítnuté, nebo z nich zmizel

    def __init__(self, commit: Callable[[str], str | None], parent: QWidget | None = None):
        super().__init__(parent)
        self._commit = commit
        self._shown = ""                     # hodnota v modelu
        self._rejected = False
        self._busy = False
        self.is_retired = False
        self.editingFinished.connect(self.submit)

    @property
    def is_pending(self) -> bool:
        """V poli je něco jiného než v modelu."""
        return self.text().strip() != self._shown.strip()

    @property
    def is_rejected(self) -> bool:
        """V poli je text, který model nepřijal."""
        return self._rejected and self.is_pending

    def show_text(self, text: str) -> None:
        """Ukáže hodnotu z modelu. Rozepsaný text nechá být, dokud se hodnota pod ním nezmění."""
        if text != self._shown or not (self.is_pending or self._busy):
            self._force(text)

    def _force(self, text: str) -> None:
        was, self._shown, self._rejected = self._rejected, text, False
        if self.text() != text:
            self.setText(text)
            self.setCursorPosition(0)
        mark_invalid(self, None)
        if was:
            self.marked.emit()

    def revert(self) -> None:
        self._force(self._shown)

    def submit(self) -> None:
        if self._busy or self.is_retired:
            return
        if not self.is_pending:
            if self._rejected:
                self.revert()
            return
        self._busy = True                    # model během změny pole sám překresluje
        try:
            error = self._commit(self.text().strip())
        finally:
            self._busy = False
        if error:
            self._rejected = True
            mark_invalid(self, error)
            self.marked.emit()
        elif self.is_pending:
            self.revert()                    # model hodnotu upravil na tu, kterou už měl

    def retire(self) -> None:
        """Pole nahrazené jiným už nesmí nic zapsat, ani když při mizení ztratí kurzor."""
        self.is_retired = True
        self.blockSignals(True)

    def event(self, e: QEvent) -> bool:
        """Zpět a Znovu patří poli jen při psaní, jinak celému zadání."""
        if e.type() == QEvent.Type.ShortcutOverride and not self.is_pending and (
                e.matches(QKeySequence.StandardKey.Undo)
                or e.matches(QKeySequence.StandardKey.Redo) and not self.isRedoAvailable()):
            e.ignore()
            return False
        return super().event(e)

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.revert()
            self.selectAll()
            return
        super().keyPressEvent(e)


class ChoiceBox(QComboBox):
    """Výběr, který kolečko myši nepřepne. Událost propadne dál, takže se panel pod kurzorem posouvá."""

    def wheelEvent(self, e: QWheelEvent) -> None:
        e.ignore()


def number_from(text: str) -> float:
    """Číslo s desetinnou tečkou nebo čárkou; mezery mezi tisíci nevadí."""
    value = float(text.replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace(",", "."))
    if not abs(value) <= 1e9:                    # i nan
        raise ValueError(text)
    return value


def force_from(text: str) -> float:
    """Síla. ``150,000`` může být 150 i 150 tisíc, proto se nepřijme."""
    if re.fullmatch(r"[+-]?[1-9]\d{0,2}([.,]\d{3})+", text.strip()):
        raise ValueError(text)
    return number_from(text)


def number_text(value: float) -> str:
    return f"{value:.10g}"
