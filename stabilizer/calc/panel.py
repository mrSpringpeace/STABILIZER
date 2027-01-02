"""Vyztužený panel v tlaku, smyku a s tlakem vzduchu: boulení potahu a výztuhy, vzpěr se spolupůsobící šířkou, ohyb mezi žebry,
boulení mezi nýty a zvlnění potahu.

Potah po vyboulení nese jen u řad nýtů. Všechny únosnosti se počítají na jednu výztuhu s potahem šířky b.
"""
from __future__ import annotations

import copy
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
from scipy.interpolate import RegularGridInterpolator
from scipy.optimize import brentq

from ..i18n import N_, Note
from ..model.project import RIVETS, Panel, Project, Row, Stem
from ..model.section import Section
from . import curved, general
from . import plasticity as pl
from . import tension as dt
from .beamcolumn import moments
from .plate import onset_check
from .profile import segments
from .result import BAD, BEYOND, OK, ONSET, OPEN, ULTIMATE, Check, judged, unjudged, weight
from .sheet import Sheet
from .strips import Strips, Wave, lowest

WIDE = ((40, 50, 60, 70, 80, 90, 100, 110), (3.62, 4.0, 4.6, 5.15, 5.68, 6.05, 6.25, 6.32))    # Kc podle b/t, Niu, obr. 14.2.3
OFFSET = RegularGridInterpolator(              # účinné odsazení nýtu f/tw podle bo/tw a s/d, NACA TN 3785, obr. 14
    ((5, 6, 7, 8, 9, 10, 11), (3, 5, 7, 10, 14)),
    np.array([[4.0, 5.22, 6.05, 6.87, 7.35], [4.6, 5.75, 6.47, 7.15, 7.67], [5.38, 6.28, 6.92, 7.54, 8.02], [6.13, 6.95, 7.5, 8.02, 8.45],
              [7.0, 7.65, 8.12, 8.58, 9.0], [7.88, 8.45, 8.87, 9.28, 9.57], [8.8, 9.3, 9.65, 9.98, 10.2]]))
CORNERS = {"Z": (3, ((0, 1.26),)), "U": (3, ((0, 1.26),)), "H": (6, ((0.39, 1.16), (0.63, 1.2), (1.0, 1.35), (1.25, 1.42)))}
WIDTH, GERARD = N_("Niu, rov. 14.2.1 a obr. 14.2.3, str. 611"), N_("Gerard, NACA TN 3785, rov. 1")
JOHNSON, SEMONIAN = N_("Niu, rov. 10.8.1, str. 450"), N_("NACA TN 3785, rov. 20 a obr. 14")
STRIPS, SUCTION = N_("metoda konečných pásů"), N_("Nýty při sání")
ONSET_SKIN, ONSET_STRINGER = N_("Boulení potahu"), N_("Boulení výztuhy")
COLUMN, RIVETED, WRINKLING = N_("Vzpěr panelu"), N_("Boulení mezi nýty"), N_("Zvlnění potahu")
BENDING, SHEARED = N_("Ohyb tlakem na potah"), N_("Smyk panelu")
TORN, TIES = N_("Potah s diagonálním tahem"), N_("Nýty při diagonálním tahu")
MOMENT = N_("prut s příčným zatížením, Niu, str. 626 až 628")
PARABOLA = N_("Rs² + Rc = 1, Niu, obr. 11.5.2")
OVERALL = N_("Stabilita vyztuženého válce")
LONG = 16.0                                    # poměr stran pole, od kterého se součinitel smyku už nemění; plovoucí přepážky
DENSE = 0.53                                   # největší b/R ve zkouškách, dvanáct výztuh po obvodu
AIR = N_("Tlak vzduchu na zakřivený potah program neposuzuje, nese ho hlavně obvodový tah v potahu. Zadejte p = 0 a tlak posuďte zvlášť.")


@dataclass(frozen=True)
class Skin:
    """Potah v boulení: účinná tloušťka a pevnost jádra u plátovaného plechu."""
    e: float
    nu: float
    fcy: float
    n: float
    t: float


@dataclass(frozen=True)
class SkinWave:
    """Boulení potahu v poli široké ``width`` mezi řadami nýtů; ``inner`` je pole pod výztuhou."""
    width: float
    inner: bool


@dataclass(frozen=True)
class Working:
    """Výztuha se spolupůsobícím potahem při napětí ``f`` ve výztuze."""
    f: float
    skin: float                                # napětí potahu u nýtů
    outer: float                               # nosná šířka v poli mezi výztuhami a pod výztuhou
    inner: float
    area: float                                # plocha přepočtená na modul výztuhy
    inertia: float
    load: float                                # síla [N]
    down: float                                # těžiště celku pod těžištěm výztuhy

    @property
    def radius(self) -> float:
        return math.sqrt(self.inertia / self.area)


def skin_of(part: Panel) -> Skin:
    m = part.skin
    return Skin(m.e, m.nu, m.core if m.clad else m.fcy, m.n, pl.cladding(m.clad, part.t) * part.t)


def bays(part: Panel) -> tuple[float, float]:
    """Šířka potahu mezi výztuhami a mezi řadami nýtů jedné výztuhy."""
    return part.b - part.spread, part.spread


def fixity(ratio: float) -> float:
    """Kc: tenký potah drží výztuha skoro jako vetknutý, tlustý ji pootočí a chová se jako kloubový."""
    return float(np.interp(ratio, *WIDE))


def stiff(part: Panel) -> float:
    """Modul výztuhy vztažený na celou tloušťku; plátování se při vybočení poddá a výztuhu neztužuje."""
    return _core(part) * part.material.e


def effective(skin: Skin, width: float, f: float) -> float:
    """Kolik ze šířky pole nese napětí ``f``; polovina je u každé řady nýtů."""
    if width <= 0 or f <= 0:
        return max(width, 0.0)
    return min(width, math.sqrt(fixity(width / skin.t) * pl.eta(f, skin.e, skin.fcy, skin.n) * skin.e / f) * skin.t)


def working(part: Panel, f: float) -> Working:
    s, skin, e = part.section, skin_of(part), stiff(part)
    top = min(f * skin.e / e, skin.fcy)
    outer, inner = (effective(skin, w, top) for w in bays(part))
    area = (outer + inner) * skin.t * skin.e / e
    arm = part.arm
    total = s.area + area
    down = area * arm / total
    inertia = s.iy + s.area * down ** 2 + area * (arm - down) ** 2 + area * skin.t ** 2 / 12
    return Working(f, top, outer, inner, total, inertia, f * s.area + top * (outer + inner) * skin.t, down)


def _support(sheet: Sheet, part: Panel) -> float:
    """Odpor potahu proti natočení jedné řady nýtů. Sousední výztuhy se natáčejí proti sobě a pole je drží momentem 2·D/w na radián,
    počítá se polovina. List už zná rozměry a materiál potahu."""
    sheet.given("p_n", part.pitch, "mm", N_("rozteč nýtů v řadě"))
    sheet.calc("D", "E_p*t_e**3/(12*(1 - nu**2))", "N·mm", N_("ohybová tuhost potahu"))
    sides = "2" if len(part.rows) == 1 else "1"              # u dvou řad má každá volné pole jen z jedné strany
    return sheet.calc("k_f", f"{sides}*D/(b - b_r)*min(1, (b - b_r)/(2*p_n))", "N",
                      N_("odpor potahu proti natočení řady nýtů, polovina tuhosti pole, u řídkých nýtů méně"))


def _spring(part: Panel) -> float:
    sheet = Sheet()
    _skin_short(sheet, part)
    return _support(sheet, part)


@lru_cache(maxsize=256)
def _waves(part: Panel) -> tuple[Strips, Wave | None, Wave | None]:
    """Boulení výztuhy při jednotkovém napětí; řady nýtů drží posun, natočení pružně brání potah."""
    s, m = part.section, part.material
    spring = _spring(part)
    held = tuple((r.wall, s.walls[r.wall][0], r.at, spring) for r in part.rows)
    strips = Strips(s, np.ones(len(s.points)), m.e, m.nu, lambda t: t * (pl.cladding(m.clad, t) if m.clad else 1.0), held)
    return strips, *lowest(strips, part.length, lambda _a: math.inf)


@dataclass(frozen=True)
class Beam:
    """Výztuha s potahem jako prut od žebra k žebru, zatížený osovou silou a tlakem na potah. Napětí jsou na modulu výztuhy."""
    part: Panel
    now: Working
    flow: float                                # Nx [N/mm]
    air: float                                 # příčné zatížení jedné výztuhy [N/mm], kladné tlačí na potah z vnější strany

    @property
    def arms(self) -> tuple[float, float]:
        """Vzdálenost vnějšího líce potahu a volného konce výztuhy od těžiště."""
        s, part = self.part.section, self.part
        low = float(-s.points[:, 1].min()) + part.foot / 2 + part.t
        high = max(float(s.points[n][1]) + (w[2] / 2 if abs(s.points[w[0]][1] - s.points[w[1]][1]) < 1e-3 else 0.0)
                   for w in s.walls for n in w[:2])
        return low - self.now.down, high + self.now.down

    def modulus(self, axial: float) -> float:
        """Tečný modul při osovém napětí, menší z výztuhy a potahu."""
        m, skin, e = self.part.material, skin_of(self.part), stiff(self.part)
        return e * min(pl.eta(axial, e, m.fcy, m.n), pl.eta(axial * skin.e / e, skin.e, skin.fcy, skin.n)) ** 2

    def at(self, x: float, c: float, middle: bool) -> tuple[float, float, float]:
        """Osové napětí a přídavek ohybu v líci potahu a na konci výztuhy při ``x`` násobku zatížení; tlak kladně."""
        axial = x * self.flow * self.part.b / self.now.area
        mu = max(axial, 0.0) * self.now.area * self.part.length ** 2 / (self.modulus(axial) * self.now.inertia)
        size = moments(c, mu)[0 if middle else 1] * x * self.air * self.part.length ** 2 * (1 if middle else -1)
        if not math.isfinite(size):
            size = math.copysign(1e30, size)
        skin, free = self.arms
        return axial, size * skin / self.now.inertia, -size * free / self.now.inertia

    def places(self) -> tuple[tuple[float, bool], ...]:
        return (self.part.cm, True), (self.part.cs, False)

    def peak(self, x: float, free: bool) -> float:
        """Největší tlakové napětí v potahu nebo na konci výztuhy."""
        return max(a + (f if free else s) for a, s, f in (self.at(x, c, middle) for c, middle in self.places()))

    def reach(self, limit: float, stress) -> float:
        """Násobek zatížení, při kterém ``stress(x)`` poprvé dosáhne meze; roste rychleji než zatížení."""
        high = 1.0
        while stress(high) < limit:
            high *= 2
            if high > 1e9:
                return math.inf
        return float(brentq(lambda x: min(stress(x), 2 * limit) - limit, 0.0, high, xtol=1e-12, rtol=1e-12))


def beam(part: Panel, flow: float, air: float, f: float | None = None) -> Beam:
    """Prut s potahem, který nese při napětí ``f`` ve výztuze; bez něj nese celý potah."""
    return Beam(part, working(part, 1e-6 if f is None else f), flow, air * part.b / 1000)


