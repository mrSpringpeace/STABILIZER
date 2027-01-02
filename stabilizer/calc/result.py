"""Výsledek kontroly. Zelená je jen tehdy, když je posouzené všechno, co se dílu týká."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..i18n import Note, say
from ..model.project import ROUNDED
from .sheet import Sheet

ONSET, ULTIMATE = "onset", "ultimate"          # počátek boulení, konečné porušení
OK, BAD, BEYOND, OPEN = "ok", "bad", "beyond", "open"   # vyhovuje, nevyhovuje, mimo platnost metody, neposouzeno
RF_MAX = 1e6


@dataclass(frozen=True)
class Check:
    key: str
    title: Note
    track: str
    state: str
    rf: float | None = None
    sheet: Sheet = field(default_factory=Sheet, compare=False)
    reason: Note | None = None                 # proč není posouzeno nebo proč metoda neplatí
    picture: object = field(default=None, compare=False)    # tvar vyboulení nebo graf s odečtem
    warnings: tuple[Note, ...] = ()            # vyhovuje, ale běžná odchylka by to obrátila


@dataclass(frozen=True)
class CaseResult:
    name: str
    checks: tuple[Check, ...]

    @property
    def governing(self) -> Check | None:
        found = [c for c in self.checks if c.rf is not None and c.state in (OK, BAD)]
        return min(found, key=lambda c: c.rf, default=None)  # type: ignore[arg-type, return-value]

    @property
    def state(self) -> str:
        return worst(c.state for c in self.checks)


@dataclass(frozen=True)
class PartResult:
    cases: tuple[CaseResult, ...]
    notes: tuple[Note, ...] = ()

    @property
    def state(self) -> str:
        return worst(c.state for c in self.cases)

    def told(self) -> list[str]:
        """Důvody a upozornění kontrol; upozornění má u sebe zatěžovací stav, jeho čísla platí jen pro něj."""
        checks = [(case.name, c) for case in self.cases for c in case.checks]
        return [text for name, c in checks for text in ([say(c.reason)] if c.reason else []) + [f"{name}: {say(w)}" for w in c.warnings]]

    @property
    def governing(self) -> tuple[int, Check] | None:
        found = [(i, c.governing) for i, c in enumerate(self.cases) if c.governing]
        return min(found, key=lambda x: x[1].rf, default=None)  # type: ignore[arg-type, return-value, union-attr]


def worst(states) -> str:
    """Nevyhovující má přednost, neposouzené nikdy nezmizí za vyhovujícím."""
    found = set(states)
    return next((s for s in (BAD, BEYOND, OPEN) if s in found), OK if found else OPEN)


def weight(check: Check) -> tuple[int, float]:
    return (BAD, BEYOND, OPEN, OK).index(check.state), -1.0 if check.rf is None else check.rf


def worst_cases(result: PartResult) -> list[tuple[int, Check]]:
    """Každý druh kontroly jednou, ve stavu, kde je na tom nejhůř."""
    found: dict[str, tuple[int, Check]] = {}
    for i, case in enumerate(result.cases):
        for check in case.checks:
            now = found.get(check.key)
            if now is None or weight(check) < weight(now[1]):
                found[check.key] = i, check
    return list(found.values())


def judged(key: str, title: Note, track: str, rf: float, required: float, sheet: Sheet, picture: object = None) -> Check:
    rf = min(rf, RF_MAX)
    return Check(key, title, track, OK if rf >= required * ROUNDED else BAD, rf, sheet, picture=picture)


def unjudged(key: str, title: Note, track: str, reason: Note, state: str = OPEN, sheet: Sheet | None = None,
             picture: object = None) -> Check:
    return Check(key, title, track, state, None, sheet or Sheet(), reason, picture)
