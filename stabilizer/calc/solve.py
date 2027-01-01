"""Posouzení celého zadání."""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import fields, replace
from functools import lru_cache

from ..i18n import N_, Note
from ..model.material import Material
from ..model.project import Part, Project
from . import girder, panel, plate, profile, web
from .result import CaseResult, Check, PartResult
from .sheet import Sheet, Step

SOLVERS: dict[str, Callable[..., list[Check]]] = {"plate": plate.check, "profile": profile.check, "web": web.check,
                                               "panel": panel.check, "girder": girder.check}


SPREAD = 1.5                                   # kolikrát se zkouší menší a větší exponent


@lru_cache(maxsize=256)
def _solve(part: Part, ultimate: bool, safety: float, required: float) -> PartResult:
    rules = Project((part,), "", ultimate, safety, required)
    found = _cases(part, rules)
    others = [_cases(replace(part, **{k: replace(m, n=max(m.n * by, 2.0)) for k, m in guessed.items()}), rules)
              for by in (1 / SPREAD, SPREAD)] if (guessed := _guessed(part)) else []
    for i, checks in enumerate(found):
        found[i] = [_with_note(c, *(next((o for o in other[i] if o.key == c.key), None) for other in others)) if others else c
                    for c in checks]
    return PartResult(tuple(CaseResult(c.name, tuple(f)) for c, f in zip(part.cases, found, strict=True)), tuple(part.notes()))


def _cases(part: Part, rules: Project) -> list[list[Check]]:
    return [SOLVERS[part.KIND](part, c.loads, rules) for c in part.cases]


def _guessed(part: Part) -> dict[str, Material]:
    """Materiály dílu, jejichž exponent n není z křivky. Desku ne, její listy ukazují citlivost vždy."""
    if part.KIND == "plate":
        return {}
    return {f.name: m for f in fields(part) if isinstance(m := getattr(part, f.name), Material) and not m.n_source}


def _with_note(check: Check, low: Check | None, high: Check | None) -> Check:
    """List kontroly, která závisí na odhadnutém exponentu, ukáže, co udělá jeho změna."""
    if check.rf is None or not check.sheet.steps:
        return check
    rf = [c.rf if c and c.rf is not None else None for c in (low, high)]
    if None in rf:
        text: Note = N_("Exponent n je odhad. Při jeho změně {s:g}krát vyjde kontrola mimo rozsah postupu.", s=SPREAD)
    elif all(math.isclose(check.rf, x, rel_tol=0.005) for x in rf):  # type: ignore[arg-type]
        return check
    else:
        text = N_("Exponent n je odhad. S {s:g}krát menším vychází RF {x:.3f}, s {s:g}krát větším {y:.3f}.", s=SPREAD, x=rf[0], y=rf[1])
    return replace(check, sheet=Sheet([*check.sheet.steps, Step("note", text)], check.sheet.values))


def solve_part(project: Project, part: Part) -> PartResult | None:
    """None, když má díl chybu v zadání. Nezměněné díly se znovu nepočítají."""
    return None if part.problems() else _solve(part, project.ultimate, project.safety, project.required)