def _given(sheet: Sheet, part: Panel) -> Section:
    s, m = part.section, part.material
    sheet.head(N_("Výztuha"))
    sheet.given("A_s", s.area, "mm²", N_("plocha výztuhy ze střednic stěn"))
    pl.member_steps(sheet, m, part.thinnest, N_("modul pružnosti výztuhy"))
    sheet.given("F_cy", m.fcy, "MPa", N_("mez kluzu výztuhy v tlaku"), m.source)
    return s


def _skin(sheet: Sheet, part: Panel) -> Skin:
    skin, m = skin_of(part), part.skin
    sheet.head(N_("Potah"))
    sheet.given("b", part.b, "mm", N_("rozteč výztuh"))
    sheet.given("b_r", part.spread, "mm", N_("vzdálenost krajních řad nýtů jedné výztuhy"))
    sheet.given("t", part.t, "mm", N_("tloušťka potahu"))
    if m.clad:
        sheet.given("lam", pl.cladding(m.clad, part.t), "", N_("redukce tloušťky plátováním"), N_("Niu, obr. 11.2.6, str. 458"))
    sheet.calc("t_e", "lam*t" if m.clad else "t", "mm", N_("účinná tloušťka"))
    sheet.given("E_p", m.e, "MPa", N_("modul pružnosti potahu"), m.source)
    sheet.given("nu", m.nu, "", N_("Poissonovo číslo"), m.source)
    sheet.given("F_cyp", skin.fcy, "MPa", N_("mez kluzu potahu v tlaku"), m.source)
    sheet.given("n", m.n, "", N_("exponent křivky potahu, typická hodnota"), m.n_source)
    return skin


def _load(sheet: Sheet, part: Panel, flow: float) -> None:
    sheet.given("N_x", flow, "N/mm", N_("zadané zatížení na jednotku šířky, tlak kladně"))
    sheet.calc("P", "N_x*b", "N", N_("síla na jednu výztuhu s potahem"))


def _plastic(sheet: Sheet, skin: Skin, name: str, elastic: str) -> float:
    """Skutečné napětí potahu; list má potah pod vlastními symboly."""
    f = sheet.numeric(name, pl.reduced(sheet.values[elastic], skin.e, skin.fcy, skin.n), "MPa",
                      N_("skutečné napětí, řešení rovnice F = η · F_el"), pl.ETA_C)
    sheet.calc("eta_" + name.partition("_")[2], f"(1 + 0.002*E_p*n/F_cyp*({name}/F_cyp)**(n - 1))**(-1/2)", "",
               N_("plastická redukce při tomto napětí"), pl.ETA_C)
    return f


def _bent(sheet: Sheet, part: Panel, flow: float, air: float, limit: str, free: bool, shear: float = 0.0) -> float:
    """Násobek zatížení při vyboulení, když napětí od ohybu roste rychleji než zatížení; list ukáže stav při tomto násobku."""
    b, scale = beam(part, flow, air), 1.0 if free else part.skin.e / stiff(part)
    top = sheet.values[limit]
    x = b.reach(1.0, lambda x: max(b.peak(x, free) * scale, 0.0) / top + (x * shear) ** 2)
    if math.isinf(x):
        return x
    sheet.given("p", air, "kPa", N_("tlak na vnější stranu potahu, sání záporně"))
    sheet.numeric("x_cr", x, "", N_("násobek zadaného zatížení při vyboulení, osová síla s ohybem mezi žebry"), MOMENT)
    sheet.numeric("f", max(b.peak(x, free) * scale, 0.0), "MPa", N_("největší tlakové napětí při tomto násobku, celý potah nese"))
    sheet.calc("R_c", f"f/{limit}", "", N_("využití v tlaku"))
    return x


def _bow(sheet: Sheet, part: Panel) -> bool:
    """Parametr zakřivení pole mezi řadami nýtů; False, když přínos zakřivení program nezapočítává."""
    sheet.head(N_("Zakřivení"))
    sheet.given("R", part.radius, "mm", N_("poloměr zakřivení"))
    sheet.calc("Z", "w**2/(R*t_e)*sqrt(1 - nu**2)", "", N_("parametr zakřivení"), N_("Niu, obr. 11.4.1, str. 465"))
    if sheet.calc("y", "R/t_e", "", N_("štíhlost")) <= curved.ROUND:
        return True
    sheet.note(N_("R/t je větší než {n}, přínos zakřivení program nezapočítává.", n=curved.ROUND))
    return False


def _shear(sheet: Sheet, part: Panel, skin: Skin, shear: float, bowed: bool = False) -> float:
    """Boulení potahu smykem mezi řadami nýtů."""
    sheet.head(N_("Smyk v potahu"))
    sheet.given("N_xy", abs(shear), "N/mm", N_("zadaný smykový tok"))
    width, free = sheet.values["w"], bool(part.radius and part.floating)
    sheet.given("L", part.length, "mm", N_("délka mezi žebry"))
    flat = "5.34" if free else "5.34 + 4*(w/L)**2" if part.length >= width else "5.34*(w/L)**2 + 4"
    if free:
        sheet.note(N_("Plovoucí přepážky potah nepodpírají, pole mezi výztuhami se proto bere jako velmi dlouhé."))
    sheet.calc("k_s0" if bowed else "k_s", flat, "", N_("součinitel boulení smykem, kloubové okraje"), N_("Gerard, Becker, NACA TN 3781"))
    if bowed:
        ratio = LONG if free else part.length / width
        none, bent = curved.buckling(ratio, 0.0, 0.0, 1.0), curved.buckling(ratio, sheet.values["Z"], 0.0, 1.0)
        sheet.numeric("k_s1", bent.factor - none.factor, "", N_("přínos zakřivení, řešení Donnellovy rovnice pro kloubové okraje"),
                      N_("vlastní číslo, {m} × {n} členů", m=bent.terms[0], n=bent.terms[1]))
        sheet.calc("k_s", "k_s0 + k_s1/1.16", "", N_("součinitel zakřivené desky ve smyku, přínos snížený na průměr zkoušek"),
                   "NACA TN 3783")
    sheet.calc("F_s_el", "k_s*pi**2*E_p/(12*(1 - nu**2))*(t_e/w)**2", "MPa", N_("pružné kritické smykové napětí"), N_("Niu, rov. 11.3.1"))
    sheet.calc("G", "E_p/(2*(1 + nu))", "MPa", N_("modul ve smyku"), pl.ETA_S)
    sheet.calc("F_sy", "0.55*F_cyp", "MPa", N_("mez kluzu ve smyku"), pl.ETA_S)
    v = sheet.values
    sheet.numeric("F_s", pl.reduced(v["F_s_el"], v["G"], v["F_sy"], skin.n), "MPa", N_("skutečné napětí, řešení rovnice F = η · F_el"),
                  pl.ETA_S)
    sheet.calc("eta_s", "(1 + 0.002*G*n/F_sy*(F_s/F_sy)**(n - 1))**(-1/2)", "", N_("plastická redukce při tomto napětí"), pl.ETA_S)
    return sheet.calc("R_s", "N_xy/(t_e*F_s)", "", N_("využití ve smyku při zadaném zatížení"))


def onset_skin(part: Panel, loads: tuple[float, ...], project: Project) -> Check:
    flow, shear, air = loads
    sheet = Sheet()
    _given(sheet, part)
    skin = _skin(sheet, part)
    _load(sheet, part, flow)
    if flow <= 0 and not shear and not air:
        sheet.note(N_("Tažený panel se neboulí."))
        return onset_check(project, part, sheet, math.inf, None, None, ONSET_SKIN)
    between, under = bays(part)
    inner = under > between
    sheet.head(N_("Šířka pole") if part.radius else N_("Pružné boulení"))
    sheet.calc("w", "b_r" if inner else "b - b_r", "mm", N_("šířka potahu mezi řadami nýtů pod výztuhou") if inner else
               N_("šířka potahu mezi řadami nýtů sousedních výztuh"))
    bowed = bool(part.radius) and _bow(sheet, part)
    if part.radius:
        sheet.head(N_("Pružné boulení"))
    sheet.given("k", 4.0, "", N_("dlouhá deska s kloubovými okraji, tuhost výztuhy v kroucení se nezapočítává"), N_("Niu, obr. 11.3.1"))
    if bowed:
        sheet.calc("gamma", "1 - 0.901*(1 - exp(-sqrt(y)/16))", "", N_("redukce na nepřesnost tvaru"), "NASA SP-8007")
        u = sheet.calc("u", "12*(gamma*Z)**2/pi**4", "", N_("přínos zakřivení"), N_("lineární teorie, NACA TN 3783"))
        sheet.calc("k_c", "2*sqrt(u)" if u > sheet.values["k"] ** 2 else "k + u/k", "", N_("součinitel zakřivené desky v tlaku"))
    sheet.calc("F_c_el", f"{'k_c' if bowed else 'k'}*pi**2*E_p/(12*(1 - nu**2))*(t_e/w)**2", "MPa",
               N_("pružné kritické napětí potahu"), N_("Niu, rov. 11.3.1"))
    _plastic(sheet, skin, "F_c", "F_c_el")
    r = _shear(sheet, part, skin, shear, bowed) if shear else 0.0
    if flow < 0 and shear:
        sheet.note(N_("Tah desku stabilizuje, program ho nezapočítává."))
    sheet.head(N_("Vyboulení"))
    if air:
        x = _bent(sheet, part, max(flow, 0.0) if shear else flow, air, "F_c", False, r)
        if math.isinf(x):
            sheet.note(N_("Potah je při tomto zatížení všude tažený a neboulí se."))
        elif shear:
            sheet.calc("x_i", "sqrt(max(1 - R_c, 0))/R_s", "", N_("kontrola interakční rovnicí, musí vyjít stejný násobek"), PARABOLA)
    elif flow > 0:
        sheet.calc("f", "P/(A_s*E/E_p + b*t_e)", "MPa", N_("napětí v potahu před vyboulením"))
        if shear:
            sheet.calc("R_c", "f/F_c", "", N_("využití v tlaku"))
            x = sheet.calc("x_cr", "2/(R_c + sqrt(R_c**2 + 4*R_s**2))", "", N_("násobek zadaného zatížení při vyboulení"), PARABOLA)
        else:
            x = sheet.calc("x_cr", "F_c/f", "", N_("násobek zadaného zatížení při vyboulení"))
    else:
        x = sheet.calc("x_cr", "1/R_s", "", N_("násobek zadaného zatížení při vyboulení"))
    picture = None if math.isinf(x) else SkinWave(max(between, under), inner)
    return onset_check(project, part, sheet, x, picture, None, ONSET_SKIN)


