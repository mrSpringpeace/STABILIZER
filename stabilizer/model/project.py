"""Zadání: díly, jejich zatěžovací stavy a pravidla posouzení. Neměnné, takže historie si drží celé kopie.

Rozměry v mm, síly v N, napětí v MPa. Tlak je kladný.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from ..i18n import N_, Note
from .material import GAP, Material, library
from .section import SHAPES, STRAIGHT, Section, Wall, fault, section, shaped

ONSETS = ("", "ultimate", "limit", "percent")  # do jakého zatížení se díl nesmí boulit; prázdné = nezvoleno
EDGES = ("S", "C", "F", "E")                    # kloub, vetknutí, volný, výztuha tuhá v kroucení
EPS = 1e-6
ROUNDED = 1 - 1e-12                            # o zaokrouhlení v posledních číslicích se nerozhoduje
SHORT = 0.25                                   # mírné kusy kratší než tento díl stojiny jsou zaoblení
TALL = 0.85                                    # výztuhy vyšší než tento díl rozteče: zkoušky NACA TN 2435 pod výpočtem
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


def ill_fitting(material: Material, t: float) -> list[Note]:
    """Proč se pro tloušťku ``t`` nedají použít hodnoty materiálu."""
    if t <= 0:
        return [N_("Tloušťka musí být větší než nula.")]
    if material.high and t > material.high + GAP:
        return [N_("Tloušťka {t:g} mm: hodnoty materiálu {m} platí nejvýš do {s:g} mm. Vyberte jiný materiál.",
                   t=t, m=material.name, s=material.high)]
    return []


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

    def all_columns(self) -> list[tuple[str, str]]:
        """I sloupce, které ``columns`` teď skrývá."""
        return self.columns()

    def is_sound(self) -> bool:
        """Výčtové hodnoty ze souboru jsou takové, které program zná."""
        return True

    def problems(self) -> list[Note]:
        found: list[Note] = []
        for t in dict.fromkeys(self.thinnest):
            found += ill_fitting(self.material, t)
        if not self.cases:
            found.append(N_("Zadejte aspoň jeden zatěžovací stav."))
        if self.onset == "percent" and not 0 < self.percent <= 150:
            found.append(N_("Podíl provozního zatížení musí být větší než 0 a nejvýš 150 %."))
        for case in self.cases:
            if not any(case.loads):
                found.append(N_("Stav {name}: zadejte aspoň jedno zatížení.", name=case.name))
        return found

    def notes(self) -> list[Note]:
        return [N_("Tloušťka {t:g} mm je menší než polotovar {s}. Hodnoty platí jen pro díl obrobený z tohoto polotovaru.",
                   t=t, s=m.title) for m, t in dict.fromkeys(self.sheets) if m.low and t < m.low - GAP] + [
            N_("{s} není z knihovny. Některé únosnosti ze zkoušek se vybírají jen podle názvu slitiny a nižším zadaným hodnotám "
               "se nepřizpůsobí.", s=m.title) for m in dict.fromkeys(m for m, _ in self.sheets) if self.tested_alloy and m not in library()]

    @property
    def tested_alloy(self) -> bool:
        """Používá výpočet únosnosti změřené na určité slitině?"""
        return False

    @property
    def sheets(self) -> tuple[tuple[Material, float], ...]:
        """Materiály a nejmenší tloušťky, které z nich díl má."""
        return ((self.material, min(self.thinnest, default=0)),)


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
    jx: float = 0.0                            # výztuhy v okrajích „E“ ve směru x: tuhost v kroucení a polární moment k čáře styku [mm⁴]
    ix: float = 0.0
    jy: float = 0.0                            # totéž ve směru y
    iy: float = 0.0
    shared: bool = True                        # za výztuhou pokračuje další pole a kroutí ji také

    KIND = "plate"
    TITLE = N_("Deska")
    LOADS = (Load("x", "Nx", N_("Tlak ve směru x, tah záporně"), stress="σx"),
             Load("b", "Nb", N_("Ohyb v rovině: krajní hodnota, kladná tlačí horní okraj"), stress="σb"),
             Load("y", "Ny", N_("Tlak ve směru y, tah záporně"), stress="σy"),
             Load("s", "Nxy", N_("Smyk"), stress="τ"),
             Load("p", "p", N_("Přetlak na vydutou stranu zakřivené desky, provozní nebo početní stejně jako ostatní zatížení. "
                               "Zadejte zvlášť stav s nejmenším a s nejvyšším přetlakem."), "kPa"))

    @property
    def thinnest(self) -> tuple[float, ...]:
        return (self.t,)

    def all_columns(self) -> list[tuple[str, str]]:
        return super().columns() if self.flow else [(x.stress, "MPa") if x.stress else (x.symbol, x.unit) for x in self.LOADS]

    def columns(self) -> list[tuple[str, str]]:
        """Přetlak jen u zakřivené desky; u rovné, když ho tam někdo nechal a musí ho smazat."""
        found = self.all_columns()
        return found if self.radius or any(any(c.loads[4:]) for c in self.cases) else found[:4]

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
        for edges, twist, polar, pressed in (
                (self.edges[2:], self.jx, self.ix, any(c.loads[0] + abs(c.loads[1]) > 0 for c in self.cases)),
                (self.edges[:2], self.jy, self.iy, any(c.loads[2] > 0 for c in self.cases))):
            if "E" in edges and (twist <= 0 or polar < 0):
                found.append(N_("Zadejte moment tuhosti výztuhy v kroucení."))
            elif "E" in edges and pressed and polar <= 0:
                found.append(N_("Výztuha v okraji je tlačená. Zadejte její polární moment průřezu, tlak ji v kroucení zeslabuje."))
        for case in self.cases:
            x, b, y, s = case.loads[:4]
            air = sum(case.loads[4:])
            if air < 0:
                found.append(N_("Stav {name}: přetlak nemůže být záporný. Tlak na vypouklou stranu program neposuzuje.", name=case.name))
            elif air and not self.radius:
                found.append(N_("Stav {name}: přetlak se počítá jen u zakřivené desky. Zadejte poloměr zakřivení, nebo přetlak smažte.",
                                name=case.name))
            if (y and "F" in self.edges[2:]) or ((x or b) and "F" in self.edges[:2]) or (s and "F" in self.edges):
                found.append(N_("Stav {name}: zatížení působí na volný okraj. Volný okraj může mít jen deska zatížená rovnoběžně s ním.",
                                name=case.name))
        return found


@dataclass(frozen=True, kw_only=True)
class Shaped(Part):
    """Díl s tenkostěnným průřezem. Rozměry jsou vnější, nulové b2, t1, t2 znamená stejné."""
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

    ALLOWED: ClassVar[tuple[str, ...]] = SHAPES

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
        return self.shape in self.ALLOWED

    def problems(self) -> list[Note]:
        found = super().problems()
        if self.length <= 0:
            found.append(N_("Délka musí být větší než nula."))
        return found

    def misshapen(self) -> list[Note]:
        """Chyby průřezu; s prázdným seznamem jde průřez spočítat."""
        if any(t <= 0 for t in self.thinnest):
            return [N_("Tloušťka musí být větší než nula.")]
        if self.shape != "own" and (min(self.h, self.b1) <= 0 or min(self.b2, self.c1, self.c2, self.t1, self.t2) < 0):
            return [N_("Rozměry průřezu musí být větší než nula.")]
        lines = self.outline
        if self.shape != "own":
            if any(math.dist(w[:2], w[2:4]) < 2 * w[4] for w in lines) or self._flipped():
                return [N_("Stěna průřezu je kratší než dvojnásobek tloušťky. Zadávají se vnější rozměry.")]
        elif why := fault(lines):
            return [{"short": N_("Zadejte stěny průřezu, žádná nesmí mít nulovou délku."),
                     "loop": N_("Vlastní průřez musí být otevřený. Pro uzavřený použijte trubku z nabídky."),
                     "apart": N_("Stěny průřezu na sebe nenavazují. Souřadnice společných bodů musí být stejné."),
                     "cross": N_("Stěny průřezu se kříží mimo zadané body. Rozdělte je v průsečíku.")}[why]]
        elif not section(lines).bent() or min(section(lines).iy, section(lines).iz) < 1e-6 * section(lines).area:
            return [N_("Průřez musí mít roh, ve kterém se stěny odkloní aspoň o 15°. Zaoblený roh zadejte jako ostrý.")]
        return []

    def _flipped(self) -> bool:
        """Lem delší než stojina nebo pásnice užší než stojina otočí stěnu na druhou stranu."""
        t1 = self.t1 or self.tw
        room = self.h - t1 - (self.t2 or t1)
        return min(self.h, self.b1, self.b2 or self.b1) <= 2 * max(self.thinnest) or self.c1 + self.c2 > room


@dataclass(frozen=True, kw_only=True)
class Profile(Shaped):
    """Tenkostěnný profil délky ``length``: boulení stěn, crippling a vzpěr."""
    cy: float = 1.0                            # součinitel uložení pro ohyb k ose y, L' = L/√c
    cz: float = 1.0
    ct: float = 1.0
    bow: float = 0.0                           # největší odchylka osy od spojnice konců, 0 = rovný

    KIND = "profile"
    TITLE = N_("Profil")
    LOADS = (Load("n", "N", N_("Osová síla v těžišti, tlak kladně"), "N"),
             Load("y", "My", N_("Ohyb k ose y, kladný tlačí horní vlákna"), "N·m"),
             Load("z", "Mz", N_("Ohyb k ose z, kladný tlačí pravá vlákna"), "N·m"))

    def problems(self) -> list[Note]:
        found = super().problems()
        if not all(0.25 <= c <= 4 for c in (self.cy, self.cz, self.ct)):
            found.append(N_("Součinitel uložení c musí být mezi 0,25 a 4."))
        if not 0 <= self.bow <= self.length / 50:
            found.append(N_("Prohnutí musí být mezi 0 a 1/50 délky."))
        return found + [note for note in self.misshapen() if note not in found]


@dataclass(frozen=True)
class Stem:
    """Stojina výztuhy nad patou, prodloužená přes zaoblené rohy až k rovině paty a k horní pásnici."""
    root: float                                # kde její střednice protne patu, od těžiště výztuhy
    height: float
    t: float
    free: bool                                 # nahoře na ni nic nenavazuje
    edge: float                                # kde patu protne její poslední kus; konec paty, když je to jen lem
    walls: frozenset[int]


def stem(s: Section, node: int) -> Stem | None:
    """Nejvyšší stojina, která z bodu paty vede nahoru; None, když tam žádná není.

    Stojina jsou všechny stěny, po kterých se od paty stoupá. Mírná stěna v ní smí být jen jako zaoblení, prolomení,
    nebo jako přechod od paty; jinak je to už pásnice. Poloha a výška se berou, jako by rohy byly ostré. Na tom, na kolik
    kusů je rovná stěna rozdělená, nezáleží.
    """
    low = float(s.points[:, 1].min())

    def follow(wall: int) -> Stem:
        at, seen, path, top = node, set(), [], low                            # rovné kusy: od, do, délka, tloušťka, stěny
        while wall not in seen:
            seen.add(wall)
            far = next(n for n in s.walls[wall][:2] if n != at)
            a, b, t, parts = s.points[at], s.points[far], s.walls[wall][2], [wall]
            if b[1] < top - SHORT * (top - low) - 1e-3:                       # prolomení smí i trochu klesnout
                break
            top = max(top, float(b[1]))
            (y, z), (y2, z2) = (path[-1][1] - path[-1][0], b - a) if path else ((1, 0), (0, 1))
            if path and abs(y * z2 - z * y2) < 0.02 * path[-1][2] * s.width(wall):                # pokračuje rovně
                a, t, parts = path[-1][0], min(t, path[-1][3]), path[-1][4] + parts
                path.pop()
            path.append((a, b, math.dist(a, b), t, parts))
            at = far
            more = [i for i, w in enumerate(s.walls) if far in w[:2] and i != wall]
            if len(more) != 1:
                break
            wall = more[0]
        def angle(p) -> float:
            return math.asin(min(1.0, float(p[1][1] - p[0][1]) / p[2]))
        most = max(map(angle, path))                                          # mírná do 27°, u ploché stojiny do 0,7 jejího sklonu
        runs = [(steep, list(group)) for steep, group in
                itertools.groupby(path, key=lambda p: angle(p) > min(0.4636, 0.7 * most) + 1e-6)]
        long = [sum(p[2] for p in group) for _, group in runs]
        climb = sum(size for (steep, _), size in zip(runs, long, strict=True) if steep)
        short = SHORT * climb + 0.01                                          # mez i s tolerancí kót
        web, main = [], []                                                    # main: bez zaoblení a prolomení
        for k, (steep, group) in enumerate(runs):
            if not steep and web:
                if k + 1 == len(runs) or long[k] > climb / 3 + 0.01:          # dál už nestoupá, nebo je dlouhá: pásnice
                    bend = group if k + 1 < len(runs) else group[:-1]         # poslední kus už není zaoblení, ale pásnice
                    web += itertools.takewhile(lambda p: p[1][1] > p[0][1] + 1e-9 and p[2] <= short, bend)
                    break
            web += group
            main += [p for p in group if steep and p[2] > short]
        free = s.degree(at) == 1 and len(web) == len(path)
        thin, parts = min(p[3] for p in web), frozenset(i for p in web for i in p[4])

        def foot(p) -> float:                                                 # kde přímka kusu protne rovinu paty
            (y, z), (y2, z2) = p[:2]
            return float(y + (low - z) * (y2 - y) / (z2 - z))
        edge = foot([p for (steep, group) in runs if steep for p in group][-1])
        if not runs[0][0] and long[0] > short:                                # šikmá stěna u paty se ohýbá se stojinou
            return Stem(float(s.points[node][0]), sum(p[2] for p in web), thin, free, edge, parts)
        main = main or [p for (steep, group) in runs if steep for p in group]
        slant = sum(p[2] for p in main) / sum(float(p[1][1] - p[0][1]) for p in main)
        # patou prochází první kus stojiny, který není jen zaoblení: je dlouhý, nebo skoro tak strmý jako nejstrmější
        first = next(p for p in web if any(p is m for m in main) or math.sin(angle(p)) > 0.985 * math.sin(most))
        return Stem(foot(first), float(web[-1][1][1] - web[0][0][1]) * slant, thin, free, edge, parts)
    rising = (i for i, w in enumerate(s.walls) if node in w[:2] and max(s.points[n][1] for n in w[:2]) > low + 1e-3)
    return max((follow(i) for i in rising), key=lambda v: v.height, default=None)


def thicknesses(s: Section, chain: list[int], low: float, high: float) -> list[float]:
    """Tloušťky vodorovných stěn ``chain`` mezi dvěma polohami; když tam žádná není, té nejbližší."""
    over = {i: min(high, max(ends)) - max(low, min(ends)) for i in chain if (ends := [float(p[0]) for p in s.ends(i)])}
    return sorted({s.walls[i][2] for i, size in over.items() if size > EPS} or {s.walls[max(over, key=lambda i: over[i])][2]})


@dataclass(frozen=True)
class Row:
    """Řada nýtů v patě výztuhy. Pata může být z několika stěn za sebou, třeba se změnou tloušťky."""
    wall: int                                  # stěna průřezu, kterou nýty procházejí
    at: float                                  # poloha na této stěně, 0 až 1 od jejího prvního bodu
    stem: Stem                                 # stojina, od které se měří poloha nýtů
    holds: tuple[tuple[Stem, float], ...]      # stojiny, které nýty drží, a tloušťky paty mezi nimi a nýty
    tip: float                                 # druhý konec paty od těžiště výztuhy
    y: float                                   # poloha řady od těžiště výztuhy
    t: float                                   # nejmenší tloušťka celé paty

    @property
    def width(self) -> float:
        return abs(self.tip - self.stem.root)


@dataclass(frozen=True, kw_only=True)
class Stiffened(Shaped):
    """Plech s rovnoběžnými výztuhami. ``material`` a průřez patří výztuze, která stojí patou na plechu."""
    skin: Material
    t: float                                   # plech
    b: float                                   # rozteč výztuh
    rivets: str = "universal"
    pitch: float
    offset: float = 0.0                        # od střednice stojiny k řadě nýtů, 0 = střed paty
    pull: float = 0.0                          # únosnost jednoho nýtu v tahu [N], 0 = neznámá

    ALLOWED = tuple(s for s in SHAPES if s != "O")

    @property
    def outline(self) -> tuple[Wall, ...]:
        """Pata je vždy dole; T se proto otočí pásnicí k plechu."""
        lines = super().outline
        return tuple((y1, -z1, y2, -z2, t) for y1, z1, y2, z2, t in lines) if self.shape == "T" else lines

    @property
    def rows(self) -> tuple[Row, ...]:
        s, out = self.section, []
        low = float(s.points[:, 1].min()) + 1e-3
        left = [i for i, w in enumerate(s.walls) if max(s.points[w[0]][1], s.points[w[1]][1]) <= low]
        while left:                                                           # pata vede od stojiny až na volný konec
            chain = [left.pop(0)]
            ends = list(s.walls[chain[0]][:2])
            for side in (0, 1):
                while not stem(s, ends[side]) and (near := [i for i in left if ends[side] in s.walls[i][:2]]):
                    a, b, _ = s.walls[near[0]]
                    ends[side] = b if ends[side] == a else a
                    chain.append(near[0])
                    left.remove(near[0])
            webs = [(w, m) for n, m in (ends, ends[::-1]) if (w := stem(s, n))]
            tall = max((w.height for w, _ in webs), default=0.0)              # volná stěna na konci paty je lem, i když je vysoká
            webs.sort(key=lambda v: (v[0].free or v[0].height < 0.5 * tall, -round(v[0].height, 6), v[0].t, v[0].root))
            if webs:
                web, end = webs[0][0], float(s.points[webs[0][1]][0])
                if len(webs) > 1:
                    other = webs[1][0]
                    end = other.edge if other.free or other.height < 0.5 * tall else other.root
                y = web.root + math.copysign(self.offset or abs(end - web.root) / 2, end - web.root)
                spans = {i: (float(s.ends(i)[0][0]), float(s.ends(i)[1][0])) for i in chain}
                wall = min(chain, key=lambda i: abs(y - sum(spans[i]) / 2) - s.width(i) / 2)
                a, b = spans[wall]
                near = [w for w, _ in webs if w.height >= 0.5 * web.height]
                least = min(abs(y - w.root) for w in near)
                lip = any(w.free > web.free or w.height < 0.9 * web.height for w in near)             # ten hlavní stojinu nenahradí
                holds = [(w, t) for w in near if abs(y - w.root) <= 1.25 * least + EPS or lip and w is web
                         for t in thicknesses(s, chain, *sorted((w.root, y)))]
                out.append(Row(wall, min(max((y - a) / (b - a), 0.0), 1.0), web, tuple(holds), end, y, min(s.walls[i][2] for i in chain)))
        return tuple(sorted(out, key=lambda r: r.y))

    @property
    def tested(self) -> str:
        """Tvar ze zkoušek krátkých panelů podle skutečných stěn, ať je výztuha z nabídky, nebo zadaná po stěnách.

        Z je pata, stojina a pásnice, klobouk dvě paty, dvě stojiny a vrchol; obojí bez lemů.
        """
        s, rows = self.section, self.rows
        ends = [i for i in range(len(s.points)) if s.degree(i) == 1]
        if len(ends) != 2 or any(s.degree(i) > 2 for i in range(len(s.points))):
            return ""
        low = float(s.points[:, 1].min()) + 1e-3
        if sum(s.points[i][1] <= low for i in ends) != len(rows) or any(r.stem.free for r in rows):
            return ""
        if len(rows) != 1:
            return "H" if len(rows) == 2 else ""
        at, rest = next(i for i in ends if s.points[i][1] > low), []              # pásnice od volného konce ke stojině
        left = set(range(len(s.walls))) - rows[0].stem.walls
        while walls := [i for i in left if at in s.walls[i][:2]]:
            left.remove(walls[0])
            a, b, _ = s.walls[walls[0]]
            far = b if at == a else a
            rest.append(s.points[far] - s.points[at])
            at = far
        if not rest:
            return ""
        size, tip = [float(np.hypot(*v)) for v in rest], rest[0] / np.hypot(*rest[0])
        flat = sum(x for v, x in zip(rest, size, strict=True) if float(v @ tip) > math.cos(STRAIGHT) * x)
        # jeden rovný kus, zbytek nejvýš zaoblení u stojiny; jinak má pásnice lem
        return "Z" if flat >= 2 / 3 * sum(size) and abs(tip[1]) <= abs(tip[0]) + 1e-3 else ""

    def notes(self) -> list[Note]:
        """U vlastního průřezu i to, co v něm program našel; ze souřadnic to jde poznat jen odhadem."""
        found = super().notes()
        if self.shape == "own":
            seen = [(stem.height, stem.t, row.width, abs(row.y - stem.root))
                    for row in self.rows for stem in dict.fromkeys(w for w, _ in row.holds)]
            found += [N_("Vlastní průřez výztuhy, porovnejte s výkresem: stojina má výšku {h:.1f} mm a tloušťku {t:g} mm, "
                         "pata šířku {b:.1f} mm a nýty jsou {y:.1f} mm od stojiny.", h=h, t=t, b=b, y=y)
                      for h, t, b, y in dict.fromkeys(tuple(round(x, 2) for x in v) for v in seen)]
        return found

    @property
    def feet(self) -> tuple[float, float]:
        """Krajní body pat od těžiště výztuhy."""
        found = [y for r in self.rows for y in (r.stem.root, r.tip)]
        return min(found), max(found)

    @property
    def spread(self) -> float:
        """Vzdálenost krajních řad nýtů jedné výztuhy."""
        return self.rows[-1].y - self.rows[0].y

    @property
    def foot(self) -> float:
        """Tloušťka paty, u nestejných ta menší."""
        return min(r.t for r in self.rows)

    @property
    def arm(self) -> float:
        """Od střednice plechu k těžišti výztuhy."""
        return float(-self.section.points[:, 1].min()) + (self.foot + self.t) / 2

    def is_sound(self) -> bool:
        return super().is_sound() and self.rivets in RIVETS

    def problems(self) -> list[Note]:
        found = super().problems()
        found += [note for note in ill_fitting(self.skin, self.t) if note not in found]
        if self.pitch <= 0 or min(self.offset, self.pull) < 0:
            found.append(N_("Zadejte rozteč nýtů."))
        if bad := self.misshapen():
            return found + [note for note in bad if note not in found]
        s, rows = self.section, self.rows
        if not rows:
            found.append(N_("Výztuha musí mít dole vodorovnou patu, která leží na plechu a navazuje na stojinu."))
        elif self.offset and self.offset >= min(r.width for r in rows):
            found.append(N_("Řada nýtů leží mimo patu výztuhy."))
        elif self.b <= max(float(np.ptp(s.points[:, 0])), 1.2 * self.spread):
            found.append(N_("Rozteč výztuh musí být větší než jejich šířka."))
        return found


@dataclass(frozen=True, kw_only=True)
class Panel(Stiffened):
    """Potah s podélnými výztuhami v tlaku, se smykem a tlakem vzduchu."""
    c: float = 1.0                             # uložení konců pro ohyb kolmo k potahu, L' = L/√c
    cm: float = 2.0                            # uložení pro moment od tlaku na potah uprostřed a nad žebry
    cs: float = 3.5
    d: float                                   # průměr nýtu
    rib: float = 0.0                           # plocha pásnice žebra [mm²] pro diagonální tah, 0 = neznámá
    radius: float = 0.0                        # poloměr potahu, výztuhy běží podél povrchových přímek uvnitř; 0 = rovný
    floating: bool = False                     # přepážky leží jen na výztuhách, k potahu přinýtované nejsou
    hoop: float = 0.0                          # poloměr setrvačnosti přepážky s potahem šířky L, 0 = neznámý

    KIND = "panel"
    TITLE = N_("Vyztužený panel")
    LOADS = (Load("n", "Nx", N_("Tlak na jednotku šířky panelu, podél výztuh, tah záporně")),
             Load("s", "Nxy", N_("Smykový tok v potahu")),
             Load("p", "p", N_("Tlak vzduchu na vnější stranu potahu, sání záporně"), "kPa"))

    @property
    def sheets(self) -> tuple[tuple[Material, float], ...]:
        return *super().sheets, (self.skin, self.t)

    def notes(self) -> list[Note]:
        found = super().notes()
        if self.shape == "own":
            found.append({"Z": N_("Ve vzpěru se výztuha bere jako Z nebo U ze zkoušek krátkých panelů."),
                          "H": N_("Ve vzpěru se výztuha bere jako klobouk ze zkoušek krátkých panelů."),
                          "": N_("Ve vzpěru se výztuha nebere jako Z, U ani klobouk ze zkoušek krátkých panelů, "
                                 "omezení podle nich se nepoužije.")}[self.tested])
        if len(self.rows) == 1 and float(np.ptp(self.section.points[:, 1])) > TALL * self.b:
            found.append(N_("Výztuhy jsou vysoké proti své rozteči. Úzký panel s volnými bočními okraji se může zkroutit celý, "
                            "ve zkouškách pak nesl až o 30 % méně. Program to neposuzuje."))
        return found

    @property
    def tested_alloy(self) -> bool:
        return any(c.loads[1] for c in self.cases)

    def problems(self) -> list[Note]:
        found = super().problems()
        if not 0.25 <= self.c <= 4:
            found.append(N_("Součinitel uložení c musí být mezi 0,25 a 4."))
        if not all(1 <= c <= 4 for c in (self.cm, self.cs)):
            found.append(N_("Uložení pro ohyb tlakem na potah musí být mezi 1 (kloub) a 4 (vetknutí)."))
        if self.d <= 0:
            found.append(N_("Zadejte průměr nýtů."))
        if self.rib < 0:
            found.append(N_("Plocha žebra nesmí být záporná."))
        if self.radius < 0 or self.hoop < 0:
            found.append(N_("Poloměry nesmí být záporné."))
        elif self.radius and not self.misshapen() and self.radius <= max(float(np.ptp(self.section.points[:, 1])), self.b / 2):
            found.append(N_("Poloměr potahu musí být větší než výška výztuhy a než polovina rozteče výztuh."))
        return found


# konec stojiny; prázdný klíč znamená, že uživatel ještě nerozhodl
ENDS = {"": N_("nerozhodnuto"), "inner": N_("tento díl na konci není"), "post": N_("jedna krajní výztuha"),
        "bay": N_("krajní pole, které se nevyboulí")}
OPENINGS = {"": N_("bez otvorů"), "flanged": N_("kruhový s lemem 45°"), "ring": N_("kruhový s prstencem")}


@dataclass(frozen=True, kw_only=True)
class Girder(Stiffened):
    """Stojina nosníku mezi pásnicemi se svislými výztuhami. ``skin`` je plech stojiny, ``length`` délka výztuhy mezi nýty v pásnicích."""
    double: bool = False                       # výztuhy z obou stran stojiny
    depth: float                               # mezi těžišti pásnic
    clear: float                               # světlá výška mezi pásnicemi, u jednostranných mezi řadami nýtů
    gauge: float = 0.0                         # mezi řadami nýtů stojiny v pásnicích, 0 = jako depth
    cap: float                                 # plocha menší pásnice [mm²]
    stiff: float                               # součet momentů setrvačnosti obou pásnic [mm⁴]
    tf: float                                  # tloušťka ramene pásnice na stojině
    twin: bool = True                          # pásnice drží stojinu z obou stran
    cut: float = 0.0                           # únosnost jednoho nýtu výztuhy ve střihu [N], 0 = neznámá
    seam: float = 0.0                          # únosnost nýtů stojiny v pásnici [N/mm]
    joint: float = 0.0                         # únosnost nýtů na konci výztuhy [N]
    chord: Material                            # materiál pásnic
    crush: float = 0.0                         # napětí při cripplingu pásnice [MPa], 0 = neznámé
    modulus: float = 0.0                       # průřezový modul slabší pásnice pro ohyb v rovině stojiny [mm³]
    end: str = ""                              # konec stojiny, klíč z ENDS
    bay: float = 0.0                           # šířka krajního pole
    bay_t: float = 0.0                         # tloušťka krajního pole i se zesílením
    bay_h: float = 0.0                         # největší výška pole mezi vodorovnými výztuhami, 0 = jako clear
    post: float = 0.0                          # krajní výztuha: plocha [mm²]
    post_out: float = 0.0                      # moment setrvačnosti pro vybočení ze stojiny [mm⁴]
    post_in: float = 0.0                       # moment setrvačnosti v rovině stojiny [mm⁴]
    post_w: float = 0.0                        # průřezový modul v rovině stojiny [mm³]
    post_crush: float = 0.0                    # napětí při cripplingu [MPa]
    hole: str = ""                             # otvor uprostřed každého pole, klíč z OPENINGS
    d: float = 0.0                             # průměr otvoru
    ring: float = 0.0                          # šířka prstence kolem otvoru
    ring_t: float = 0.0                        # jeho tloušťka
    hold: float = 0.0                          # únosnost nýtů prstence na jedné straně otvoru [N], 0 = neznámá

    KIND = "girder"
    TITLE = N_("Stojina s výztuhami")
    LOADS = (Load("s", "q", N_("Smykový tok ve stojině")),
             Load("m", "M", N_("Ohybový moment nosníku v posuzovaném místě"), "N·m"))
    ALLOWED = ("L", "Z", "U", "T", "I", "own")

    @property
    def sheets(self) -> tuple[tuple[Material, float], ...]:
        return (*super().sheets, (self.skin, self.t), *(((self.chord, self.tf),) if self.crush else ()),
                *(((self.skin, self.ring_t),) if self.hole == "ring" else ()))

    def is_sound(self) -> bool:
        return super().is_sound() and self.hole in OPENINGS

    @property
    def pair(self) -> int:
        return 2 if self.double else 1

    @property
    def between(self) -> float:
        """Šířka pole stojiny v boulení: u oboustranných výztuh světlá, u jednostranných mezi řadami nýtů."""
        left, right = self.feet
        return self.b - (right - left) if self.double else self.b

    @property
    def tested_alloy(self) -> bool:
        return True

    def problems(self) -> list[Note]:
        found = super().problems()
        if min(self.depth, self.clear, self.cap, self.stiff, self.tf) <= 0:
            found.append(N_("Výška stojiny, světlá výška a údaje pásnic musí být větší než nula."))
        elif self.clear > self.length + EPS or self.clear > self.depth + EPS:
            found.append(N_("Světlá výška nesmí být větší než výška stojiny ani než délka výztuhy."))
        if min(self.gauge, self.cut, self.seam, self.joint) < 0:
            found.append(N_("Únosnosti nýtů a rozměry nesmí být záporné."))
        if min(self.crush, self.modulus, self.bay, self.bay_t, self.bay_h, self.post, self.post_out, self.post_in, self.post_w,
               self.post_crush) < 0:
            found.append(N_("Údaje pásnic a konce stojiny nesmí být záporné."))
        if self.bay_h > self.clear + EPS:
            found.append(N_("Výška pole mezi vodorovnými výztuhami nesmí být větší než výška pole stojiny."))
        if self.crush:
            found += ill_fitting(self.chord, self.tf)
        for value, m in ((self.crush, self.chord), (self.post_crush, self.material)):
            if value > m.fcy + EPS:
                found.append(N_("Napětí při cripplingu {v:g} MPa je vyšší než mez kluzu materiálu {m}, {f:g} MPa.", v=value,
                                m=m.name, f=m.fcy))
        return found + (self.unfit() if self.hole and not self.misshapen() and self.rows else [])

    def unfit(self) -> list[Note]:
        """Otvor a prstenec, které se do pole nevejdou."""
        room = min(self.between, self.clear)
        if not 0.05 * max(self.between, self.clear) <= self.d <= 0.85 * room + EPS:
            return [N_("Průměr otvoru musí být mezi 5 % většího a 85 % menšího rozměru pole, tedy {a:.0f} až {b:.0f} mm.",
                       a=0.05 * max(self.between, self.clear), b=0.85 * room)]
        if self.hole != "ring":
            return []
        if min(self.ring, self.ring_t) <= 0 or self.hold < 0:
            return [N_("Zadejte šířku a tloušťku prstence. Únosnost jeho nýtů nesmí být záporná.")]
        if self.d + 2 * self.ring > room + EPS:
            return [N_("Prstenec se mezi výztuhy nebo pásnice nevejde, má vnější průměr {d:g} mm.", d=self.d + 2 * self.ring)]
        return []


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
    def tested_alloy(self) -> bool:
        return self.formed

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


KINDS: dict[str, type[Part]] = {c.KIND: c for c in (Plate, Profile, Web, Girder, Panel)}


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

    @property
    def passing(self) -> float:
        """Nejmenší RF, které vyhoví; stejné pro konečný verdikt i pro rozhodnutí, zda chybějící údaj ještě může něco změnit."""
        return self.required * ROUNDED

    @property
    def stays_flat(self) -> float:
        """Násobek zadaného zatížení, do kterého se díl nevyboulí, aby nepotřeboval posouzení po vyboulení."""
        return self.to_ultimate * max(1.0, self.required) * ROUNDED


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
