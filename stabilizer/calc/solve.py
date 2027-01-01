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
from .result import OPEN, RF_MAX, CaseResult, Check, PartResult
from .sheet import Sheet, Step

SOLVERS: dict[str, Callable[..., list[Check]]] = {"plate": plate.check, "profile": profile.check, "web": web.check,
                                               "panel": panel.check, "girder": girder.check}


SPREAD = 1.5                                   # kolikrát se zkouší menší a větší exponent


@lru_cache(maxsize=256)
def _solve(part: Part, ultimate: bool, safety: float, required: float) -> PartResult:
    rules = Project((part,), "", ultimate, safety, required)
    found = _cases(part, rules)
    others = [_cases(replace(part, **{k: replace(m, n=max(m.n * by, 1.0)) for k, m in guessed.items()}), rules)
              for by in (1 / SPREAD, SPREAD)] if (guessed := _guessed(part)) else []
    for i, checks in enumerate(found):
        found[i] = [_with_note(c, *(next((o for o in other[i] if o.key == c.key), None) for other in others)) if others else c
                    for c in checks]
    return PartResult(tuple(CaseResult(c.name, tuple(f)) for c, f in zip(part.cases, found, strict=True)), tuple(part.notes()))


def _cases(part: Part, rules: Project) -> list[list[Check]]:
    return [SOLVERS[part.KIND](part, c.loads, rules) for c in part.cases]


def _guessed(part: Part) -> dict[str, Material]:
    """Materiály dílu, jejichž exponent n není z křivky. U desky, která se spočítá rychle, všechny."""
    return {f.name: m for f in fields(part) if isinstance(m := getattr(part, f.name), Material)
            and (part.KIND == "plate" or not m.n_source)}


def _outcome(check: Check | None) -> Note:
    if check is None:
        return N_("tato kontrola odpadne")
    if check.rf is None:
        return N_("zůstane neposouzená") if check.state == OPEN else N_("je mimo rozsah postupu")
    return N_("vychází RF {x}", x="∞" if check.rf >= RF_MAX else f"{math.floor(check.rf * 1000) / 1000:.3f}")


def _with_note(check: Check, low: Check | None, high: Check | None) -> Check:
    """List kontroly, která závisí na exponentu, ukáže, co udělá jeho změna."""
    if check.rf is None or not check.sheet.steps:
        return check
    if all(c and c.rf is not None and c.state == check.state and math.isclose(check.rf, c.rf, rel_tol=0.005) for c in (low, high)):
        return check
    text = N_("Citlivost na exponent n: když je {s:g}krát menší, {a}; když je {s:g}krát větší, {b}.", s=SPREAD, a=_outcome(low),
              b=_outcome(high))
    return replace(check, sheet=Sheet([*check.sheet.steps, Step("note", text)], check.sheet.values))


def solve_part(project: Project, part: Part) -> PartResult | None:
    """None, když má díl chybu v zadání. Nezměněné díly se znovu nepočítají."""
    return None if part.problems() else _solve(part, project.ultimate, project.safety, project.required)