def onset_stringer(part: Panel, loads: tuple[float, ...], project: Project) -> Check:
    flow, _, air = loads
    sheet, picture, x = Sheet(), None, math.inf
    _given(sheet, part)
    m = part.material
    sheet.given("n", m.n, "", N_("exponent křivky, typická hodnota"), m.n_source)
    _skin_short(sheet, part)
    _load(sheet, part, flow)
    strips, wave, _ = _waves(part)
    if wave is not None and (flow > 0 or air):
        sheet.head(N_("Boulení výztuhy na potahu"))
        sheet.note(N_("Řady nýtů drží patu výztuhy proti posunu, natočení jí brání ohyb potahu mezi výztuhami."))
        _support(sheet, part)
        text = N_("pružné kritické napětí, půlvlna {a:.0f} mm", a=wave.length)
        if m.clad:                                           # plasticita se řídí napětím v jádru, zatížení jmenovitou tloušťkou
            sheet.numeric("F_n", wave.factor, "MPa", text, STRIPS)
            sheet.calc("F_j_el", "F_n/lam_v", "MPa", N_("totéž v jádru plátované stěny"))
            sheet.given("F_cyj", m.core, "MPa", N_("mez kluzu jádra v tlaku"), m.source)
            pl.compression(sheet, "F_j", "F_j_el", "F_cyj", "E_0")
            sheet.calc("F_c", "lam_v*F_j", "MPa", N_("kritické napětí vztažené na celou tloušťku"))
        else:
            sheet.numeric("F_c_el", wave.factor, "MPa", text, STRIPS)
            pl.compression(sheet, "F_c", "F_c_el")
        if air:
            sheet.note(N_("Ohyb tlačí jen část průřezu. Největší napětí na volném konci výztuhy se bere jako stejnoměrné."))
            x = _bent(sheet, part, flow, air, "F_c", True)
        else:
            sheet.calc("f", "P/(A_s + b*t_e*E_p/E)", "MPa", N_("napětí ve výztuze, celý potah nese"))
            x = sheet.calc("x_cr", "F_c/f", "", N_("násobek zadaného zatížení při vyboulení"))
        picture = None if math.isinf(x) else strips.mode(wave.length)
    return replace(onset_check(project, part, sheet, x, picture, None, ONSET_STRINGER), key="stringer")


def _core(part: Panel) -> float:
    """Nejmenší podíl jádra na tloušťce stěn výztuhy."""
    return pl.core(part.material, part.thinnest)


def _skin_short(sheet: Sheet, part: Panel) -> None:
    sheet.given("b", part.b, "mm", N_("rozteč výztuh"))
    sheet.given("b_r", part.spread, "mm", N_("vzdálenost krajních řad nýtů jedné výztuhy"))
    sheet.given("t_e", skin_of(part).t, "mm", N_("účinná tloušťka potahu"))
    sheet.given("E_p", part.skin.e, "MPa", N_("modul pružnosti potahu"), part.skin.source)
    sheet.given("nu", part.skin.nu, "", N_("Poissonovo číslo potahu"), part.skin.source)


def tangent(part: Panel) -> Working:
    """Druhý postup z Niua: Euler s tečným modulem bez vlivu cripplingu. Nejvýš mez kluzu, jen pro srovnání."""
    skin, m, e, length = skin_of(part), part.material, stiff(part), part.length / math.sqrt(part.c)

    def miss(f: float) -> float:
        now = working(part, f)
        own = pl.eta(f, e, m.fcy, m.n) ** 2 * e * part.section.area
        other = pl.eta(now.skin, skin.e, skin.fcy, skin.n) ** 2 * e * (now.area - part.section.area)
        return math.pi ** 2 * (own + other) / now.area / (length / now.radius) ** 2 - f
    return working(part, m.fcy if miss(m.fcy) > 0 else brentq(miss, 1e-3, m.fcy))


def crippled(sheet: Sheet, part: Panel, flow: float, whole: bool = False) -> tuple[float, Note | None]:
    """Crippling samotné výztuhy po segmentech; celý postup je jen v listu vzpěru, jinde se uvede výsledek."""
    skin = skin_of(part)
    stress = flow * part.b / (part.section.area + part.b * skin.t * skin.e / stiff(part))       # celý potah nese
    work = sheet if whole else Sheet(values=dict(sheet.values))
    if whole:
        sheet.head(N_("Crippling výztuhy"))
    fcc, trouble = segments(work, part, np.full(len(part.section.points), stress))      # type: ignore[arg-type]
    if not whole:
        sheet.numeric("F_cc", fcc, "MPa", N_("napětí při cripplingu výztuhy, postup je v listu Vzpěr panelu"))
    return fcc, trouble


