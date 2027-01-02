"""Stojina s otvory ve smyku: počátek boulení, únosnost stojiny s lemovanými otvory a oslabené průřezy."""
from __future__ import annotations

import math

import numpy as np
from scipy.interpolate import RegularGridInterpolator

from ..i18n import N_, Note
from ..model.material import Material
from ..model.project import EPS, Project, Web
from . import plasticity as pl
from .cutout import Hole, shear
from .plate import after_buckling, onset_check
from .result import BEYOND, ULTIMATE, Check, judged, unjudged
from .sheet import Sheet

KSI, INCH = 6.894757293168, 25.4
CHART = N_("Niu, obr. 13.2.3, str. 536")
KUHN = "Kuhn, NACA WR L-323"
FEM = N_("vlastní číslo, metoda konečných prvků")
COLLAPSE = N_("Únosnost stojiny")
STRENGTH = N_("Pevnost oslabených průřezů")

# Niu, obr. 13.2.3: F0 [ksi] v závislosti na větším z h/t a b/t
SLENDER = (40, 50, 60, 80, 100, 120, 140, 160, 180, 200, 220, 240, 250)
GROSS = {"2024": (24, 21.6, 19.2, 15, 12.05, 10.35, 9, 8, 7.2, 6.7, 6.3, 6, 5.85),
         "7075-T6": (28, 25.1, 22.4, 17.6, 14.1, 12, 10.5, 9.35, 8.45, 7.8, 7.2, 6.85, 6.7)}
DEPTH = (0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 0.75)              # D/h
PITCH = (0.3, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7)        # D/b
K1 = ((.81, .80, .795, .785, .768, .707, .645, .55), (.7925, .779, .766, .747, .731, .675, .617, .53),
      (.7245, .704, .687, .662, .643, .594, .545, .474), (.6415, .619, .600, .572, .545, .502, .460, .403),
      (.549, .5265, .500, .468, .438, .398, .3585, .313), (.4455, .427, .3975, .360, .330, .295, .2575, .2205),
      (.390, .376, .342, .308, .275, .243, .206, .169))
FLANGE = ((0.77, 1.65, 2, 2.5, 3, 3.5, 4, 4.5, 5, 6), (0.1, 0.2, 0.25, 0.3, 0.4, 0.45, 0.5, 0.5, 0.5, 0.55))   # D a šířka lemu f [in]
SEEN = 0.44                                    # nejnižší poměr pozorovaného a vypočteného boulení, 18 zkoušek L-323
BEAD = 442 * KSI                               # L-402, rov. 9, průměr 26 zkoušek
SPREAD = 0.85                                  # snížení průměru; nejnižší zkouška byla 0,92 a plech pevnější než zaručený


def limits(wanted: list[tuple[str, float, float, float]]) -> Note | None:
    for name, low, value, high in wanted:
        if not low - EPS <= value <= high + EPS:
            return N_("{name} = {v:.3g} je mimo rozsah metody {a:g} až {b:g}.", name=name, v=value, a=low, b=high)
    return None


def family(m: Material) -> str:
    """Slitina, pro kterou existují zkoušky; prázdné = žádná."""
    return next((name for name in GROSS if m.form == "sheet" and m.name.startswith(name)), "")


def _start(part: Web, q: float) -> Sheet:
    sheet = Sheet()
    width, height, radius = part.opening
    sheet.head(N_("Zadání"))
    sheet.given("q", abs(q), "N/mm", N_("smykový tok"))
    sheet.given("h", part.h, "mm", N_("výška stojiny mezi řadami nýtů nebo těžišti pásnic"))
    sheet.given("t", part.t, "mm", N_("tloušťka plechu"))
    sheet.given("b", part.b, "mm", N_("rozteč otvorů") if part.row or part.formed else N_("délka pole s otvorem"))
    if part.hole in ("slot", "rect"):
        sheet.given("D_x", width, "mm", N_("šířka otvoru"))
        sheet.given("D_y", height, "mm", N_("výška otvoru"))
        if part.hole == "rect":
            sheet.given("r", radius, "mm", N_("zaoblení rohů otvoru"))
    else:
        sheet.given("D", width, "mm", N_("průměr otvoru"))
    return sheet


def hole(part: Web) -> Hole:
    h, (width, height, radius) = part.h, part.opening
    edge, row = ("S", True) if part.formed else (part.edge, part.row)
    return shear(*(round(v / h, 6) for v in (part.b, width, height, radius)), edge, row, part.material.nu)


