"""Zadání: díly, jejich zatěžovací stavy a pravidla posouzení. Neměnné, takže historie si drží celé kopie.

Rozměry v mm, síly v N, napětí v MPa. Tlak je kladný.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import ClassVar

from ..i18n import N_, Note
from .material import Material

ONSETS = ("", "ultimate", "limit", "percent")  # do jakého zatížení se díl nesmí boulit; prázdné = nezvoleno
EDGES = ("S", "C", "F")
EPS = 1e-6


@dataclass(frozen=True)
class Case:
    name: str
    loads: tuple[float, ...]


@dataclass(frozen=True)
class Load:
    key: str
    symbol: str
    text: Note
    unit: str = "N/mm"
    stress: str = ""                           # symbol napětí, když se dá zadat i v MPa


@dataclass(frozen=True, kw_only=True)
class Part:
    name: str
    material: Material
    cases: tuple[Case, ...]
    onset: str = ""
    percent: float = 100.0                     # podíl provozního zatížení pro onset == "percent"
    reason: str = ""                           # proč se do tohoto zatížení boulit nesmí

    KIND: ClassVar[str] = ""
    TITLE: ClassVar[Note] = ("", {})
    LOADS: ClassVar[tuple[Load, ...]] = ()

    @property
    def thinnest(self) -> tuple[float, ...]:
        """Tloušťky, pro které se posuzuje platnost materiálu."""
        return ()

    def columns(self) -> list[tuple[str, str]]:
        """Označení a jednotky sloupců v tabulce zatížení."""
        return [(load.symbol, load.unit) for load in self.LOADS]

    def is_sound(self) -> bool:
        """Výčtové hodnoty ze souboru jsou takové, které program zná."""
        return True

    def problems(self) -> list[Note]:
        found: list[Note] = []
        for t in dict.fromkeys(self.thinnest):
            if t <= 0:
                found.append(N_("Tloušťka musí být větší než nula."))
            elif self.material.high and t > self.material.high + EPS:
                found.append(N_("Tloušťka {t:g} mm: hodnoty materiálu {m} platí nejvýš do {s:g} mm. Vyberte jiný materiál.",
                                t=t, m=self.material.name, s=self.material.high))
        if not self.cases:
            found.append(N_("Zadejte aspoň jeden zatěžovací stav."))
        if self.onset == "percent" and not 0 < self.percent <= 150:
            found.append(N_("Podíl provozního zatížení musí být větší než 0 a nejvýš 150 %."))
        for case in self.cases:
            if not any(case.loads):
                found.append(N_("Stav {name}: zadejte aspoň jedno zatížení.", name=case.name))
        return found

    def notes(self) -> list[Note]:
        t = min(self.thinnest, default=0)
        if self.material.low and t < self.material.low - 0.05:
            return [N_("Tloušťka {t:g} mm je menší než polotovar {s}. Hodnoty platí jen pro díl obrobený z tohoto polotovaru.",
                       t=t, s=self.material.span)]
        return []


@dataclass(frozen=True, kw_only=True)
class Plate(Part):
    """Rovná obdélníková deska. Zatížení Nx působí na okraje x = 0 a x = a."""
    a: float
    b: float
    t: float
    edges: str = "SSSS"                        # levý, pravý, dolní, horní
    flow: bool = True                          # zatížení v N/mm, jinak v MPa na skutečnou tloušťku

    KIND = "plate"
    TITLE = N_("Rovná deska")
    LOADS = (Load("x", "Nx", N_("Tlak ve směru x, tah záporně"), stress="σx"),
             Load("b", "Nb", N_("Ohyb v rovině: krajní hodnota, kladná tlačí horní okraj"), stress="σb"),
             Load("y", "Ny", N_("Tlak ve směru y, tah záporně"), stress="σy"),
             Load("s", "Nxy", N_("Smyk"), stress="τ"))

    @property
    def thinnest(self) -> tuple[float, ...]:
        return (self.t,)

    def columns(self) -> list[tuple[str, str]]:
        return super().columns() if self.flow else [(load.stress, "MPa") for load in self.LOADS]

    def is_sound(self) -> bool:
        return len(self.edges) == 4 and set(self.edges) <= set(EDGES)

    def problems(self) -> list[Note]:
        found = super().problems()
        if min(self.a, self.b) <= 0:
            found.append(N_("Rozměry desky musí být větší než nula."))
        elif not 0.1 - EPS <= self.a / self.b <= 20 + EPS:
            found.append(N_("Poměr stran a/b musí být mezi 0,1 a 20."))
        held = [e != "F" for e in self.edges]
        if not ("C" in self.edges or all(held[:2]) or all(held[2:]) or any(held[:2]) and any(held[2:])):
            found.append(N_("Deska není dost podepřená, pohybovala by se jako celek."))
        for case in self.cases:
            x, b, y, s = case.loads
            if (y and "F" in self.edges[2:]) or ((x or b) and "F" in self.edges[:2]) or (s and "F" in self.edges):
                found.append(N_("Stav {name}: zatížení působí na volný okraj. Volný okraj může mít jen deska zatížená rovnoběžně s ním.",
                                name=case.name))
        return found


KINDS: dict[str, type[Part]] = {c.KIND: c for c in (Plate,)}


@dataclass(frozen=True)
class Project:
    parts: tuple[Part, ...]
    title: str = ""
    ultimate: bool = True                      # zadaná zatížení jsou početní
    safety: float = 1.5
    required: float = 1.0

    def level(self, part: Part) -> float | None:
        """Kolikrát zadané zatížení se díl nesmí boulit; None, když to inženýr nezvolil."""
        limit = 1 / self.safety if self.ultimate else 1.0
        return {"": None, "ultimate": limit * self.safety, "limit": limit, "percent": limit * part.percent / 100}[part.onset]

    @property
    def to_ultimate(self) -> float:
        return 1.0 if self.ultimate else self.safety


def problems(project: Project) -> list[Note]:
    """Chyby v pravidlech posouzení; chyby dílů hlásí díly samy."""
    found = []
    if not project.parts:
        found.append(N_("Zadejte aspoň jeden díl."))
    if not (project.safety >= 1 and math.isfinite(project.safety)):
        found.append(N_("Součinitel bezpečnosti musí být aspoň 1."))
    if project.required <= 0:
        found.append(N_("Požadované RF musí být větší než nula."))
    return found
