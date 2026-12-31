"""Posouzení celého zadání."""
from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from ..model.project import Part, Project
from . import girder, panel, plate, profile, web
from .result import CaseResult, Check, PartResult

SOLVERS: dict[str, Callable[..., list[Check]]] = {"plate": plate.check, "profile": profile.check, "web": web.check,
                                               "panel": panel.check, "girder": girder.check}


@lru_cache(maxsize=256)
def _solve(part: Part, ultimate: bool, safety: float, required: float) -> PartResult:
    rules = Project((part,), "", ultimate, safety, required)
    cases = tuple(CaseResult(c.name, tuple(SOLVERS[part.KIND](part, c.loads, rules))) for c in part.cases)
    return PartResult(cases, tuple(part.notes()))


def solve_part(project: Project, part: Part) -> PartResult | None:
    """None, když má díl chybu v zadání. Nezměněné díly se znovu nepočítají."""
    return None if part.problems() else _solve(part, project.ultimate, project.safety, project.required)