def onset(sheet: Sheet, part: Web) -> tuple[float, object, Note | None]:
    m, (width, height, _) = part.material, part.opening
    trouble = limits([("D/b", 0.05, width / part.b, 0.85), ("D/h", 0.05, height / part.h, 0.85),
                        ("b/h", 0.2, part.b / part.h, 4 if part.row or part.formed else 5)])
    pl.material_steps(sheet, m)
    sheet.given("lam", pl.cladding(m.clad, part.t), "", N_("redukce tloušťky plátováním, 1 = bez plátování"),
                N_("Niu, obr. 11.2.6, str. 458"))
    sheet.calc("t_e", "lam*t", "mm", N_("účinná tloušťka"))
    if trouble:
        return 0.0, None, trouble
    sheet.head(N_("Pružné boulení"))
    found = hole(part)
    held = N_("okraje vetknuté") if part.edge == "C" and not part.formed else N_("okraje kloubové")
    sheet.numeric("k", found.k, "", N_("součinitel boulení ke stojině bez otvoru, {e}", e=held), FEM)
    sheet.calc("F_E", "pi**2*E/(12*(1 - nu**2))*(t_e/h)**2", "MPa", N_("vztažné napětí, k = 1"), N_("Niu, rov. 11.2.3, str. 454"))
    sheet.calc("F_g", "k*F_E", "MPa", N_("pružné kritické napětí v plném průřezu"))
    d = "D_x" if part.hole in ("slot", "rect") else "D"
    if part.formed:
        sheet.note(N_("Výpočet lem ani prolis nezapočítává, proto je na bezpečné straně."))
    if part.hole == "flanged":
        inch = float(np.interp(width / INCH, *FLANGE))
        sheet.given("f", inch * INCH, "mm", N_("šířka lemu 45° pro tento průměr"), N_("Niu, obr. 13.2.2, str. 535"))
        sheet.calc("c", "b - D - sqrt(2)*f", "mm", N_("rovná část mezi lemy"))
        if sheet.values["c"] > 0:
            sheet.calc("F_g2", f"{SEEN}*5.35*F_E*((1 - D/h) + (h/(b - D))**2*D/h)*c/b", "MPa",
                       N_("totéž ze zkoušek s lemem, snížené na nejnižší z 18 pozorování"), KUHN)
            if sheet.values["F_g2"] > sheet.values["F_g"]:
                sheet.calc("F_g", "F_g2", "MPa", N_("rozhoduje vyšší hodnota, obě jsou na bezpečné straně"))
    sheet.head(N_("Plasticita"))
    high = "D_y" if part.hole in ("slot", "rect") else "D"
    sheet.calc("m_n", f"max(b/(b - {d}), h/(h - {high}))", "", N_("zvýšení napětí v užším z obou řezů otvorem"))
    sheet.calc("F_s_el", "m_n*F_g", "MPa", N_("pružné kritické napětí v oslabeném průřezu"))
    pl.shear(sheet, "F_s", "F_s_el")
    sheet.calc("q_cr", "F_s*t_e/m_n", "N/mm", N_("smykový tok na počátku boulení"))
    sheet.note(N_("Smyková tuhost stojiny je {a:.0f} % tuhosti stojiny bez otvorů. Pružná špička napětí u okraje otvoru bez lemu je "
                  "{k:.1f}násobek q/t, je potřeba pro únavu.", a=100 * found.stiffness, k=found.peak))
    return sheet.calc("x_cr", "q_cr/q", "", N_("násobek zadaného zatížení při vyboulení")), found, None


def _level(sheet: Sheet, project: Project) -> None:
    sheet.head(N_("Posouzení"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))


