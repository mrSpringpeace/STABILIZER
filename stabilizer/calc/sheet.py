"""Výpočtový list: kroky v pořadí, v jakém se počítalo. Hodnotu vzorce vrací sám list, takže list a výpočet nejsou dva."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..i18n import Note
from . import expr


@dataclass(frozen=True)
class Step:
    kind: str                      # "given" | "calc" | "numeric" | "head" | "note"
    text: Note
    name: str = ""
    value: float = 0.0
    unit: str = ""
    formula: str = ""
    values: tuple[tuple[str, float], ...] = ()
    source: Note | str = ""

    def symbolic(self, rich: bool = False) -> str:
        return expr.symbolic(self.formula, rich) if self.formula else ""

    def substituted(self, rich: bool = False) -> str:
        return expr.substituted(self.formula, dict(self.values), rich) if self.formula and self.values else ""


@dataclass
class Sheet:
    steps: list[Step] = field(default_factory=list)
    values: dict[str, float] = field(default_factory=dict)

    def _add(self, step: Step) -> float:
        self.steps.append(step)
        if step.name:
            self.values[step.name] = step.value
        return step.value

    def head(self, text: Note) -> None:
        self._add(Step("head", text))

    def note(self, text: Note, source: Note | str = "") -> None:
        self._add(Step("note", text, source=source))

    def given(self, name: str, value: float, unit: str, text: Note, source: Note | str = "") -> float:
        return self._add(Step("given", text, name, float(value), unit, source=source))

    def numeric(self, name: str, value: float, unit: str, text: Note, source: Note | str = "") -> float:
        """Výsledek, který není jedním vzorcem: vlastní číslo, kořen rovnice, odečet z křivky."""
        return self._add(Step("numeric", text, name, float(value), unit, source=source))

    def calc(self, name: str, formula: str, unit: str, text: Note, source: Note | str = "") -> float:
        used = tuple((n, self.values[n]) for n in expr.names(formula))
        value = expr.evaluate(formula, self.values)
        return self._add(Step("calc", text, name, value, unit, formula, used, source))