def column(part: Panel, flow: float, project: Project) -> Check:
    sheet, picture = Sheet(), None
    s = _given(sheet, part)
    skin = _skin(sheet, part)
    _load(sheet, part, flow)
    if flow <= 0:
        sheet.note(N_("Tažený panel nevybočí."))
        return judged("column", COLUMN, ULTIMATE, math.inf, project.required, sheet)
    fcc, trouble = crippled(sheet, part, flow, True)
    if trouble:
        return unjudged("column", COLUMN, ULTIMATE, trouble, BEYOND, sheet)
    sheet.head(N_("Vzpěr se spolupůsobícím potahem"))
    sheet.given("L", part.length, "mm", N_("délka mezi žebry"))
    sheet.given("c", part.c, "", N_("uložení konců"), N_("L' = L/√c"))
    strips, _, trip = _waves(part)
    if trip is not None:
        _support(sheet, part)
        sheet.numeric("F_d", trip.factor, "MPa", N_("pružné napětí při klopení výztuhy kolem nýtů, půlvlna {a:.0f} mm", a=trip.length),
                      STRIPS)
    limit = trip.factor if trip is not None else math.inf

    def euler(w: Working, most: float = limit) -> float:
        return min(math.pi ** 2 * stiff(part) * part.c * (w.radius / part.length) ** 2, most)

    def johnson(f: float) -> float:
        return fcc * (1 - fcc / (4 * f)) if f > fcc / 2 else f
    f = brentq(lambda f: johnson(euler(working(part, f))) - f, 1e-6 * fcc, fcc * (1 + 1e-9), xtol=1e-9 * fcc)
    now = working(part, f)
    sheet.note(N_("Spolupůsobící šířka závisí na napětí a napětí na šířce. Následující hodnoty patří k jejich společnému řešení."))
    sheet.numeric("F_p", now.skin, "MPa", N_("napětí v potahu u nýtů, nejvýš mez kluzu potahu"))
    between, under = bays(part)
    sheet.calc("eta_p", "(1 + 0.002*E_p*n/F_cyp*(F_p/F_cyp)**(n - 1))**(-1/2)", "", N_("plastická redukce potahu"), pl.ETA_C)
    names = []
    for name, width, text in (("1", between, N_("nosná šířka potahu mezi výztuhami")), ("2", under, N_("nosná šířka potahu pod výztuhou"))):
        if width > 0:
            sheet.given(f"K_{name}", fixity(width / skin.t), "", N_("vetknutí potahu do výztuh pro šířku {w:.1f} mm", w=width), WIDTH)
            sheet.calc(f"w_{name}", f"min({'b - b_r' if name == '1' else 'b_r'}, sqrt(K_{name}*eta_p*E_p/F_p)*t_e)", "mm", text, WIDTH)
            names.append(f"w_{name}")
    sheet.calc("A_p", f"({' + '.join(names)})*t_e", "mm²", N_("plocha nosného potahu"))
    sheet.numeric("rho", now.radius, "mm", N_("poloměr setrvačnosti výztuhy s nosným potahem, ohyb kolmo k potahu"))
    formula = "pi**2*E*c*(rho/L)**2"
    v = sheet.values
    sheet.calc("F_e", formula if trip is None else f"min({formula}, F_d)", "MPa", N_("pružné napětí při vybočení"), N_("Euler"))
    if trip is not None and v["F_e"] == v["F_d"]:
        picture = strips.mode(trip.length)
        sheet.note(N_("Rozhoduje klopení výztuhy kolem řady nýtů."))
    if v["F_e"] > fcc / 2:
        sheet.calc("F", "F_cc*(1 - F_cc/(4*F_e))", "MPa", N_("Johnsonova parabola"), JOHNSON)
    else:
        sheet.calc("F", "F_e", "MPa", N_("pružné vybočení, pod polovinou napětí při cripplingu"), JOHNSON)
    sheet.calc("P_c", "F*A_s + F_p*A_p", "N", N_("únosnost výztuhy s potahem"))
    known = part.tested
    if known:
        corners, table = CORNERS[known]
        thin = min(w[2] for w in s.walls)
        top = "0.8" if known == "H" else "1"
        sheet.head(N_("Krátký panel podle zkoušek"))
        sheet.given("g", corners, "", N_("počet rohů a řad nýtů"), GERARD)
        sheet.given("t_w", thin, "mm", N_("nejmenší tloušťka výztuhy"))
        sheet.given("beta", float(np.interp(thin / skin.t, *zip(*table, strict=True))), "", N_("součinitel ze zkoušek panelů"), GERARD)
        sheet.calc("A_c", "A_s + b*t_e", "mm²", N_("plná plocha výztuhy s potahem"))
        sheet.calc("F_m", "(F_cy*A_s + F_cyp*b*t_e)/A_c", "MPa", N_("vážená mez kluzu"), GERARD)
        sheet.calc("F_g", f"F_m*min({top}, beta*(g*t_w*t_e/A_c*sqrt({'E_0' if part.material.clad else 'E'}/F_m))**0.85)", "MPa",
                   N_("průměrné napětí při zhroucení krátkého panelu"), GERARD)
        sheet.calc("P_g", "F_g*A_c", "N", N_("únosnost krátkého panelu"))
    other = tangent(part)
    sheet.head(N_("Srovnání"))
    sheet.numeric("N_v", other.load / part.b, "N/mm",
                  N_("Euler s tečným modulem bez vlivu cripplingu, {f:.0f} MPa; nerozhoduje", f=other.f), N_("Niu, rov. 14.4.4, str. 620"))
    if picture:
        free = brentq(lambda f: johnson(euler(working(part, f), math.inf)) - f, 1e-6 * fcc, fcc * (1 + 1e-9), xtol=1e-9 * fcc)
        sheet.numeric("N_o", working(part, free).load / part.b, "N/mm", N_("únosnost, kdyby se výztuha neklopila; nerozhoduje"))
    sheet.head(N_("Posouzení"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    sheet.calc("N_c", "min(P_c, P_g)/b" if known else "P_c/b", "N/mm", N_("únosnost na jednotku šířky"))
    rf = sheet.calc("RF", "N_c/(j_u*N_x)", "", N_("rezerva do zhroucení panelu"))
    return judged("column", COLUMN, ULTIMATE, rf, project.required, sheet, picture)


def riveted(part: Panel, flow: float, project: Project) -> Check:
    """Vyboulení potahu mezi nýty jedné řady."""
    sheet = Sheet()
    _given(sheet, part)
    skin = _skin(sheet, part)
    _load(sheet, part, flow)
    if flow <= 0:
        sheet.note(N_("Tažený panel se neboulí."))
        return judged("rivets", RIVETED, ULTIMATE, math.inf, project.required, sheet)
    fcc, trouble = crippled(sheet, part, flow)
    if trouble:
        return unjudged("rivets", RIVETED, ULTIMATE, trouble, BEYOND, sheet)
    sheet.head(N_("Boulení mezi nýty"))
    sheet.given("s", part.pitch, "mm", N_("rozteč nýtů"))
    sheet.given("c", RIVETS[part.rivets], "", N_("vetknutí plechu pod hlavou nýtu"), N_("Niu, str. 613 a 614"))
    sheet.calc("F_r_el", "0.9*c*E_p*(t_e/s)**2", "MPa", N_("pružné napětí při boulení mezi nýty"), N_("Niu, rov. 14.3.1, str. 613"))
    _plastic(sheet, skin, "F_r", "F_r_el")
    stress = sheet.calc("F_v", "min(F_r*E/E_p, F_cc)", "MPa", N_("napětí ve výztuze v tu chvíli, nejvýš crippling"))
    now = working(part, stress)
    sheet.numeric("A_p", (now.outer + now.inner) * skin.t, "mm²", N_("plocha nosného potahu při tomto napětí"), WIDTH)
    sheet.calc("N_r", "(F_v*A_s + min(F_v*E_p/E, F_cyp)*A_p)/b", "N/mm", N_("zatížení panelu při tomto napětí"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    rf = sheet.calc("RF", "N_r/(j_u*N_x)", "", N_("rezerva do vyboulení mezi nýty"))
    return judged("rivets", RIVETED, ULTIMATE, rf, project.required, sheet)


def wrinkling(part: Panel, flow: float, project: Project, air: float = 0.0) -> Check:
    """Potah se zvlní i s patou výztuhy; vlna je delší než rozteč nýtů a nýty táhne. Rozhoduje horší z řad nýtů."""
    return min(_wrinkles(part, flow, project, air), key=_worse)


def _worse(check: Check) -> tuple[float, ...]:
    """Pořadí kontrol od nejhorší; z neposouzených ta, která potřebuje nejsilnější nýt."""
    return *weight(check), -check.sheet.values.get("P_m", 0.0)


def _wrinkles(part: Panel, flow: float, project: Project, air: float) -> list[Check]:
    """Zvlnění pro každou řadu nýtů, a když je pata mezi dvěma stojinami nebo mění tloušťku, pro každou možnost."""
    return [_wrinkled(part, flow, project, air, row, *hold) for row in part.rows for hold in row.holds]


def _wrinkled(part: Panel, flow: float, project: Project, air: float, row: Row, stem: Stem, thick: float) -> Check:
    sheet = Sheet()
    _given(sheet, part)
    skin = _skin(sheet, part)
    _load(sheet, part, flow)
    if flow <= 0:
        sheet.note(N_("Tažený panel se nezvlní."))
        return judged("wrinkling", WRINKLING, ULTIMATE, math.inf, project.required, sheet)
    fcc, trouble = crippled(sheet, part, flow)
    sheet.head(N_("Zvlnění potahu"))
    sheet.given("t_w", stem.t, "mm", N_("tloušťka stojiny"))
    sheet.given("t_a", thick, "mm", N_("tloušťka paty"))
    sheet.given("b_w", stem.height, "mm", N_("výška stojiny mezi střednicemi"))
    sheet.given("b_o", abs(row.y - stem.root), "mm", N_("řada nýtů od střednice stojiny"))
    sheet.given("s", part.pitch, "mm", N_("rozteč nýtů"))
    sheet.given("d", part.d, "mm", N_("průměr nýtu"))
    far, step = sheet.values["b_o"] / thick, part.pitch / part.d
    if not 65000 < part.skin.e < 80000:
        trouble = trouble or N_("Zvlnění potahu je odvozené ze zkoušek hliníkových panelů, pro jiný materiál neplatí.")
    elif far > 11 or step > 14:
        trouble = trouble or N_("Nýty jsou dál od stojiny nebo řidší, než kam sahají zkoušky (bo/ta nejvýš 11, s/d nejvýš 14).")
    elif part.d < 0.9 * part.t:
        trouble = trouble or N_("Průměr nýtu je menší než 0,9 tloušťky potahu, tak slabé nýty zkoušky nepokrývají.")
    if trouble:
        return unjudged("wrinkling", WRINKLING, ULTIMATE, trouble, BEYOND, sheet)
    sheet.numeric("q", float(OFFSET((max(far, 5), max(step, 3)))), "",
                  N_("poměr účinného odsazení nýtů k tloušťce paty, odečet z grafu"), SEMONIAN)
    sheet.calc("f_o", "q*t_a", "mm", N_("účinné odsazení nýtů"))
    sheet.calc("F_w_el", "E_p/(1 - nu**2)*sqrt(t_e/(3*b)*(min(t_w, t_a)/f_o)**3*(3*f_o/b_w + 1)/(3*f_o/b_w + 4))", "MPa",
               N_("pružné napětí při zvlnění"), SEMONIAN)
    _plastic(sheet, skin, "F_w", "F_w_el")
    sheet.calc("N_w", "(F_w*b*t_e + min(F_w*E/E_p, F_cc)*A_s)/b", "N/mm", N_("únosnost krátkého panelu při zvlnění"),
               N_("NACA TN 3785, rov. 16 a 17"))
    sheet.head(N_("Nýty"))
    sheet.given("m", len(part.rows), "", N_("počet řad nýtů jedné výztuhy"))
    sheet.calc("P_n", "E_p/(1 - nu**2)/q**3*(3*q + b_w/t_w)/(3*q + 4*b_w/t_w)*t/5*s/m", "N",
               N_("tah v jednom nýtu při zvlnění"), N_("Niu, rov. 14.4.7, str. 625"))
    alone = sheet.values["N_w"] / (project.to_ultimate * flow)
    if not part.pull and alone < project.passing:
        sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
        sheet.note(N_("Chybí únosnost nýtů. Nevyhovuje ale už to, co zadané je."))
        rf = sheet.calc("RF", "N_w/(j_u*N_x)", "", N_("rezerva do zvlnění potahu"))
        return judged("wrinkling", WRINKLING, ULTIMATE, rf, project.required, sheet)
    if not part.pull:
        if air < 0:
            _sucked(sheet, part, air)
        sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
        sheet.given("RF_m", project.required, "", N_("požadovaná rezerva"))
        sheet.calc("P_m", f"RF_m*j_u*(P_n*N_x/N_w{' + Q' if air < 0 else ''})", "N", N_("nejmenší únosnost nýtu pro zadané zatížení"))
        return unjudged("wrinkling", WRINKLING, ULTIMATE, _weak(sheet), OPEN, sheet)
    sheet.given("P_t", part.pull, "N", N_("únosnost nýtu v tahu"), N_("zadal uživatel"))
    if air < 0:
        _sucked(sheet, part, air)
    sheet.head(N_("Posouzení"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    formula = "min(N_w/N_x, P_t/(P_n*N_x/N_w + Q))/j_u" if air < 0 else "N_w*min(1, P_t/P_n)/(j_u*N_x)"
    rf = sheet.calc("RF", formula, "", N_("rezerva do zvlnění potahu nebo utržení nýtů"))
    return judged("wrinkling", WRINKLING, ULTIMATE, rf, project.required, sheet)


def _weak(sheet: Sheet, sheared: bool = False) -> Note:
    if sheared:
        return N_("Zadejte únosnost nýtu v tahu. Pro zadané zatížení bez smyku musí jeden nýt unést aspoň {p} N, se smykem může být "
                  "potřeba víc.", p=math.ceil(sheet.values["P_m"]))
    return N_("Zadejte únosnost nýtu v tahu. Pro zadané zatížení musí jeden nýt unést aspoň {p} N.", p=math.ceil(sheet.values["P_m"]))


def _sucked(sheet: Sheet, part: Panel, air: float) -> float:
    sheet.given("p", -air, "kPa", N_("sání na vnější straně potahu"))
    sheet.given("b", part.b, "mm", N_("rozteč výztuh"))
    sheet.given("s", part.pitch, "mm", N_("rozteč nýtů"))
    sheet.given("m", len(part.rows), "", N_("počet řad nýtů jedné výztuhy"))
    return sheet.calc("Q", "p/1000*b*s/m", "N", N_("tah v jednom nýtu od sání"))


def suction(part: Panel, air: float, project: Project) -> Check:
    """Sání táhne potah od výztuh i bez tlaku podél nich."""
    sheet = Sheet()
    force = _sucked(sheet, part, air)
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    sheet.note(N_("Páčení hlavy nýtu ohybem potahu výpočet nezahrnuje."))
    if not part.pull:
        reason = N_("Zadejte únosnost nýtu v tahu. Sání při početním zatížení táhne za jeden nýt {p:.0f} N.", p=force * project.to_ultimate)
        return unjudged("suction", SUCTION, ULTIMATE, reason, OPEN, sheet)
    sheet.given("P_t", part.pull, "N", N_("únosnost nýtu v tahu"), N_("zadal uživatel"))
    rf = sheet.calc("RF", "P_t/(j_u*Q)", "", N_("rezerva nýtů při sání"))
    return judged("suction", SUCTION, ULTIMATE, rf, project.required, sheet)


def _free_wall(part: Panel, values: dict[str, float]) -> float:
    """Napětí při cripplingu stěny na volném konci výztuhy; vodorovná stěna má přednost před stojinou."""
    s = part.section
    top = float(s.points[:, 1].max()) - 1e-3
    flat = [i for i, w in enumerate(s.walls) if min(s.points[w[0]][1], s.points[w[1]][1]) > top]
    near = flat or [i for i, w in enumerate(s.walls) if max(s.points[w[0]][1], s.points[w[1]][1]) > top]
    found = [values[f"F_{i + 1}"] for i in near if f"F_{i + 1}" in values]      # stěna spojená s jinou je pod číslem té první
    return min(found or [v for k, v in values.items() if k[:2] == "F_" and k[2:].isdigit()])


def bending(part: Panel, loads: tuple[float, ...], project: Project, basis: tuple[Check, ...]) -> Check:
    """Prut s osovou silou a tlakem na potah: uprostřed mezi žebry a nad žebrem. ``basis`` jsou vzpěr, boulení mezi nýty a zvlnění."""
    flow, _, air = loads
    sheet, m = Sheet(), part.material
    _given(sheet, part)
    _skin(sheet, part)
    _load(sheet, part, flow)
    sheet.given("p", air, "kPa", N_("tlak na vnější stranu potahu, sání záporně"))
    sheet.calc("w_p", "abs(p)/1000*b", "N/mm", N_("příčné zatížení jedné výztuhy"))
    sheet.given("L", part.length, "mm", N_("délka mezi žebry"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    bad = next((c for c in basis if "F" not in c.sheet.values and c.key == "column"), None)
    if bad:
        return unjudged("bending", BENDING, ULTIMATE, bad.reason, BEYOND, sheet)  # type: ignore[arg-type]
    v = {k: c.sheet.values for k, c in ((c.key, c) for c in basis)}
    f = v["column"]["F"]
    b = beam(part, project.to_ultimate * flow, project.to_ultimate * air, f)
    skin_arm, free_arm = b.arms

    sheet.head(N_("Dovolená napětí"))
    sheet.given("F_1", b.now.skin, "MPa", N_("potah při vzpěru panelu"), N_("list Vzpěr panelu"))
    sheet.given("F_2", v["rivets"]["F_r"], "MPa", N_("potah mezi nýty"), N_("list Boulení mezi nýty"))
    names = "F_1, F_2"
    unknown = None if "F_w" in v["wrinkling"] else next(c.reason for c in basis if c.key == "wrinkling")
    if not unknown:
        sheet.given("F_3", v["wrinkling"]["F_w"], "MPa", N_("potah při zvlnění"), N_("list Zvlnění potahu"))
        names += ", F_3"
        need, hold = v["wrinkling"]["P_n"], part.pull                        # nýty drží potah u výztuhy, aby se nezvlnil
        if hold:
            sheet.given("P_n", need, "N", N_("tah v jednom nýtu při zvlnění"), N_("list Zvlnění potahu"))
            sheet.given("P_t", hold, "N", N_("únosnost nýtu v tahu"), N_("zadal uživatel"))
    sheet.calc("F_p", f"min({names})", "MPa", N_("dovolené tlakové napětí potahu"))
    sheet.given("F_4", _free_wall(part, v["column"]), "MPa", N_("crippling stěny na volném konci výztuhy"), N_("list Vzpěr panelu"))
    trip = _waves(part)[2]
    if trip is not None:
        core = _core(part)
        sheet.numeric("F_5", core * pl.reduced(trip.factor / core, m.e, m.core if m.clad else m.fcy, m.n), "MPa",
                      N_("klopení výztuhy kolem nýtů"), STRIPS)
    sheet.calc("F_v", "min(F_4, F_5)" if trip is not None else "F_4", "MPa", N_("dovolené tlakové napětí volného konce výztuhy"))
    for name, metal, text in (("F_tp", part.skin, N_("dovolené tahové napětí potahu, pevnost a kluz při provozním zatížení")),
                              ("F_tv", m, N_("dovolené tahové napětí výztuhy, pevnost a kluz při provozním zatížení"))):
        sheet.numeric(name, min(metal.ftu, metal.fty * project.safety), "MPa", text, metal.source)

    sheet.head(N_("Průřez s nosným potahem"))
    sheet.numeric("A", b.now.area, "mm²", N_("plocha přepočtená na modul výztuhy, nosný potah z listu Vzpěr panelu"))
    sheet.numeric("I", b.now.inertia, "mm⁴", N_("moment setrvačnosti"))
    sheet.numeric("z_p", skin_arm, "mm", N_("těžiště od vnějšího líce potahu"))
    sheet.numeric("z_v", free_arm, "mm", N_("těžiště od volného konce výztuhy"))

    ratio, found, squeezed, least = part.skin.e / stiff(part), [], False, 0.0
    for tag, (c, middle) in zip("ab", b.places(), strict=True):
        skin_pressed = (air > 0) == middle
        sheet.head(N_("Uprostřed mezi žebry") if middle else N_("Nad žebrem"))
        sheet.given(f"c_{tag}", c, "", N_("uložení konců pro tento moment, 1 kloub, 4 vetknutí"), N_("Niu, str. 626"))
        limit, arm, scale = ("F_p", "z_p", "*E_p/E") if skin_pressed else ("F_v", "z_v", "")
        pull, other = ("F_tv", "z_v") if skin_pressed else ("F_tp", "z_p")
        k = ratio if skin_pressed else 1.0

        def pressed(x: float, c: float = c, middle: bool = middle, at: int = 1 if skin_pressed else 2, k: float = k) -> float:
            now = b.at(x, c, middle)
            return (now[0] + now[at]) * k

        def pulled(x: float, c: float = c, middle: bool = middle, at: int = 2 if skin_pressed else 1,
                   k: float = 1.0 if skin_pressed else ratio) -> float:
            now = b.at(x, c, middle)
            return -(now[0] + now[at]) * k
        x = b.reach(sheet.values[limit], pressed)
        y = b.reach(sheet.values[pull], pulled)
        if c <= 1 and not middle:
            sheet.note(N_("Kloub nad žebrem nepřenáší moment."))
            continue
        if math.isinf(x):
            sheet.note(N_("Tah od osové síly převáží tlak od ohybu."))
        else:
            axial = b.at(x, c, middle)[0]
            sheet.numeric(f"x_{tag}", x, "",
                          N_("násobek početního zatížení, při kterém potah dosáhne dovoleného tlaku") if skin_pressed else
                          N_("násobek početního zatížení, při kterém volný konec výztuhy dosáhne dovoleného tlaku"))
            sheet.calc(f"f_{tag}", f"x_{tag}*j_u*N_x*b/A", "MPa", N_("osové napětí při tomto násobku"))
            sheet.numeric(f"E_{tag}", b.modulus(axial), "MPa", N_("tečný modul při tomto napětí"), pl.ETA_C)
            sheet.calc(f"mu_{tag}", f"max(f_{tag}, 0)*A*L**2/(E_{tag}*I)", "", N_("poměr osové síly k ohybové tuhosti"),
                       N_("Niu, rov. 14.4.8"))
            sheet.numeric(f"m_{tag}", moments(c, sheet.values[f"mu_{tag}"])[0 if middle else 1], "",
                          N_("součinitel momentu M/(w·L²), přesné řešení prutu"), MOMENT)
            sheet.calc(f"M_{tag}", f"m_{tag}*x_{tag}*j_u*w_p*L**2/1000", "N·m", N_("ohybový moment"))
            sheet.calc(f"s_{tag}", f"(f_{tag} + 1000*M_{tag}*{arm}/I){scale}", "MPa",
                       N_("tlakové napětí, rovná se dovolenému {limit:.4g} MPa", limit=sheet.values[limit]))
            found.append(f"x_{tag}")
            if skin_pressed and not unknown:
                sucked = max(-air, 0.0) * project.to_ultimate / 1000 * part.b * part.pitch / len(part.rows)
                share = sheet.values["F_3"] / need

                def torn(x: float, pressed=pressed, more: float = sucked * share) -> float:
                    return pressed(x) + x * more
                least = max(least, torn(project.required) / share)
                if hold and (z := b.reach(hold * share, torn)) < x:
                    sheet.numeric(f"n_{tag}", z, "", N_("násobek početního zatížení, při kterém zvlnění a sání utrhnou nýt"))
                    found.append(f"n_{tag}")
            squeezed = squeezed or skin_pressed
        if math.isfinite(y):
            sheet.numeric(f"y_{tag}", y, "", N_("násobek početního zatížení, při kterém tah na opačné straně dosáhne {f:.4g} MPa",
                                                f=sheet.values[pull]))
            found.append(f"y_{tag}")
    sheet.note(N_("Místní ohyb potahu tlakem mezi výztuhami výpočet nezahrnuje."))
    sheet.head(N_("Posouzení"))
    if not found:
        sheet.note(N_("Žádné z míst nedosáhne dovoleného napětí."))
        return judged("bending", BENDING, ULTIMATE, math.inf, project.required, sheet)
    rf = sheet.calc("RF", f"min({', '.join(found)})" if len(found) > 1 else found[0], "", N_("rezerva do porušení ohybem s osovou silou"))
    if unknown and squeezed and rf >= project.passing:      # potah je tlačený a mez při zvlnění chybí
        return unjudged("bending", BENDING, ULTIMATE, unknown, BEYOND, sheet)
    if squeezed and not unknown and not hold and rf >= project.passing:
        sheet.numeric("P_m", least, "N", N_("nejmenší únosnost nýtu pro zadané zatížení"))
        return unjudged("bending", BENDING, ULTIMATE, _weak(sheet), OPEN, sheet)
    return judged("bending", BENDING, ULTIMATE, rf, project.required, sheet)


def _outside(part: Panel) -> Note | None:
    """Proč se panel s diagonálním tahem nedá posoudit."""
    if not (dt.family(part.skin) and dt.family(part.material)):
        return dt.NO_ALLOY
    if part.rivets == "countersunk":
        return N_("Dovolená napětí potahu s diagonálním tahem neplatí pro zapuštěné nýty.")
    if part.b > part.length:
        return N_("Rozteč výztuh je větší než rozteč žeber, takový panel zkoušky s diagonálním tahem nepokrývají.")
    if part.radius and part.b > DENSE * part.radius:
        return N_("Rozteč výztuh je větší než 0,53 poloměru potahu, tedy méně než dvanáct výztuh po obvodu. Takový panel zkoušky "
                  "s diagonálním tahem nepokrývají.")
    if part.foot < 0.6 * part.t:
        return N_("Pata výztuhy je tenčí než 0,6 tloušťky potahu, takové výztuhy zkoušky s diagonálním tahem nepokrývají.")
    return None


def tensioned(part: Panel, loads: tuple[float, ...], project: Project, start: Sheet, skin_onset: Check, column_check: Check,
              pressed: list[Check]) -> list[Check]:
    """Panel po vyboulení potahu smykem: výztuha, potah a nýty. NACA TN 2661, kap. 9 až 11, a Niu, kap. 12.5."""
    flow, shear, air = loads
    if trouble := _outside(part) or (column_check.reason if "F" not in column_check.sheet.values else None):
        return [unjudged("shear", SHEARED, ULTIMATE, trouble, BEYOND, start)]
    if not part.rib:
        reason = (N_("Potah se vyboulí smykem dřív než při početním zatížení s požadovanou rezervou. "
                     "Pro diagonální tah zadejte plochu průřezu přepážky.")
                  if part.radius else
                  N_("Potah se vyboulí smykem dřív než při početním zatížení s požadovanou rezervou. "
                     "Pro diagonální tah zadejte plochu průřezu pásnice žebra."))
        return [unjudged("shear", SHEARED, ULTIMATE, reason, OPEN, start)]
    m, j, v = part.material, project.to_ultimate, start.values
    tau, bt, lt = j * abs(shear) / part.t, part.b * part.t, part.length * part.t
    area = part.section.area
    share = min(v["x_cr"] * abs(shear) / (v["F_s"] * v["t_e"]), 1.0)
    size, bow = part.radius, (part.b / part.radius) ** 2 / 24 if part.radius else 0.0
    loose = bool(size and part.floating)
    field = dt.Field(part.skin.e, part.skin.nu, part.skin.e, m.e, part.rib / lt, area / bt, bow)
    rise = 300 * part.t / size * (2.0 if loose else min(part.length / part.b, 2.0)) if size else 0.0
    held = _share(loads, skin_onset)
    axial = _axial(part, flow * j, *held)

    def k(x: float) -> float:
        return dt.factor(x * j / v["x_cr"], rise)

    def tan(x: float) -> float:
        return field.tangent(k(x), 0.0 if loose else 1.0, share, x * tau, axial(x))

    def stress(x: float) -> float:
        return k(x) * x * tau / tan(x) / (field.along + 0.5 * (1 - k(x)) * share)

    sheet = start
    sheet.head(N_("Diagonální tah při početním zatížení"))
    if size:
        sheet.given("R", size, "mm", N_("poloměr zakřivení"))
        sheet.calc("c_k", "300*t/R*2" if loose else "300*t/R*min(L/b, 2)", "", N_("vliv zakřivení na vývoj diagonálního tahu"),
                   N_("NACA TN 2661, rov. 50"))
        dt.factor_steps(sheet, "j_u/x_cr", N_("NACA TN 2661, rov. 50"), "c_k")
    else:
        dt.factor_steps(sheet, "j_u/x_cr")
    sheet.calc("tau", "j_u*N_xy/t", "MPa", N_("smykové napětí"))
    sheet.calc("R_T", "min(x_cr*N_xy/(F_s*t_e), 1)", "", N_("podíl smyku na vyboulení, zmenšuje spolupůsobící potah"),
               N_("NACA TN 2661, rov. 57"))
    sheet.given("A_z", part.rib, "mm²", N_("plocha přepážky, modul jako u potahu") if size else
                N_("plocha pásnice žebra, modul jako u potahu"))
    if flow < 0:
        sheet.note(N_("Tah podél výztuh tlaku od diagonálního tahu ulevuje, program to nezapočítává."))
    if flow > 0:
        sheet.given("R_C", held[0], "", N_("podíl tlaku na vyboulení, zmenšuje spolupůsobící šířku"), N_("NACA TN 2661, rov. 57 a 60"))
        sheet.numeric("f_N", axial(1.0), "MPa", N_("tlak ve výztuze od Nx, její zkrácení mění úhel"),
                      N_("NACA TN 2661, rov. 59 a 60"))
    sheet.numeric("T", tan(1.0), "", N_("tangens úhlu diagonálního tahu, z rovnosti přetvoření"),
                  N_("NACA TN 2661, rov. 30 a 44") if size else N_("NACA TN 2661, rov. 30"))
    sheet.calc("s_t", "k*tau/T/(A_s/(b*t) + 0.5*(1 - k)*R_T)", "MPa", N_("tlak ve výztuze od diagonálního tahu"),
                       N_("NACA TN 2661, rov. 63; Niu, rov. 12.5.9"))
    sheet.calc("s_z", "k*tau*T*L*t/A_z" if loose else "k*tau*T/(A_z/(L*t) + 0.5*(1 - k))", "MPa",
               N_("tlak v přepážce od diagonálního tahu") if size else N_("tlak v pásnici žebra od diagonálního tahu"),
               N_("NACA TN 2661, rov. 52"))
    if loose:
        sheet.calc("M_z", "k*tau*t*b**2*L*T/(12*R)/1000", "N·m", N_("ohybový moment v přepážce u výztuhy, mezi výztuhami poloviční"),
                   N_("NACA TN 2661, rov. 47; Niu, rov. 12.5.24"))
    sheet.note(N_("Průřez přepážky program neposuzuje, tyto hodnoty přidejte do jejího výpočtu. Pozor na výřezy pro výztuhy.") if size else
               N_("Žebro program neposuzuje, tlak v jeho pásnici přidejte do jeho výpočtu."))
    skin = Sheet(list(sheet.steps), dict(sheet.values))

    sheet.head(N_("Výztuha"))
    worst = min((c for c in pressed if c.rf is not None), key=lambda c: c.rf, default=None)  # type: ignore[arg-type, return-value]
    rf_c = worst.rf if worst else math.inf
    limit = sheet.given("F", column_check.sheet.values["F"], "MPa", N_("dovolené napětí výztuhy při vzpěru"), N_("list Vzpěr panelu"))
    sheet.given("t_a", part.foot, "mm", N_("tloušťka paty"))
    ratio = part.b / part.length

    def uneven(level: float) -> float:
        return 1.0 if loose else dt.peak(ratio, level)
    sheet.numeric("m", uneven(k(1.0)), "", N_("největší k průměrnému napětí po délce výztuhy"),
                  N_("NACA TN 2661, kap. 10.8, plovoucí přepážky") if loose else N_("NACA TN 2661, obr. 15"))
    dt.constant_steps(sheet, m, part.skin, False)
    sheet.calc("F_0_el", "C*k**(2/3)*(t_a/t)**(1/3)", "MPa", N_("dovolené napětí před opravou na plasticitu"),
               N_("NACA TN 2661, rov. 36 a 37"))
    forced = sheet.numeric("F_0", dt.forced(m, k(1.0), part.foot / part.t, False, part.skin), "MPa",
                           N_("dovolené napětí proti zborcení paty vlnami potahu, řešení rovnice F = Es/E · F_el"),
                           N_("NACA TN 2661, kap. 4.10"))
    inward = _pressed_in(sheet, part, column_check, axial(1.0)) if size else None
    niu = N_("Niu, rov. 12.5.19 a 12.5.20")
    more, load = _shrunk(part, *held, limit) if flow > 0 else 1.0, "R_c"
    if more > 1 and forced > 0:
        sheet.numeric("c_N", more, "", N_("o kolik smyk zmenší osovou únosnost, protože potah nese na menší šířce"),
                      N_("NACA TN 2661, rov. 60"))
        sheet.calc("U_N", "max(R_c, min(c_N*R_c, f_N/F))", "", N_("využití osovým tlakem, nižší z obou odhadů vlivu smyku"))
        if sheet.values["f_N"] > sheet.values["F"] and sheet.values["U_N"] < 1:
            sheet.note(N_("Napětí f_N počítá s užší nosnou šířkou potahu podle NACA, než má list Vzpěr panelu podle Niua, proto může "
                          "být vyšší než F. Využití se řídí listem Vzpěr panelu."))
        load = "U_N"
    if inward:
        sheet.calc("U_1", "m*s_t/F_0 + max(s_1, s_2)/F_cc" if forced > 0 else "max(s_1, s_2)/F_cc", "",
                   N_("využití diagonálním tahem: zborcení paty s ohybem"), N_("Niu, rov. 12.5.19"))
        sheet.calc("U_2", "(s_t + s_1)/F", "", N_("využití diagonálním tahem: vzpěr mezi přepážkami s ohybem"), N_("Niu, rov. 12.5.20"))
        sheet.calc("U_3", "(s_t + s_2)/F_4", "", N_("využití diagonálním tahem: volný konec výztuhy u přepážky"), N_("Niu, rov. 12.5.20"))
        sheet.calc("U", f"{load} + max(U_1, U_2, U_3)", "", N_("využití při početním zatížení, součet tlaku a diagonálního tahu"), niu)
    else:
        sheet.calc("U", f"{load} + max(s_t/F, m*s_t/F_0)" if forced > 0 else "R_c", "",
                   N_("využití při početním zatížení, součet tlaku a diagonálního tahu"), niu)

    def used(x: float) -> float:
        if k(x) < 1e-9:
            return x / rf_c
        alone = max(x / rf_c, min(x * more / rf_c, axial(x) / limit))
        s, foot = stress(x), uneven(k(x)) / dt.forced(m, k(x), part.foot / part.t, False, part.skin)
        if not inward:
            return alone + s * max(1 / limit, foot)
        near, far = inward.at(k(x) * x * tau * tan(x), axial(x) + s)
        known = sheet.values
        return alone + max(s * foot + max(near, far) / known["F_cc"], (s + near) / limit, (s + far) / known["F_4"])
    x = dt.reach(used)
    dt.at_limit(sheet, x, k(x), [("s_x", stress(x), "MPa", N_("tlak ve výztuze od diagonálního tahu v tu chvíli"))])
    rf = sheet.numeric("RF", x, "", N_("rezerva výztuhy při tlaku se smykem, využití se rovná jedné"))
    out = [judged("shear", SHEARED, ULTIMATE, rf, project.required, sheet)]

    delta = 0.3 * math.tanh(part.rib / lt) + 0.1 * math.tanh(area / bt)
    skin.head(N_("Potah"))
    skin.calc("C_1", "(1 + T**2)/(2*T) - 1", "", N_("oprava na úhel, 1/sin 2α − 1"), N_("NACA TN 2661, rov. 33a"))
    skin.calc("tau_m", "tau*(1 + k**2*C_1)", "MPa", N_("největší smykové napětí"), N_("NACA TN 2661, rov. 33a"))
    skin.given("F_tu", part.skin.ftu, "MPa", N_("pevnost potahu v tahu"), part.skin.source)
    skin.numeric("F_b", dt.allowed(part.skin, k(1.0)), "MPa", N_("dovolené napětí v řadě nýtů pro toto k, přepočtené na Ftu"),
                 N_("NACA TN 2661, obr. 19"))
    skin.calc("D", "0.3*tanh(A_z/(L*t)) + 0.1*tanh(A_s/(b*t))", "", N_("tuhost mříže výztuh a žeber"), N_("NACA TN 2661, rov. 54"))
    skin.calc("F_all", "F_b*(0.65 + D)", "MPa", N_("dovolené napětí potahu"), N_("NACA TN 2661, rov. 53; Niu, rov. 12.5.7"))
    bends = _skin_bend(part, loads, project, column_check)
    bend = min(bends(1.0)) if bends else 0.0
    axial_pull = -flow * j * part.b * part.skin.e / (area * m.e + bt * part.skin.e)

    def pulled(x: float) -> float:
        """Využití potahu v tahu; ohyb s osovou silou neroste úměrně zatížení."""
        return max(x * axial_pull - (min(bends(x)) if bends else 0.0), 0.0) / part.skin.ftu
    pull = pulled(1.0)
    if pull:
        skin.given("N_x", flow, "N/mm", N_("zadané zatížení na jednotku šířky, tlak kladně"))
        if bend:
            skin.numeric("f_o", bend, "MPa", N_("ohyb od tlaku na potah, největší tah v potahu"), N_("list Ohyb tlakem na potah"))
        e = "E_0" if m.clad else "E"
        skin.calc("R_t", f"(-j_u*N_x*b*E_p/(A_s*{e} + b*t*E_p){' - f_o' if bend else ''})/F_tu", "",
                  N_("využití potahu v tahu podél výztuh"))
        skin.note(N_("Využití smykem a tahem se sčítají, to je na bezpečné straně."))
    skin.calc("U", "tau_m/F_all + R_t" if pull else "tau_m/F_all", "", N_("využití při početním zatížení"))

    def torn(x: float) -> float:
        t = tan(x)
        return x * tau * (1 + k(x) ** 2 * ((1 + t * t) / (2 * t) - 1)) / dt.allowed(part.skin, k(x)) / (0.65 + delta) + pulled(x)
    x = dt.reach(torn)
    dt.at_limit(skin, x, k(x), [("tau_x", x * tau, "MPa", N_("smykové napětí v tu chvíli"))])
    rf = skin.numeric("RF", x, "", N_("rezerva potahu, využití se rovná jedné"))
    out.append(judged("skin", TORN, ULTIMATE, rf, project.required, skin))

    ties = Sheet()
    ties.given("t", part.t, "mm", N_("tloušťka potahu"))
    ties.given("F_tu", part.skin.ftu, "MPa", N_("pevnost potahu v tahu"), part.skin.source)
    ties.given("s", part.pitch, "mm", N_("rozteč nýtů"))
    need = ties.calc("P_n", "0.22*t*F_tu*s", "N", N_("potřebná únosnost jednoho nýtu, nezávisí na zatížení"), N_("NACA TN 2661, rov. 42"))
    ties.note(N_("Vlny potahu odtahují potah od výztuhy. Kde je potah přerušený, musí nýty přenést i smyk, ten zde není."))
    if not part.pull:
        out.append(unjudged("ties", TIES, ULTIMATE, N_("Zadejte únosnost nýtu v tahu. Při diagonálním tahu musí jeden nýt unést {p:.0f} N.",
                                                       p=need), OPEN, ties))
        return out
    ties.given("P_t", part.pull, "N", N_("únosnost nýtu v tahu"), N_("zadal uživatel"))
    ties.calc("R", "P_t/P_n", "", N_("poměr únosnosti a požadavku"))
    ties.note(dt.NEED)
    ties.given("x_cr", v["x_cr"], "", N_("násobek zadaného zatížení při vyboulení potahu"), N_("list Boulení potahu"))
    ties.given("j_u", j, "", N_("početní zatížení jako násobek zadaného"))
    if air < 0:
        _sucked(ties, part, air)
        rf = ties.calc("RF", "max((P_t - P_n)/(j_u*Q), min(x_cr, P_t/Q)/j_u)", "",
                       N_("rezerva nýtů, sání se k požadavku přičítá; do vyboulení potahu táhne nýty jen sání"))
    elif part.pull >= need:
        rf = math.inf
    else:
        rf = ties.calc("RF", "x_cr/j_u", "", N_("rezerva do vyboulení potahu"))
    out.append(judged("ties", TIES, ULTIMATE, rf, project.required, ties))
    return out


def _share(loads: tuple[float, ...], skin_onset: Check) -> tuple[float, float]:
    """R^C z rov. 57, tedy tlak při společném vyboulení k tlaku, který by potah vyboulil sám, a tento tlak [MPa]."""
    v = skin_onset.sheet.values
    if loads[0] <= 0 or "f" not in v:
        return 1.0, math.inf
    return float(np.clip(v["f"] / v["F_c"] * (1.0 if loads[2] else v["x_cr"]), 0.0, 1.0)), v["F_c"]


def _axial(part: Panel, flow: float, share: float, critical: float) -> Callable[[float], float]:
    """Tlak ve výztuze od osového toku podle jeho násobku, TN 2661, rov. 59 a 60. Tah se nezapočítává.

    Spolupůsobící šířku potahu zmenšuje smyk: 0,89·R^C·√(σ_cr/σ), kde σ_cr = R^C·``critical``.
    """
    if flow <= 0:
        return lambda _x: 0.0
    skin, m = part.skin, part.material
    grid = np.geomspace(1e-4, 1, 200) * m.fcy
    top = np.minimum(grid * skin.e / m.e, skin.fcy)
    width = np.minimum(0.89 * share * np.sqrt(share * critical / top), 1.0) * part.b
    loads = part.section.area * grid + top * width * part.t

    def stress(x: float) -> float:
        load = x * flow * part.b
        if load > loads[-1]:                                  # nad mezí kluzu napětí jen ukazuje, o kolik je síla větší
            return load / float(loads[-1]) * float(grid[-1])
        return float(np.interp(load, loads, grid)) if load > loads[0] else load / loads[0] * float(grid[0])
    return stress


def _shrunk(part: Panel, share: float, critical: float, limit: float) -> float:
    """Osová síla při napětí ``limit`` ve výztuze bez smyku ku síle se smykem, který zmenší spolupůsobící šířku potahu."""
    skin = part.skin
    top = min(limit * skin.e / part.material.e, skin.fcy)

    def load(r: float) -> float:
        return part.section.area * limit + top * part.t * part.b * min(0.89 * r * math.sqrt(r * critical / top), 1.0)
    return load(1.0) / load(share)


@dataclass(frozen=True)
class Inward:
    """Ohyb výztuhy tahem zakřiveného potahu dovnitř: u přepážky tlačí volný konec výztuhy, mezi přepážkami potah."""
    skin: float                                # napětí v potahu a na volném konci pro k·τ·tg α = 1, bez vlivu osové síly
    free: float
    euler: float

    def at(self, pull: float, stress: float) -> tuple[float, float]:
        """Napětí od ohybu v potahu a na volném konci při celkovém tlaku ``stress`` ve výztuze."""
        if stress >= self.euler:
            return 1e30, 1e30
        more = pull / (1 - stress / self.euler)
        return more * self.skin, more * self.free


def _pressed_in(sheet: Sheet, part: Panel, column_check: Check, push: float) -> Inward:
    """Zapíše ohyb výztuhy při početním zatížení."""
    values = column_check.sheet.values
    b = beam(part, 0.0, 0.0, values["F"])
    sheet.calc("M_t", "k*tau*t*b*L**2*T/(24*R)/1000", "N·m", N_("moment ve výztuze u přepážky i mezi přepážkami, potah ji táhne dovnitř"),
               N_("NACA TN 2661, kap. 10.5; Niu, rov. 12.5.18"))
    sheet.numeric("I_n", b.now.inertia, "mm⁴", N_("moment setrvačnosti výztuhy s nosným potahem z listu Vzpěr panelu"))
    for name, arm, text in zip(("z_p", "z_v"), b.arms, (N_("těžiště od vnějšího líce potahu"), N_("těžiště od volného konce výztuhy")),
                               strict=True):
        sheet.numeric(name, arm, "mm", text)
    euler = sheet.numeric("F_E", math.pi ** 2 * stiff(part) * part.c * (b.now.radius / part.length) ** 2, "MPa",
                          N_("Eulerovo napětí při vybočení kolmo k potahu, uložení c = {c:g}", c=part.c), N_("Euler"))
    size = part.t * part.b * part.length ** 2 / (24 * part.radius) / b.now.inertia
    inward = Inward(size * b.arms[0], size * b.arms[1], euler)
    total = sheet.numeric("f_m", push + sheet.values["s_t"], "MPa", N_("celkový tlak ve výztuze, od Nx a od diagonálního tahu"))
    for name, arm, text in (("s_1", "z_p", N_("ohyb: tlak v potahu mezi přepážkami, zvětšený osovou silou")),
                            ("s_2", "z_v", N_("ohyb: tlak na volném konci výztuhy u přepážky, zvětšený osovou silou"))):
        if total < euler:
            sheet.calc(name, f"1000*M_t*{arm}/I_n/(1 - f_m/F_E)", "MPa", text)
        else:
            sheet.numeric(name, 1e30, "MPa", N_("osová síla je nad Eulerovou, ohyb roste bez omezení"))
    sheet.given("F_cc", values["F_cc"], "MPa", N_("napětí při cripplingu výztuhy"), N_("list Vzpěr panelu"))
    sheet.given("F_4", _free_wall(part, values), "MPa", N_("crippling stěny na volném konci výztuhy"), N_("list Vzpěr panelu"))
    return inward


def overall(part: Panel, loads: tuple[float, ...], project: Project) -> Check:
    """Ztráta stability celého vyztuženého válce ve smyku podle zkoušek, NACA TN 2661, obr. 34."""
    sheet, whole = Sheet(), working(part, 1e-6)
    sheet.given("N_xy", abs(loads[1]), "N/mm", N_("zadaný smykový tok"))
    sheet.given("t", part.t, "mm", N_("tloušťka potahu"))
    sheet.given("R", part.radius, "mm", N_("poloměr zakřivení"))
    sheet.given("b", part.b, "mm", N_("rozteč výztuh"))
    sheet.given("L", part.length, "mm", N_("délka mezi přepážkami"))
    sheet.numeric("rho_v", whole.radius, "mm", N_("poloměr setrvačnosti výztuhy s celým potahem"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    tau = sheet.calc("tau", "j_u*N_xy/t", "MPa", N_("smykové napětí"))
    sheet.note(N_("Mez je ze zkoušek válců z 2024-T3 v krutu. Ztrátu stability celého trupu při ohybu a tlaku program neposuzuje."))

    def size(hoop: float) -> float:
        return (whole.radius * hoop) ** 0.875 / (math.sqrt(part.length * part.b) * part.radius ** 0.75)
    if not part.hoop:
        need = tau * project.required
        if need > dt.general(1.0):
            reason = N_("Smykové napětí {f:.0f} MPa je nad rozsahem zkoušek stability vyztužených válců.", f=need)
            return unjudged("overall", OVERALL, ULTIMATE, reason, BEYOND, sheet)
        high = 1.0
        while dt.general(size(high)) < need:
            high *= 2
        low = 0.0
        for _ in range(40):
            mid = (low + high) / 2
            low, high = (low, mid) if dt.general(size(mid)) >= need else (mid, high)
        reason = N_("Zadejte poloměr setrvačnosti přepážky s potahem. Aby válec jako celek neztratil stabilitu, musí být aspoň {r:.1f} mm.",
                    r=high)
        return unjudged("overall", OVERALL, ULTIMATE, reason, OPEN, sheet)
    sheet.given("rho_z", part.hoop, "mm", N_("poloměr setrvačnosti přepážky s potahem šířky L"), N_("zadal uživatel"))
    sheet.calc("q", "(rho_v*rho_z)**(7/8)/(sqrt(L*b)*R**(3/4))", "", N_("parametr zkoušek, bezrozměrný"), N_("NACA TN 2661, obr. 34"))
    sheet.numeric("F_i", dt.general(sheet.values["q"]), "MPa", N_("smykové napětí při ztrátě stability, nižší z obou přímek v grafu"),
                  N_("NACA TN 2661, obr. 34"))
    rf = sheet.calc("RF", "F_i/tau", "", N_("rezerva do ztráty stability celého válce"))
    return judged("overall", OVERALL, ULTIMATE, rf, project.required, sheet)


def _shell(part: Panel) -> general.Shell | None:
    """Zakřivený panel s výztuhami rozprostřenými po šířce."""
    skin = part.skin
    if not part.radius or part.radius > curved.ROUND * pl.cladding(skin.clad, part.t) * part.t:
        return None
    wall = skin.e * pl.cladding(skin.clad, part.t) * part.t
    along = wall + stiff(part) * part.section.area / part.b
    return general.Shell(1 / part.radius, 1 / along, 1 / wall, 2 * (1 + skin.nu) / wall - 2 * skin.nu / along)


def sheared(part: Panel, loads: tuple[float, ...], project: Project, skin_onset: Check, column_check: Check,
            pressed: list[Check]) -> list[Check]:
    """Smyk s tlakem. Do vyboulení potahu interakční rovnicí, potom s diagonálním tahem."""
    _flow, shear, _air = loads
    sheet = Sheet()
    _given(sheet, part)
    _skin(sheet, part)
    sheet.given("N_xy", abs(shear), "N/mm", N_("zadaný smykový tok"))
    sheet.given("L", part.length, "mm", N_("délka mezi žebry"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    sheet.head(N_("Boulení potahu"))
    x = sheet.given("x_cr", skin_onset.sheet.values["x_cr"], "", N_("násobek zadaného zatížení při vyboulení potahu"),
                    N_("list Boulení potahu"))
    sheet.given("F_s", skin_onset.sheet.values["F_s"], "MPa", N_("kritické smykové napětí potahu"), N_("list Boulení potahu"))
    whole = working(part, 1e-6)
    sheet.head(N_("Vyboulení celého panelu mezi žebry"))
    sheet.numeric("I", whole.inertia, "mm⁴", N_("moment setrvačnosti výztuhy s celým potahem"))
    d1 = sheet.calc("D_1", "E*I/b/1000", "N·m", N_("ohybová tuhost podél výztuh na jednotku šířky"))
    d2 = sheet.calc("D_2", "E_p*t_e**3/(12*(1 - nu**2))/1000", "N·m", N_("ohybová tuhost napříč, jen potah"))
    flat = general.buckling(d1, d2, d2, 1.0, 0.0, 1.0) / (d1 ** 3 * d2) ** 0.25
    if shell := _shell(part):
        bend = (1000 * d1) ** 0.75 * (1000 * d2) ** 0.25 / part.length ** 2
        gain = general.buckling(1000 * d1, 1000 * d2, 1000 * d2, part.length, 0.0, 1.0, shell) / bend - flat
        sheet.numeric("k_g0", flat, "", N_("součinitel široké ortotropní desky kloubově podepřené na žebrech"),
                      N_("vlastní číslo, shoda s Timošenkem a Gerem"))
        sheet.numeric("k_g1", gain, "", N_("přínos zakřivení, výztuhy rozprostřené po šířce"), N_("vlastní číslo Donnellovy rovnice"))
        sheet.calc("k_g", "k_g0 + k_g1/1.16", "", N_("součinitel zakřiveného panelu, přínos snížený jako u samotného potahu"),
                   "NACA TN 3783")
    else:
        sheet.numeric("k_g", flat, "", N_("součinitel široké ortotropní desky kloubově podepřené na žebrech"),
                      N_("vlastní číslo, shoda s Timošenkem a Gerem"))
        if part.radius:
            sheet.note(N_("R/t je větší než {n}, přínos zakřivení program nezapočítává.", n=curved.ROUND))
    sheet.calc("N_g", "1000*k_g*(D_1**3*D_2)**(1/4)/L**2", "N/mm", N_("smykový tok při vyboulení celého panelu"))
    worst = min((c for c in pressed if c.rf is not None), key=lambda c: c.rf, default=None)  # type: ignore[arg-type, return-value]
    _pressed(sheet, worst)
    whole_rf = sheet.calc("x_g", "2/(R_c + sqrt(R_c**2 + 4*(j_u*N_xy/N_g)**2))", "",
                          N_("rezerva do vyboulení celého panelu tlakem a smykem"), PARABOLA)
    stiff, buckled = whole_rf * project.to_ultimate >= x, x < project.stays_flat
    if stiff and buckled:
        sheet.note(N_("Potah se vyboulí dřív než při početním zatížení s požadovanou rezervou, výztuhy "
                      "zůstanou rovné a vznikne diagonální tah."))
        return tensioned(part, loads, project, sheet, skin_onset, column_check, pressed)
    failed: dict[str, Check] = {}
    if stiff:                                            # s úplným zadáním jde rezerva spočítat i za vyboulení potahu
        further = copy.deepcopy(sheet)
        further.note(N_("Při početním zatížení se potah nevyboulí. Rezerva počítá s diagonálním tahem, který vznikne při vyšším."))
        found = tensioned(part, loads, project, further, skin_onset, column_check, pressed)
        if all(c.state in (OK, BAD) for c in found):
            return found
        failed = {c.key: c for c in found if c.state == BAD}       # co nevyhoví ještě před vyboulením, platí i bez zbytku zadání
        if not part.rib and not _outside(part) and "F" in column_check.sheet.values:
            bare = tensioned(replace(part, rib=1e-3), loads, project, copy.deepcopy(sheet), skin_onset, column_check, pressed)
            if any(c.key == "skin" and c.state == BAD for c in bare):     # potah bez podpory žebra nevyhoví, rozhodne jeho plocha
                failed["skin"] = unjudged("skin", TORN, ULTIMATE,
                                          N_("Zadejte plochu průřezu přepážky. Bez ní nejde ověřit pevnost potahu v řadě nýtů.")
                                          if part.radius else
                                          N_("Zadejte plochu průřezu pásnice žebra. Bez ní nejde ověřit pevnost potahu v řadě nýtů."), OPEN)
    sheet.head(N_("Posouzení"))
    if not stiff:
        sheet.note(N_("Celý panel se vyboulí dřív než potah mezi výztuhami, diagonální tah nevznikne."))
        return [judged("shear", SHEARED, ULTIMATE, sheet.calc("RF", "x_g", "", N_("rezerva panelu se smykem")), project.required, sheet)]
    sheet.calc("R_s", "j_u*N_xy/min(F_s*t_e, N_g)", "", N_("využití ve smyku"))
    sheet.calc("x_i", "2/(R_c + sqrt(R_c**2 + 4*R_s**2))", "", N_("rezerva při společném tlaku a smyku"), PARABOLA)
    sheet.note(N_("Výpočet platí jen do vyboulení potahu, proto rezervu omezuje i to."))
    rf = sheet.calc("RF", "min(x_i, x_cr/j_u)", "", N_("rezerva panelu se smykem"))
    plain = judged("shear", SHEARED, ULTIMATE, rf, project.required, sheet)
    return [failed.pop("shear", plain), *failed.values()]


def _skin_bend(part: Panel, loads: tuple[float, ...], project: Project,
               column_check: Check | None) -> Callable[[float], list[float]] | None:
    """Ohybové napětí v líci potahu od tlaku na potah mezi žebry a nad žebrem podle násobku početního zatížení; tlak kladně."""
    allowed = column_check.sheet.values.get("F") if column_check else None
    if not loads[2] or allowed is None:
        return None
    b = beam(part, project.to_ultimate * loads[0], project.to_ultimate * loads[2], allowed)
    scale = part.skin.e / stiff(part)
    return lambda x: [b.at(x, c, middle)[1] * scale if middle or c > 1 else 0.0 for c, middle in b.places()]      # kloub moment nemá


def _pressed(sheet: Sheet, worst: Check | None) -> None:
    """Využití v tlaku a ohybu bez smyku."""
    if worst is None or worst.rf is None or math.isinf(worst.rf):
        sheet.given("R_c", 0.0, "", N_("využití v tlaku, zatížení panel netlačí"))
        return
    sheet.given("RF_c", worst.rf, "", N_("nejmenší rezerva z kontrol tlaku a ohybu bez smyku"), worst.title)
    sheet.calc("R_c", "1/RF_c", "", N_("využití v tlaku"))


def strength(part: Panel, loads: tuple[float, ...], project: Project, column_check: Check | None = None) -> Check:
    """Plný průřez v tahu nebo v tlaku se smykem v potahu, s ohybem od tlaku na potah."""
    flow, shear, _air = loads
    sheet, m = Sheet(), part.material
    sheet.given("A_s", part.section.area, "mm²", N_("plocha výztuhy ze střednic stěn"))
    sheet.given("b", part.b, "mm", N_("rozteč výztuh"))
    skin = part.skin
    sheet.given("t", part.t, "mm", N_("tloušťka potahu"))
    sheet.given("E", m.e, "MPa", N_("modul pružnosti výztuhy"), m.source)
    sheet.given("E_p", skin.e, "MPa", N_("modul pružnosti potahu"), skin.source)
    sheet.given("N_x", flow, "N/mm", N_("zadané zatížení na jednotku šířky, tlak kladně"))
    sheet.calc("f_p", "abs(N_x)*b*E_p/(A_s*E + b*t*E_p)", "MPa", N_("napětí v potahu, průřez je plný a protahuje se stejně"))
    sheet.calc("f_v", "f_p*E/E_p", "MPa", N_("napětí ve výztuze"))
    sheet.given("j_l", project.to_ultimate / project.safety, "", N_("provozní zatížení jako násobek zadaného"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    rf, used = [], "f_p"
    if bends := _skin_bend(part, loads, project, column_check):
        axial, level = math.copysign(sheet.values["f_p"], flow), sheet.values["j_l"]
        bound, around = min(skin.fty, skin.fcy), math.sqrt(3) * shear / part.t

        def worst(x: float) -> float:
            return max(bends(x / project.safety), key=lambda v: abs(axial * level * x + v))

        def used_by(x: float) -> float:
            return min(math.hypot(axial * level * x + worst(x), around * level * x) / bound, 2.0)
        x = dt.reach(used_by)                                # ohyb neroste úměrně, bere se při zatížení na mezi kluzu
        sheet.numeric("f_o", worst(x) / (level * x), "MPa",
                      N_("ohyb od tlaku na potah v nejvíc namáhaném místě potahu, tlak kladně, "
                         "přepočtený z {x:.2f}násobku provozního zatížení", x=x), N_("list Ohyb tlakem na potah"))
        used = "f_c"
        sheet.calc("f_c", f"abs({'-' if flow < 0 else ''}f_p + f_o)", "MPa", N_("napětí v potahu i s ohybem"))
    if shear:
        sheet.given("N_xy", abs(shear), "N/mm", N_("zadaný smykový tok"))
        sheet.given("F_su", skin.fsu, "MPa", N_("pevnost potahu ve smyku"), skin.source)
        sheet.calc("tau", "N_xy/t", "MPa", N_("smykové napětí"))
        sheet.calc("s_v", f"sqrt({used}**2 + 3*tau**2)", "MPa", N_("srovnávací napětí v potahu"), N_("von Mises"))
        sheet.given("F_up", skin.ftu, "MPa", N_("pevnost potahu v tahu"), skin.source)
        rf.append(sheet.calc("RF_s", f"1/(j_u*sqrt(({used}/F_up)**2 + (tau/F_su)**2))", "",
                             N_("smyk spolu s normálovými napětími při početním zatížení")))
        used = "s_v"
    for tag, metal, name, text in (("p", skin, used, N_("mez kluzu potahu")), ("v", m, "f_v", N_("mez kluzu výztuhy"))):
        if name == "f_v" and not flow:
            continue
        sheet.given(f"F_y{tag}", min(metal.fty, metal.fcy) if flow > 0 or bends else metal.fty, "MPa", text, metal.source)
        rf.append(sheet.calc(f"RF_y{tag}", f"F_y{tag}/(j_l*{name})", "", N_("kluz při provozním zatížení")))
        if flow <= 0:
            if f"F_u{tag}" not in sheet.values:
                sheet.given(f"F_u{tag}", metal.ftu, "MPa", N_("pevnost potahu v tahu") if tag == "p" else N_("pevnost výztuhy v tahu"),
                            metal.source)
            rf.append(sheet.calc(f"RF_u{tag}", f"F_u{tag}/(j_u*{name})", "", N_("tah při početním zatížení")))
    sheet.note(N_("Oslabení dírami pro nýty výpočet nezahrnuje."))
    title = N_("Pevnost se smykem") if shear else N_("Pevnost v tahu")
    return judged("strength", title, ULTIMATE, min(rf), project.required, sheet)


def check(part: Panel, loads: tuple[float, ...], project: Project) -> list[Check]:
    flow, shear, air = loads
    if part.radius and air:
        return [unjudged("onset", ONSET_SKIN, ONSET, AIR, BEYOND, Sheet()), unjudged("bending", BENDING, ULTIMATE, AIR, BEYOND, Sheet())]
    out = [onset_skin(part, loads, project)]
    if flow > 0 or air:
        out.append(onset_stringer(part, loads, project))
    pressed, basis, bent = [], (), []
    if flow > 0 or air:
        push = flow if flow > 0 else 1.0                 # bez tlaku jen kvůli dovoleným napětím pro ohyb
        basis = (column(part, push, project), riveted(part, push, project), wrinkling(part, push, project, air))
        if flow > 0:
            pressed += basis
        if air:                                          # v ohybu může rozhodnout jiná řada nýtů než v tlaku
            bent = [bending(part, loads, project, (*basis[:2], w)) for w in _wrinkles(part, push, project, air)]
            pressed.append(min(bent, key=_worse))
            if pressed[-1].sheet.values.get("F_3") != basis[2].sheet.values.get("F_w"):
                pressed[-1].sheet.note(N_("V ohybu rozhodují nýty v jiném místě paty, než které ukazuje list Zvlnění potahu."))
    if shear:
        pressed = [replace(c, reason=_weak(c.sheet, True)) if c.state == OPEN and "P_m" in c.sheet.values else c for c in pressed]
    out += pressed
    if air < 0:
        out.append(suction(part, air, project))
    if shear:
        first = basis[0] if basis else column(part, 1.0, project)       # bez tlaku jen kvůli dovolenému napětí
        # ohyb bez meze při zvlnění zná aspoň horní odhad rezervy; co s ním ve smyku nevyhoví, nevyhoví určitě
        known = [c for c in pressed if c.key != "bending"]
        known += [replace(c, rf=c.sheet.values.get("RF")) if c.rf is None else c for c in bent]
        sure = min((c for c in pressed if c.key in ("bending", "wrinkling") and c.rf is None), key=_worse, default=None)
        for c in sheared(part, loads, project, out[0], first, known):
            if c.key == "shear" and c.state == OK and sure and sure.reason:
                c = unjudged("shear", SHEARED, ULTIMATE, sure.reason, sure.state, c.sheet)
            out.append(c)
        if part.radius:
            out.append(overall(part, loads, project))
    if flow < 0 or shear:
        out.append(strength(part, loads, project, basis[0] if basis else None))
    return out