def _flanged(part: Web, q: float, project: Project) -> Check:
    """Niu, kap. 13.2: řada kruhových otvorů s lemem 45° ve stojině bez výztuh."""
    sheet = _start(part, q)
    h, t, b, d = part.h, part.t, part.b, part.d
    name = family(part.material)
    trouble = limits([("t [mm]", 0.4, t, 3.2), ("D/h", 0.25, d / h, 0.75), ("D/b", 0.3, d / b, 0.7), ("h/t", 40, h / t, 250),
                        ("b/t", 0, b / t, 250), ("D [mm]", 19, d, 153)])
    if not name:
        trouble = N_("Zkoušky stojin s lemovanými otvory jsou jen pro plechy 2024 a 7075-T6.")
    if trouble:
        return unjudged("collapse", COLLAPSE, ULTIMATE, trouble, BEYOND, sheet)
    sheet.head(N_("Únosnost"))
    sheet.given("lam", pl.cladding(part.material.clad, t), "", N_("redukce tloušťky plátováním, 1 = bez plátování"),
                N_("Niu, obr. 11.2.6, str. 458"))
    sheet.calc("x", "max(h, b)/t", "", N_("štíhlost, větší z h/t a b/t"))
    sheet.numeric("F_0", float(np.interp(sheet.values["x"], SLENDER, GROSS[name])) * KSI, "MPa",
                  N_("dovolené napětí v plném průřezu, křivka {m}", m="2024-T4" if name == "2024" else name), CHART)
    sheet.calc("y", "D/h", "", N_("výška otvoru ku výšce stojiny"))
    sheet.calc("z", "D/b", "", N_("průměr otvoru k rozteči"))
    y, z = (float(np.clip(sheet.values[k], axis[0], axis[-1])) for k, axis in (("y", DEPTH), ("z", PITCH)))
    sheet.numeric("K_1", float(RegularGridInterpolator((DEPTH, PITCH), K1)((y, z))), "",
                  N_("opravný součinitel, odečet z grafu"), CHART)
    sheet.calc("q_u", "K_1*F_0*lam*t", "N/mm", N_("únosný smykový tok"), N_("Niu, rov. 13.2.2, str. 535"))
    _level(sheet, project)
    rf = sheet.calc("RF", "q_u/(j_u*q)", "", N_("rezerva do zhroucení stojiny"))
    sheet.head(N_("Nýty mezi stojinou a pásnicí"))
    sheet.calc("q_n", "max(1.25, 0.67*b/(b - D))*j_u*q", "N/mm", N_("početní smykový tok, na který se mají nýty navrhnout"),
               N_("Niu, rov. 13.2.5 a 13.2.6, str. 536"))
    return judged("collapse", COLLAPSE, ULTIMATE, rf, project.required, sheet)


def _beaded(part: Web, q: float, project: Project) -> Check:
    """NACA WR L-402: řada kruhových otvorů s prolisem dokola."""
    sheet = _start(part, q)
    h, t, b, d = part.h, part.t, part.b, part.d
    trouble = limits([("t [mm]", 0.76, t, 1.65), ("D/h", 0.19, d / h, 0.41), ("D/b", 0.25, d / b, 0.47), ("h/t", 66, h / t, 177),
                        ("D [mm]", 26, d, 41)])
    if family(part.material) != "2024":
        trouble = N_("Zkoušky stojin s prolisy kolem otvorů jsou jen pro plech 2024.")
    if trouble:
        return unjudged("collapse", COLLAPSE, ULTIMATE, trouble, BEYOND, sheet)
    sheet.head(N_("Únosnost"))
    sheet.given("lam", pl.cladding(part.material.clad, t), "", N_("redukce tloušťky plátováním, 1 = bez plátování"),
                N_("Niu, obr. 11.2.6, str. 458"))
    sheet.given("C", BEAD, "MPa", N_("konstanta ze zkoušek, 442 ksi"), "Kuhn, NACA WR L-402")
    sheet.calc("F_g", "C*(lam*t/h)**(3/4)", "MPa", N_("průměrné napětí při zhroucení v plném průřezu"), "Kuhn, NACA WR L-402")
    sheet.calc("q_u", f"{SPREAD}*F_g*lam*t", "N/mm", N_("únosný smykový tok po snížení na rozptyl zkoušek"))
    sheet.note(N_("Platí pro prolis jako ve zkouškách: vnější průměr asi o 30 mm větší než otvor, hloubka 2,5 až 3,6 mm."))
    _level(sheet, project)
    rf = sheet.calc("RF", "q_u/(j_u*q)", "", N_("rezerva do zhroucení stojiny"))
    return judged("collapse", COLLAPSE, ULTIMATE, rf, project.required, sheet)


def cut(size: float, other: float, radius: float, at: np.ndarray) -> np.ndarray:
    """Rozměr otvoru ve vzdálenosti ``at`` od jeho středu; ``size`` je rozměr uprostřed, ``other`` rozměr ve směru ``at``."""
    deep = np.clip(at - (other / 2 - radius), 0, radius)
    return size - 2 * (radius - np.sqrt(radius ** 2 - deep ** 2))


