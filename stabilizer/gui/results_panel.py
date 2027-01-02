"""Výsledky dílu: stavy, kontroly vybraného stavu a proč něco není posouzené."""
from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..calc.result import BAD, OK, Check, PartResult
from ..i18n import say, tr
from ..labels import ASSUMED, TRACKS, rf_text, state_text
from ..model.project import ROUNDED
from .input_panel import plain_table
from .session import Session

COLORS = {"ok": "ok_fg", "bad": "danger_fg", "beyond": "attn_fg", "open": "attn_fg"}


def verdict(result: PartResult) -> tuple[str, str]:
    """Stav ``ok`` / ``bad`` / ``open`` a věta k němu."""
    rf = rf_text(result.governing[1].rf if result.governing else None)
    if result.state == OK:
        return "ok", tr("Min. RF {rf}, spočítané kontroly vyhovují", rf=rf)
    if result.state == BAD:
        return "bad", tr("Min. RF {rf}, nevyhovuje", rf=rf)
    return "open", tr("Posouzení není úplné, nejmenší spočítané RF {rf}", rf=rf)


class ResultsPanel(QWidget):
    def __init__(self, session: Session, colors: dict, ready: Callable[[], bool] = lambda: True,
                 stale: Callable[[], bool] = lambda: False):
        super().__init__()
        self.session, self.colors, self._ready, self._stale = session, colors, ready, stale
        self.setMinimumWidth(330)
        box = QVBoxLayout(self)
        box.setContentsMargins(8, 6, 8, 8)
        head = QHBoxLayout()
        head.addWidget(QLabel(tr("Výsledky"), objectName="groupTitle"), 1)
        copy = QPushButton(tr("Kopírovat"))
        copy.setToolTip(tr("Zkopíruje RF všech dílů a stavů do schránky, třeba pro Excel."))
        copy.clicked.connect(lambda _=False: self.copy())
        head.addWidget(copy)
        box.addLayout(head)
        self.badge = QLabel(objectName="verdict")
        self.badge.setWordWrap(True)
        box.addWidget(self.badge)

        self.cases = plain_table(3)
        self.cases.setHorizontalHeaderLabels([tr("Stav"), tr("Min. RF"), tr("Rozhoduje")])
        self.cases.verticalHeader().setDefaultSectionSize(24)
        header = self.cases.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.cases.itemSelectionChanged.connect(self._select)
        box.addWidget(self.cases)

        self.tree = QTreeWidget(columnCount=3)
        self.tree.setHeaderLabels([tr("Kontrola"), tr("Posouzení"), "RF"])
        self.tree.setIndentation(12)
        header = self.tree.header()
        header.setStretchLastSection(False)
        for i in range(3):
            header.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch if i == 0 else QHeaderView.ResizeMode.ResizeToContents)
        self.tree.itemSelectionChanged.connect(self._pick)
        box.addWidget(self.tree, 1)
        self.notes = QLabel(objectName="notice")
        self.notes.setWordWrap(True)
        self.notes.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self.notes)
        self._filling = False
        session.changed.connect(self.refresh)
        session.picked.connect(self.refresh)
        session.marked.connect(self._show_verdict)
        self.refresh()

    def _select(self) -> None:
        if not self._filling and self.cases.currentRow() >= 0:
            self.session.select(case=self.cases.currentRow())

    def _pick(self) -> None:
        items = self.tree.selectedItems()
        if not self._filling and items and items[0].data(0, Qt.ItemDataRole.UserRole):
            self.session.select(key=items[0].data(0, Qt.ItemDataRole.UserRole))

    def _paint(self, state: str) -> QBrush:
        return QBrush(QColor(self.colors[COLORS[state]]))

    def _show_verdict(self) -> None:
        result = self.session.result
        state, text = verdict(result) if result else ("open", tr("Bez výsledků"))
        if result and self._stale():
            state, text = "open", tr("V zadání je označená neplatná hodnota. Výsledky platí pro předchozí zadání.")
        self.badge.setText(text)
        kind = self.session.part.KIND if self.session.part else ""
        self.badge.setToolTip(tr("Co výpočet předpokládá") + ":\n" + "\n".join(
            "• " + say(n) for n in (ASSUMED[kind] if kind else ()) + ASSUMED[""]))
        self.badge.setProperty("state", state)
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)

    def refresh(self) -> None:
        result = self.session.result
        self._show_verdict()
        self._filling = True
        rows = result.cases if result else ()
        self.cases.setRowCount(len(rows))
        for row, case in enumerate(rows):
            worst = case.governing
            texts = (case.name, rf_text(worst.rf if worst else None), say(worst.title) if worst else "–")
            for column, value in enumerate(texts):
                item = QTableWidgetItem(value)
                item.setToolTip(state_text(case.state))
                if column == 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    item.setForeground(self._paint(case.state))
                self.cases.setItem(row, column, item)
        self.cases.setVisible(len(rows) > 1)
        self.cases.setFixedHeight(min(len(rows), 7) * 24 + 32)
        if rows:
            self.cases.selectRow(self.session.case)
        self._tree()
        self._filling = False

    def _tree(self) -> None:
        self.tree.clear()
        case, chosen = self.session.case_result, self.session.check
        lines: list[str] = []
        for track, title in TRACKS.items() if case else ():
            checks = [c for c in case.checks if c.track == track]  # type: ignore[union-attr]
            if not checks:
                continue
            top = QTreeWidgetItem([tr(title)])
            top.setFlags(Qt.ItemFlag.ItemIsEnabled)
            bold = top.font(0)
            bold.setBold(True)
            top.setFont(0, bold)
            self.tree.addTopLevelItem(top)
            top.setFirstColumnSpanned(True)
            top.setExpanded(True)
            for check in checks:
                item = QTreeWidgetItem([say(check.title), state_text(check.state), rf_text(check.rf)])
                item.setData(0, Qt.ItemDataRole.UserRole, check.key)
                item.setToolTip(0, say(check.reason) or say(check.title))
                item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                for column in (1, 2):
                    item.setForeground(column, self._paint(check.state))
                if check is case.governing:  # type: ignore[union-attr]
                    item.setFont(0, bold)
                    item.setFont(2, bold)
                top.addChild(item)
                if check is chosen:
                    self.tree.setCurrentItem(item)
                if check.reason:
                    lines.append(f"{say(check.title)}: {say(check.reason)}")
                lines += [f"{say(check.title)}: {say(w)}" for w in check.warnings]
        lines += [say(n) for n in self.session.result.notes] if self.session.result else []
        self.notes.setText("\n".join("• " + n for n in lines))
        self.notes.setVisible(bool(lines))

    def copy(self) -> None:
        """Dokud je v zadání odmítnutá hodnota, výsledky patří k předchozímu zadání a nekopírují se."""
        if self._ready():
            QApplication.clipboard().setText(self.table_text())

    def table_text(self) -> str:
        """Kontroly všech dílů a stavů oddělené tabulátory, desetinný znak podle nastavení Windows."""
        point = QLocale.system().decimalPoint()
        lines = ["\t".join((tr("Díl"), tr("Stav"), tr("Kontrola"), tr("Posouzení"), "RF"))]
        for part, result in zip(self.session.project.parts, self.session.results, strict=False):
            for case in result.cases if result else ():
                lines += ["\t".join((part.name, case.name, say(c.title), state_text(c.state), _rf(c, point))) for c in case.checks]
        return "\n".join(lines)


def _rf(check: Check, point: str) -> str:
    if check.rf is None:
        return ""
    return f"{math.floor(check.rf / ROUNDED * 1000 + 1e-9) / 1000:.3f}".replace(".", point)      # dolů, jako v okně
