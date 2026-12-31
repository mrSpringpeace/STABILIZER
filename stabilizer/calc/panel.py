"""Vyztužený panel v tlaku: boulení potahu a výztuhy, vzpěr se spolupůsobící šířkou, boulení mezi nýty a zvlnění potahu.

Potah po vyboulení nese jen u řad nýtů. Všechny únosnosti se počítají na jednu výztuhu s potahem šířky b.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
from scipy.interpolate import RegularGridInterpolator
from scipy.optimize import brentq

from ..i18n import N_, Note
from ..model.project import RIVETS, Panel, Project
from ..model.section import Section
from . import plasticity as pl
from .plate import onset_check
from .profile import segments
from .result import BEYOND, OPEN, ULTIMATE, Check, judged, unjudged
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
STRIPS = N_("metoda konečných pásů")
ONSET_SKIN, ONSET_STRINGER = N_("Boulení potahu"), N_("Boulení výztuhy")
COLUMN, RIVETED, WRINKLING = N_("Vzpěr panelu"), N_("Boulení mezi nýty"), N_("Zvlnění potahu")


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


def effective(skin: Skin, width: float, f: float) -> float:
    """Kolik ze šířky pole nese napětí ``f``; polovina je u každé řady nýtů."""
    if width <= 0 or f <= 0:
        return max(width, 0.0)
    return min(width, math.sqrt(fixity(width / skin.t) * pl.eta(f, skin.e, skin.fcy, skin.n) * skin.e / f) * skin.t)


def working(part: Panel, f: float) -> Working:
    s, skin, m = part.section, skin_of(part), part.material
    top = min(f * skin.e / m.e, skin.fcy)
    outer, inner = (effective(skin, w, top) for w in bays(part))
    area = (outer + inner) * skin.t * skin.e / m.e
    foot = part.rows[0].wall
    arm = float(-s.points[:, 1].min()) + (s.walls[foot][2] + part.t) / 2      # od těžiště výztuhy ke střednici potahu
    total = s.area + area
    down = area * arm / total
    inertia = s.iy + s.area * down ** 2 + area * (arm - down) ** 2 + area * skin.t ** 2 / 12
    return Working(f, top, outer, inner, total, inertia, f * s.area + top * (outer + inner) * skin.t)


@lru_cache(maxsize=256)
def _waves(part: Panel) -> tuple[Strips, Wave | None, Wave | None]:
    """Boulení výztuhy při jednotkovém napětí; řady nýtů drží posun, natočení volné."""
    s, m = part.section, part.material
    held = tuple((r.wall, r.web, (part.offset or s.width(r.wall) / 2) / s.width(r.wall)) for r in part.rows)
    strips = Strips(s, np.ones(len(s.points)), m.e, m.nu, lambda t: t * (pl.cladding(m.clad, t) if m.clad else 1.0), held)
    return strips, *lowest(strips, part.length, lambda _a: math.inf)


def _given(sheet: Sheet, part: Panel) -> Section:
    s, m = part.section, part.material
    sheet.head(N_("Výztuha"))
    sheet.given("A_s", s.area, "mm²", N_("plocha výztuhy ze střednic stěn"))
    sheet.given("E", m.e, "MPa", N_("modul pružnosti výztuhy"), m.source)
    sheet.given("F_cy", m.core if m.clad else m.fcy, "MPa", N_("mez kluzu výztuhy v tlaku"), m.source)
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


def onset_skin(part: Panel, flow: float, project: Project) -> Check:
    sheet = Sheet()
    _given(sheet, part)
    skin = _skin(sheet, part)
    _load(sheet, part, flow)
    if flow <= 0:
        sheet.note(N_("Tažený panel se neboulí."))
        return onset_check(project, part, sheet, math.inf, None, None, ONSET_SKIN)
    between, under = bays(part)
    inner = under > between
    sheet.head(N_("Pružné boulení"))
    sheet.calc("w", "b_r" if inner else "b - b_r", "mm", N_("šířka potahu mezi řadami nýtů pod výztuhou") if inner else
               N_("šířka potahu mezi řadami nýtů sousedních výztuh"))
    sheet.given("k", 4.0, "", N_("dlouhá deska s kloubovými okraji, tuhost výztuhy v kroucení se nezapočítává"), N_("Niu, obr. 11.3.1"))
    sheet.calc("F_c_el", "k*pi**2*E_p/(12*(1 - nu**2))*(t_e/w)**2", "MPa", N_("pružné kritické napětí potahu"), N_("Niu, rov. 11.3.1"))
    _plastic(sheet, skin, "F_c", "F_c_el")
    sheet.head(N_("Posouzení"))
    sheet.calc("f", "P/(A_s*E/E_p + b*t_e)", "MPa", N_("napětí v potahu před vyboulením"))
    x = sheet.calc("x_cr", "F_c/f", "", N_("násobek zadaného zatížení při vyboulení"))
    return onset_check(project, part, sheet, x, SkinWave(max(between, under), inner), None, ONSET_SKIN)


def onset_stringer(part: Panel, flow: float, project: Project) -> Check:
    sheet, picture, x = Sheet(), None, math.inf
    _given(sheet, part)
    m = part.material
    sheet.given("n", m.n, "", N_("exponent křivky, typická hodnota"), m.n_source)
    _skin_short(sheet, part)
    _load(sheet, part, flow)
    if flow > 0:
        strips, wave, _ = _waves(part)
        if wave is not None:
            sheet.head(N_("Boulení výztuhy na potahu"))
            sheet.note(N_("Řady nýtů drží patu výztuhy proti posunu. Natočení nebrání nic, tuhost potahu se nezapočítává."))
            sheet.numeric("F_c_el", wave.factor, "MPa", N_("pružné kritické napětí, půlvlna {a:.0f} mm", a=wave.length), STRIPS)
            pl.compression(sheet, "F_c", "F_c_el")
            sheet.calc("f", "P/(A_s + b*t_e*E_p/E)", "MPa", N_("napětí ve výztuze, celý potah nese"))
            x, picture = sheet.calc("x_cr", "F_c/f", "", N_("násobek zadaného zatížení při vyboulení")), strips.mode(wave.length)
    return replace(onset_check(project, part, sheet, x, picture, None, ONSET_STRINGER), key="stringer")


def _skin_short(sheet: Sheet, part: Panel) -> None:
    sheet.given("b", part.b, "mm", N_("rozteč výztuh"))
    sheet.given("t_e", skin_of(part).t, "mm", N_("účinná tloušťka potahu"))
    sheet.given("E_p", part.skin.e, "MPa", N_("modul pružnosti potahu"), part.skin.source)


def tangent(part: Panel) -> Working:
    """Druhý postup z Niua: Euler s tečným modulem bez vlivu cripplingu. Nejvýš mez kluzu, jen pro srovnání."""
    skin, m, length = skin_of(part), part.material, part.length / math.sqrt(part.c)

    def miss(f: float) -> float:
        now = working(part, f)
        own = pl.eta(f, m.e, m.fcy, m.n) ** 2 * m.e * part.section.area
        other = pl.eta(now.skin, skin.e, skin.fcy, skin.n) ** 2 * m.e * (now.area - part.section.area)
        return math.pi ** 2 * (own + other) / now.area / (length / now.radius) ** 2 - f
    return working(part, m.fcy if miss(m.fcy) > 0 else brentq(miss, 1e-3, m.fcy))


def crippled(sheet: Sheet, part: Panel, flow: float, whole: bool = False) -> tuple[float, Note | None]:
    """Crippling samotné výztuhy po segmentech; celý postup je jen v listu vzpěru, jinde se uvede výsledek."""
    skin, m = skin_of(part), part.material
    stress = flow * part.b / (part.section.area + part.b * skin.t * skin.e / m.e)       # celý potah nese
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
        sheet.numeric("F_d", trip.factor, "MPa", N_("pružné napětí při klopení výztuhy kolem nýtů, půlvlna {a:.0f} mm", a=trip.length),
                      STRIPS)
    limit = trip.factor if trip is not None else math.inf

    def euler(w: Working, most: float = limit) -> float:
        return min(math.pi ** 2 * part.material.e * part.c * (w.radius / part.length) ** 2, most)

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
    known = part.shape in CORNERS and len(part.rows) == (2 if part.shape == "H" else 1) and not (part.c1 or part.c2)
    if known:
        corners, table = CORNERS[part.shape]
        thin = min(w[2] for w in s.walls)
        top = "0.8" if part.shape == "H" else "1"
        sheet.head(N_("Krátký panel podle zkoušek"))
        sheet.given("g", corners, "", N_("počet rohů a řad nýtů"), GERARD)
        sheet.given("t_w", thin, "mm", N_("nejmenší tloušťka výztuhy"))
        sheet.given("beta", float(np.interp(thin / skin.t, *zip(*table, strict=True))), "", N_("součinitel ze zkoušek panelů"), GERARD)
        sheet.calc("A_c", "A_s + b*t_e", "mm²", N_("plná plocha výztuhy s potahem"))
        sheet.calc("F_m", "(F_cy*A_s + F_cyp*b*t_e)/A_c", "MPa", N_("vážená mez kluzu"), GERARD)
        sheet.calc("F_g", f"F_m*min({top}, beta*(g*t_w*t_e/A_c*sqrt(E/F_m))**0.85)", "MPa",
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


def wrinkling(part: Panel, flow: float, project: Project) -> Check:
    """Potah se zvlní i s patou výztuhy; vlna je delší než rozteč nýtů a nýty táhne."""
    sheet = Sheet()
    s = _given(sheet, part)
    skin = _skin(sheet, part)
    _load(sheet, part, flow)
    if flow <= 0:
        sheet.note(N_("Tažený panel se nezvlní."))
        return judged("wrinkling", WRINKLING, ULTIMATE, math.inf, project.required, sheet)
    fcc, trouble = crippled(sheet, part, flow)
    row = max(part.rows, key=lambda r: abs(r.y - s.points[r.web][0]))
    web = max((j for j, w in enumerate(s.walls) if row.web in w[:2] and j not in {r.wall for r in part.rows}), key=s.width)
    sheet.head(N_("Zvlnění potahu"))
    sheet.given("t_w", s.walls[web][2], "mm", N_("tloušťka stojiny"))
    sheet.given("t_a", s.walls[row.wall][2], "mm", N_("tloušťka paty"))
    sheet.given("b_w", s.width(web), "mm", N_("výška stojiny mezi střednicemi"))
    sheet.given("b_o", abs(row.y - float(s.points[row.web][0])), "mm", N_("řada nýtů od střednice stojiny"))
    sheet.given("s", part.pitch, "mm", N_("rozteč nýtů"))
    sheet.given("d", part.d, "mm", N_("průměr nýtu"))
    far, step = sheet.values["b_o"] / s.walls[row.wall][2], part.pitch / part.d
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
    if not part.pull:
        need = N_("Zadejte únosnost nýtu v tahu. Při zvlnění musí jeden nýt unést {p:.0f} N.", p=sheet.values["P_n"])
        return unjudged("wrinkling", WRINKLING, ULTIMATE, need, OPEN, sheet)
    sheet.given("P_t", part.pull, "N", N_("únosnost nýtu v tahu"), N_("zadal uživatel"))
    sheet.head(N_("Posouzení"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    rf = sheet.calc("RF", "N_w*min(1, P_t/P_n)/(j_u*N_x)", "", N_("rezerva do zvlnění potahu nebo utržení nýtů"))
    return judged("wrinkling", WRINKLING, ULTIMATE, rf, project.required, sheet)


def tension(part: Panel, flow: float, project: Project) -> Check:
    sheet, m = Sheet(), part.material
    sheet.given("A_s", part.section.area, "mm²", N_("plocha výztuhy ze střednic stěn"))
    sheet.given("b", part.b, "mm", N_("rozteč výztuh"))
    sheet.given("t", part.t, "mm", N_("tloušťka potahu"))
    fty, ftu = min(m.fty, part.skin.fty), min(m.ftu, part.skin.ftu)
    sheet.given("F_ty", fty, "MPa", N_("mez kluzu v tahu, menší z obou materiálů"))
    sheet.given("F_tu", ftu, "MPa", N_("pevnost v tahu, menší z obou materiálů"))
    sheet.given("N_x", flow, "N/mm", N_("zadané zatížení na jednotku šířky, tlak kladně"))
    sheet.calc("f", "abs(N_x)*b/(A_s + b*t)", "MPa", N_("napětí v plném průřezu"))
    sheet.given("j_l", project.to_ultimate / project.safety, "", N_("provozní zatížení jako násobek zadaného"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    rf = (sheet.calc("RF_y", "F_ty/(j_l*f)", "", N_("kluz při provozním zatížení")),
          sheet.calc("RF_t", "F_tu/(j_u*f)", "", N_("tah při početním zatížení")))
    sheet.note(N_("Oslabení dírami pro nýty výpočet nezahrnuje."))
    return judged("strength", N_("Pevnost v tahu"), ULTIMATE, min(rf), project.required, sheet)


def check(part: Panel, loads: tuple[float, ...], project: Project) -> list[Check]:
    flow = loads[0]
    if flow <= 0:
        return [onset_skin(part, flow, project), tension(part, flow, project)]
    return [f(part, flow, project) for f in (onset_skin, onset_stringer, column, riveted, wrinkling)]
