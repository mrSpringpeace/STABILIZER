"""Zadání: díly, jejich zatěžovací stavy a pravidla posouzení. Neměnné, takže historie si drží celé kopie.

Rozměry v mm, síly v N, napětí v MPa. Tlak je kladný.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import ClassVar

from ..i18n import N_, Note
from .material import Material
from .section import SHAPES, Section, Wall, fault, section, shaped

ONSETS = ("", "ultimate", "limit", "percent")  # do jakého zatížení se díl nesmí boulit; prázdné = nezvoleno
EDGES = ("S", "C", "F")
EPS = 1e-6
RIVETS = {"universal": 4.0, "brazier": 3.0, "countersunk": 1.0}    # vetknutí plechu pod hlavou, Niu, str. 613–614
HOLES = ("flanged", "beaded", "round", "slot", "rect")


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
    """Obdélníková deska, rovná nebo válcově zakřivená. Zatížení Nx působí na okraje x = 0 a x = a."""
    a: float
    b: float
    t: float
    edges: str = "SSSS"                        # levý, pravý, dolní, horní
    flow: bool = True                          # zatížení v N/mm, jinak v MPa na skutečnou tloušťku
    radius: float = 0.0                        # poloměr zakřivení, 0 = rovná; přímky jsou ve směru x, b se měří po oblouku
    rivets: str = ""                           # hlavy nýtů v okrajích y = 0 a y = b, prázdné = okraje nejsou nýtované
    pitch: float = 0.0

    KIND = "plate"
    TITLE = N_("Deska")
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
        return len(self.edges) == 4 and set(self.edges) <= set(EDGES) and self.rivets in ("", *RIVETS)

    def problems(self) -> list[Note]:
        found = super().problems()
        if min(self.a, self.b) <= 0:
            found.append(N_("Rozměry desky musí být větší než nula."))
        elif not 0.1 - EPS <= self.a / self.b <= 20 + EPS:
            found.append(N_("Poměr stran a/b musí být mezi 0,1 a 20."))
        held = [e != "F" for e in self.edges]
        if not ("C" in self.edges or all(held[:2]) or all(held[2:]) or any(held[:2]) and any(held[2:])):
            found.append(N_("Deska není dost podepřená, pohybovala by se jako celek."))
        if self.radius < 0 or 0 < self.radius < self.b / math.tau:
            found.append(N_("Poloměr zakřivení musí být aspoň b/2π, šířka b se měří po oblouku."))
        elif self.radius and "F" in self.edges:
            found.append(N_("Zakřivená deska musí mít podepřené všechny okraje."))
        if self.rivets and self.pitch <= 0:
            found.append(N_("Zadejte rozteč nýtů."))
        for case in self.cases:
            x, b, y, s = case.loads
            if (y and "F" in self.edges[2:]) or ((x or b) and "F" in self.edges[:2]) or (s and "F" in self.edges):
                found.append(N_("Stav {name}: zatížení působí na volný okraj. Volný okraj může mít jen deska zatížená rovnoběžně s ním.",
                                name=case.name))
        return found


@dataclass(frozen=True, kw_only=True)
class Profile(Part):
    """Tenkostěnný profil délky ``length``: boulení stěn, crippling a vzpěr. Rozměry jsou vnější, nulové b2, t1, t2 znamená stejné."""
    shape: str = "U"
    h: float
    b1: float
    b2: float = 0.0
    c1: float = 0.0
    c2: float = 0.0
    tw: float
    t1: float = 0.0
    t2: float = 0.0
    walls: tuple[Wall, ...] = ()               # jen pro vlastní průřez
    length: float
    cy: float = 1.0                            # součinitel uložení pro ohyb k ose y, L' = L/√c
    cz: float = 1.0
    ct: float = 1.0

    KIND = "profile"
    TITLE = N_("Profil")
    LOADS = (Load("n", "N", N_("Osová síla v těžišti, tlak kladně"), "N"),
             Load("y", "My", N_("Ohyb k ose y, kladný tlačí horní vlákna"), "N·m"),
             Load("z", "Mz", N_("Ohyb k ose z, kladný tlačí pravá vlákna"), "N·m"))

    @property
    def outline(self) -> tuple[Wall, ...]:
        if self.shape == "own":
            return self.walls
        t1 = self.t1 or self.tw
        return shaped(self.shape, self.h, self.b1, self.b2 or self.b1, self.c1, self.c2, self.tw, t1, self.t2 or t1)

    @property
    def section(self) -> Section:
        return section(self.outline, self.shape == "O")

    @property
    def thinnest(self) -> tuple[float, ...]:
        return tuple(w[4] for w in self.outline)

    def is_sound(self) -> bool:
        return self.shape in SHAPES

    def problems(self) -> list[Note]:
        found = super().problems()
        if self.length <= 0:
            found.append(N_("Délka musí být větší než nula."))
        if not all(0.25 <= c <= 4 for c in (self.cy, self.cz, self.ct)):
            found.append(N_("Součinitel uložení c musí být mezi 0,25 a 4."))
        if any(t <= 0 for t in self.thinnest):
            return found
        if self.shape != "own" and (min(self.h, self.b1) <= 0 or min(self.b2, self.c1, self.c2, self.t1, self.t2) < 0):
            return [*found, N_("Rozměry průřezu musí být větší než nula.")]
        lines = self.outline
        if self.shape != "own":
            if any(math.dist(w[:2], w[2:4]) < 2 * w[4] for w in lines) or self._flipped():
                found.append(N_("Stěna průřezu je kratší než dvojnásobek tloušťky. Zadávají se vnější rozměry."))
        elif why := fault(lines):
            found.append({"short": N_("Zadejte stěny průřezu, žádná nesmí mít nulovou délku."),
                          "loop": N_("Vlastní průřez musí být otevřený. Pro uzavřený použijte trubku z nabídky."),
                          "apart": N_("Stěny průřezu na sebe nenavazují. Souřadnice společných bodů musí být stejné."),
                          "cross": N_("Stěny průřezu se kříží mimo zadané body. Rozdělte je v průsečíku.")}[why])
        elif len(section(lines).walls) < 2 or min(section(lines).iy, section(lines).iz) < 1e-6 * section(lines).area:
            found.append(N_("Průřez musí mít aspoň dvě stěny, které neleží v jedné přímce."))
        return found

    def _flipped(self) -> bool:
        """Lem delší než stojina nebo pásnice užší než stojina otočí stěnu na druhou stranu."""
        t1 = self.t1 or self.tw
        room = self.h - t1 - (self.t2 or t1)
        return min(self.h, self.b1, self.b2 or self.b1) <= 2 * max(self.thinnest) or self.c1 + self.c2 > room


@dataclass(frozen=True, kw_only=True)
class Web(Part):
    """Stojina s otvory zatížená smykovým tokem. ``row``: řada otvorů s roztečí b, jinak jeden otvor v poli délky b."""
    h: float
    t: float
    b: float
    hole: str = "flanged"
    d: float                                   # průměr nebo šířka otvoru
    height: float = 0.0                        # výška podlouhlého a obdélníkového otvoru
    radius: float = 0.0                        # zaoblení rohů obdélníkového otvoru
    row: bool = True
    edge: str = "S"                            # uložení okrajů stojiny u holých otvorů

    KIND = "web"
    TITLE = N_("Stojina s otvory")
    LOADS = (Load("s", "q", N_("Smykový tok ve stojině")),)

    @property
    def formed(self) -> bool:
        """Kruhový otvor s lemem nebo prolisem: metoda platí pro řadu otvorů a okraje bere jako klouby."""
        return self.hole in ("flanged", "beaded")

    @property
    def opening(self) -> tuple[float, float, float]:
        """Šířka, výška a zaoblení otvoru."""
        if self.hole == "slot":
            return self.d, self.height, min(self.d, self.height) / 2
        return (self.d, self.height, self.radius) if self.hole == "rect" else (self.d, self.d, self.d / 2)

    @property
    def thinnest(self) -> tuple[float, ...]:
        return (self.t,)

    def is_sound(self) -> bool:
        return self.hole in HOLES and self.edge in ("S", "C")

    def problems(self) -> list[Note]:
        found = super().problems()
        width, height, radius = self.opening
        if min(self.h, self.b, width, height) <= 0:
            return [*found, N_("Rozměry stojiny a otvoru musí být větší než nula.")]
        if width >= self.b or height >= self.h:
            found.append(N_("Otvor se do stojiny nevejde: šířka musí být menší než rozteč b a výška menší než h."))
        if self.hole == "rect" and not 0 < radius <= min(width, height) / 2 + EPS:
            found.append(N_("Zaoblení rohů musí být větší než nula a nejvýš polovina menšího rozměru otvoru."))
        return found


KINDS: dict[str, type[Part]] = {c.KIND: c for c in (Plate, Profile, Web)}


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