def _weakest(part: Web, factor: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """Nejslabší řez sloupkem mezi otvory a pásem nad otvorem: vzdálenost od středu otvoru a šířka řezu.

    ``factor`` je 6 pro pružný a 4 pro zplastizovaný průřez; každý má nejslabší řez jinde.
    """
    width, height, radius = part.opening
    share = 1 if part.row or part.formed else 2                      # u jednoho otvoru nesou smyk dva krajní sloupky
    out = []
    for size, along, whole, parts in ((width, height, part.b, share), (height, width, part.h, 2)):
        at = np.linspace(0, along / 2, 401)
        left = (whole - cut(size, along, radius, at)) / parts
        used = np.hypot(factor * at / left ** 2, math.sqrt(3) / left)
        i = int(np.argmax(used))
        out.append((float(at[i]), float(left[i])))
    return out[0], out[1]


def strength(part: Web, q: float, project: Project) -> Check:
    """Sloupek mezi otvory a pás nad otvorem jako krátké nosníky: do provozního zatížení bez kluzu, při početním plasticky."""
    sheet, m = _start(part, q), part.material
    for name, value, text in (("F_y", min(m.fcy, m.fty), N_("menší z mezí kluzu v tahu a v tlaku")), ("F_tu", m.ftu, N_("pevnost v tahu")),
                              ("F_su", m.fsu, N_("pevnost ve smyku"))):
        sheet.given(name, value, "MPa", text, m.source)
    sheet.given("j_l", project.to_ultimate / project.safety, "", N_("provozní zatížení jako násobek zadaného"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    single = not (part.row or part.formed)
    d, e = ("D_x", "D_y") if part.hole in ("slot", "rect") else ("D", "D")
    elastic, plastic = _weakest(part, 6), _weakest(part, 4)
    rf = []
    for i, title, force, least in (
            (1, N_("Sloupek mezi otvory") if not single else N_("Sloupky vedle otvoru"), "q*b/2" if single else "q*b",
             f"(b - {d})/2" if single else f"b - {d}"),
            (2, N_("Pás nad otvorem a pod ním"), "q*h/2", f"(h - {e})/2")):
        sheet.head(title)
        sheet.calc(f"V_{i}", force, "N", N_("posouvající síla"))
        sheet.calc(f"w_{i}", least, "mm", N_("nejmenší šířka"))
        sheet.calc(f"tau_{i}", f"V_{i}/(w_{i}*t)", "MPa", N_("smyk v nejužším místě"), N_("Niu, rov. 13.2.3 a 13.2.4, str. 536"))
        rf.append(sheet.calc(f"RF_{i}s", f"F_su/(j_u*tau_{i})", "", N_("smyk při početním zatížení")))
        for tag, factor, where, text in (("y", 6, elastic, N_("srovnávací napětí z ohybu a smyku, pružný průřez")),
                                         ("u", 4, plastic, N_("srovnávací napětí z ohybu a smyku, zplastizovaný průřez"))):
            a, v, s = f"a_{i}{tag}", f"v_{i}{tag}", f"s_{i}{tag}"
            sheet.numeric(a, where[i - 1][0], "mm", N_("nejvíc namáhaný řez, vzdálenost od středu otvoru"))
            sheet.numeric(v, where[i - 1][1], "mm", N_("šířka v tomto řezu"))
            sheet.calc(s, f"sqrt(({factor}*V_{i}*{a}/(t*{v}**2))**2 + 3*(V_{i}/(t*{v}))**2)", "MPa", text, N_("von Mises"))
            rf.append(sheet.calc(f"RF_{i}{tag}", f"F_y/(j_l*{s})" if tag == "y" else f"F_tu/(j_u*{s})", "",
                                 N_("kluz při provozním zatížení") if tag == "y" else N_("pevnost při početním zatížení")))
    return judged("strength", STRENGTH, ULTIMATE, min(rf), project.required, sheet)


def check(part: Web, loads: tuple[float, ...], project: Project) -> list[Check]:
    q = loads[0]
    sheet = _start(part, q)
    x, shape, trouble = onset(sheet, part)
    first = onset_check(project, part, sheet, x, shape, trouble)
    if part.formed:
        return [first, (_flanged if part.hole == "flanged" else _beaded)(part, q, project), strength(part, q, project)]
    return [first, strength(part, q, project), *after_buckling(project, x, N_(
        "Stojina s otvorem bez lemu se vyboulí dřív než při početním zatížení s požadovanou rezervou. "
        "Pro její únosnost po vyboulení nejsou podklady."))]
