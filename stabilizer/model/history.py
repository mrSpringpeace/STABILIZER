"""Historie změn. Zadání je neměnné, takže stačí držet jeho jednotlivé stavy."""
from __future__ import annotations

from dataclasses import dataclass

from .project import Project


@dataclass
class _State:
    project: Project
    label: str = ""


class History:
    def __init__(self, project: Project, limit: int = 200):
        self._states = [_State(project)]
        self._at = 0
        self._limit = limit
        self._saved: Project | None = project

    @property
    def project(self) -> Project:
        return self._states[self._at].project

    def push(self, label: str, project: Project) -> None:
        del self._states[self._at + 1:]
        self._states.append(_State(project, label))
        del self._states[:-self._limit - 1]
        self._at = len(self._states) - 1

    @property
    def can_undo(self) -> bool:
        return self._at > 0

    @property
    def can_redo(self) -> bool:
        return self._at < len(self._states) - 1

    @property
    def undo_label(self) -> str:
        return self._states[self._at].label if self.can_undo else ""

    @property
    def redo_label(self) -> str:
        return self._states[self._at + 1].label if self.can_redo else ""

    def undo(self) -> str | None:
        """Vrátí se o krok a vrátí jeho popis, nebo None, když už není kam."""
        if not self.can_undo:
            return None
        label = self.undo_label
        self._at -= 1
        return label

    def redo(self) -> str | None:
        if not self.can_redo:
            return None
        self._at += 1
        return self.undo_label

    @property
    def is_dirty(self) -> bool:
        return self.project is not self._saved

    def mark_saved(self) -> None:
        self._saved = self.project
