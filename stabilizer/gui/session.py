"""Otevřené zadání: jediné místo, přes které ho okna mění."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ..calc.result import CaseResult, Check, PartResult
from ..calc.solve import solve_part
from ..i18n import Note
from ..io.stabfile import load, save
from ..model.history import History
from ..model.new import with_part
from ..model.project import Part, Project, problems


def _check(project: Project) -> None:
    """Zkusí výpočet předem: kdyby selhal, zůstane původní zadání i s jeho výsledky."""
    if not problems(project):
        for part in project.parts:
            solve_part(project, part)


class Session(QObject):
    changed = Signal()             # zadání a výsledky
    replaced = Signal()            # úplně jiné zadání, rozepsané hodnoty už neplatí
    picked = Signal()              # vybraný díl, stav nebo kontrola
    marked = Signal()              # v zadání přibyla nebo zmizela odmítnutá hodnota

    def __init__(self, project: Project, parent: QObject | None = None):
        super().__init__(parent)
        self.path: Path | None = None
        self.at = self.case = 0
        self.key = ""                                # vybraná kontrola
        self.problems: list[Note] = []
        self.results: list[PartResult | None] = []
        self.history = History(project)
        self._solve()

    @property
    def project(self) -> Project:
        return self.history.project

    @property
    def part(self) -> Part:
        return self.project.parts[self.at]

    @property
    def result(self) -> PartResult | None:
        return self.results[self.at] if self.results else None

    @property
    def case_result(self) -> CaseResult | None:
        return self.result.cases[self.case] if self.result else None

    @property
    def check(self) -> Check | None:
        """Vybraná kontrola, jinak rozhodující, jinak první."""
        case = self.case_result
        if case is None:
            return None
        return next((c for c in case.checks if c.key == self.key), None) or case.governing or case.checks[0]

    def change(self, label: str, fn: Callable[[Project], Project]) -> None:
        """Provede úpravu jako jeden krok zpět."""
        project = fn(self.project)
        if project == self.project:
            return
        try:
            _check(project)
        except Exception:
            self.changed.emit()                      # pole ukážou zase platné zadání
            raise
        self.history.push(label, project)
        self._show()

    def change_part(self, label: str, fn: Callable[[Part], Part]) -> None:
        self.change(f"{self.part.name}: {label}", lambda p: with_part(p, self.at, fn(self.part)))

    def undo(self) -> None:
        if self.history.undo() is not None:
            self._show()

    def redo(self) -> None:
        if self.history.redo() is not None:
            self._show()

    def select(self, part: int | None = None, case: int | None = None, key: str | None = None) -> None:
        before = self.at, self.case, self.key
        if part is not None and part != self.at:
            self.at, self.case, self.key = max(0, min(part, len(self.project.parts) - 1)), 0, ""
        if case is not None:
            self.case = max(0, min(case, len(self.part.cases) - 1))
        if key is not None:
            self.key = key
        if (self.at, self.case, self.key) != before:
            if self.at != before[0]:
                self.replaced.emit()
            self.picked.emit()

    def reset(self, project: Project, path: Path | None = None) -> None:
        _check(project)
        self.history = History(project)
        self.path, self.at, self.case, self.key = path, 0, 0, ""
        self.replaced.emit()
        self._show()

    def open(self, path: Path) -> None:
        """Chyby čtení projdou volajícímu a otevřené zadání zůstane."""
        self.reset(load(path), path)

    def save(self, path: Path) -> None:
        save(path, self.project)
        self.path = path
        self.history.mark_saved()
        self.changed.emit()

    def _solve(self) -> None:
        self.problems = problems(self.project)
        self.results = [] if self.problems else [solve_part(self.project, p) for p in self.project.parts]
        self.at = max(0, min(self.at, len(self.project.parts) - 1))
        self.case = max(0, min(self.case, len(self.part.cases) - 1))

    def _show(self) -> None:
        self._solve()
        self.changed.emit()
