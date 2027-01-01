"""Otvor uprostřed každého pole stojiny s výztuhami: lem 45° podle Niua, kap. 13.3, nebo přinýtovaný prstenec, kap. 13.4."""
from __future__ import annotations

import numpy as np
from scipy.interpolate import RegularGridInterpolator

from ..i18n import N_, Note
from ..model.material import stock
from ..model.project import Girder, Project, Web
from . import plasticity as pl
from . import web as plain
from .cutout import Hole, shear
from .result import BEYOND, OPEN, ULTIMATE, Check, judged, unjudged
from .sheet import Sheet
from .tension import family

KSI, INCH = plain.KSI, plain.INCH
COLLAPSE, POST, RING = N_("Únosnost stojiny s otvory"), N_("Tuhost výztuhy u otvorů"), N_("Prstenec kolem otvoru")
SMALL = N_("Výztuha má málo plochy, aby pole s otvorem udržela. Potřebuje aspoň {a:.0f} mm².")
CHART = N_("Niu, obr. 13.3.6, str. 542")

# Niu, obr. 13.3.6: K2 v závislosti na b/t a D/h, odečteno z grafu
SLENDER = (40, 50, 70, 90, 110, 130, 150, 170, 190, 210, 230, 250)
DEPTH = (0.3, 0.4, 0.5, 0.6, 0.7)
K2 = ((.505, .60, .767, .927, 1.072, 1.205, 1.351, 1.484, 1.605, 1.722, 1.803, 1.875),
      (.445, .519, .66, .80, .923, 1.04, 1.156, 1.269, 1.378, 1.472, 1.549, 1.60),
      (.368, .435, .554, .667, .772, .868, .967, 1.062, 1.153, 1.235, 1.305, 1.36),
      (.297, .352, .45, .538, .619, .693, .769, .842, .911, .971, 1.025, 1.066),
      (.22, .26, .339, .402, .472, .528, .584, .639, .695, .738, .778, .80))
# Niu, obr. 13.3.5: největší štíhlost paty a stojiny úhelníku podle jeho tloušťky [in]
THICK = (.032, .040, .050, .063, .071, .080, .090, .100, .125)
FOOT = (12.5, 12.5, 11.5, 10, 9.5, 9, 9, 9, 9)
LEG = (16, 16, 15, 13, 12, 12, 12, 12, 12)
# Niu, obr. 13.4.2: smykový tok na součet tlouštěk prstence a stojiny [ksi] podle W/D, přímky procházejí počátkem
WIDTH = (0.35, 0.40, 0.45, 0.50)
DONUT = {"2024": (5.4, 6.35, 6.95, 7.3), "7075": (6.4, 7.7, 8.4, 8.8)}


def _sizes(sheet: Sheet, part: Girder) -> None:
    sheet.given("d_c", part.between, "mm", N_("šířka pole, u oboustranných výztuh světlá, u jednostranných mezi řadami nýtů"))
    sheet.given("h_c", part.clear, "mm", N_("výška pole mezi pásnicemi"))
    sheet.given("D", part.d, "mm", N_("průměr otvoru"))


def _start(part: Girder, q: float) -> Sheet:
    sheet = Sheet()
    sheet.head(N_("Zadání"))
    sheet.given("q", q, "N/mm", N_("smykový tok"))
    sheet.given("t", part.t, "mm", N_("tloušťka stojiny"))
    _sizes(sheet, part)
    return sheet


def legs(part: Girder) -> tuple[float, float]:
    """Šířka paty a výška výztuhy přes vnější líce."""
    s = part.section
    left, right = part.feet
    top = float(s.points[:, 1].max()) - 1e-3
    flange = max((t for a, b, t in s.walls if min(s.points[a][1], s.points[b][1]) > top), default=0.0)
    lip = (part.t2 or part.t1 or part.tw) if part.c2 and part.shape != "L" else 0.0
    return right - left + (part.rows[0].stem.t + lip) / 2, float(np.ptp(s.points[:, 1])) + (part.foot + flange) / 2


def outside(part: Girder) -> Note | None:
    """Proč neplatí postup pro stojinu s výztuhami a lemovanými otvory."""
    h, b, t, d = part.clear, part.between, part.t, part.d
    if part.double or part.shape not in ("L", "Z", "U"):
        return N_("Postup pro lemované otvory mezi výztuhami platí jen pro výztuhy L, Z nebo U z jedné strany stojiny.")
    if not plain.family(part.skin):
        return N_("Zkoušky stojin s lemovanými otvory jsou jen pro plechy 2024 a 7075-T6.")
    trouble = plain.limits([("t [mm]", 0.635, t, 3.175), ("dc/hc", 0.235, b / h, 1), ("hc/t", 115, h / t, 1500), ("D/hc", 0.3, d / h, 0.7),
                            ("dc/t", 40, b / t, 250), ("D [mm]", 19, d, 153)])
    if trouble:
        return trouble
    # rov. 13.3.1, D/hc ≤ 0,85 − 0,1·hc/dc, je při D ≤ 0,85·dc a D ≤ 0,7·hc splněná vždy
    if part.foot < t - 1e-9:
        return N_("Výztuha musí být aspoň tak silná jako stojina.")
    if small(part):
        return small(part)
    names = "b2/t" if part.shape != "L" and part.b2 else "b1/t", "h/t"
    for name, value, thick, most in zip(names, legs(part), (part.foot, part.rows[0].stem.t), (FOOT, LEG), strict=True):
        slim, most = value / thick, float(np.interp(thick / INCH, THICK, most))
        if slim > most + 1e-9:
            return N_("Stěna výztuhy je moc štíhlá: {n} = {v:.1f}, postup dovoluje nejvýš {m:.1f}.", n=name, v=slim, m=most)
    return None


def small(part: Girder) -> Note | None:
    """Má výztuha dost plochy? Na zatížení to nezávisí."""
    need = (0.385 - 0.08 * (part.between / part.clear) ** 3) * part.between * part.t
    return (SMALL[0], {"a": need}) if part.section.area * part.pair < need else None


def onset(sheet: Sheet, part: Girder) -> Hole:
    """Kolikrát otvor sníží napětí při boulení pole mezi výztuhami."""
    h = part.clear
    ring = (round(part.ring / h, 6), round(part.ring_t / part.t, 6)) if part.hole == "ring" else (0.0, 0.0)
    size = round(part.d / h, 6)
    found = shear(round(part.between / h, 6), size, size, size / 2, "S", False, part.skin.nu, ring=ring)
    sheet.head(N_("Vliv otvoru na boulení"))
    sheet.given("D", part.d, "mm", N_("průměr otvoru"))
    if part.hole == "ring":
        sheet.given("W", part.ring, "mm", N_("šířka prstence"))
        sheet.given("t_r", part.ring_t, "mm", N_("tloušťka prstence"))
    sheet.numeric("k_d", found.k, "", N_("součinitel boulení pole s otvorem k výšce pole, okraje kloubové"), plain.FEM)
    short = "d_c" if part.between <= part.clear else "h_c"
    sheet.calc("k_0", f"k_s*(h_c/{short})**2", "", N_("totéž bez otvoru"))
    sheet.calc("r_d", "min(k_d/k_0, 1)", "", N_("snížení otvorem"))
    sheet.note(N_("Prstenec se počítá, jako by po stojině klouzal. Dvě zkoušky NASA CR-132548 s prstencem z jedné "
                  "strany vyšly 1,3krát a 2krát výš.")
               if part.hole == "ring" else N_("Lem otvoru výpočet nezapočítává, proto je na bezpečné straně."))
    return found


def _level(sheet: Sheet, project: Project) -> None:
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))


def collapse(part: Girder, q: float, project: Project) -> Check:
    sheet, name = _start(part, q), plain.family(part.skin)
    sheet.head(N_("Únosnost"))
    sheet.given("lam", pl.cladding(part.skin.clad, part.t), "", N_("redukce tloušťky plátováním, 1 = bez plátování"),
                N_("Niu, obr. 11.2.6, str. 458"))
    slim = sheet.calc("x", "d_c/t", "", N_("štíhlost pole"))
    sheet.numeric("F_0", float(np.interp(slim, plain.SLENDER, plain.GROSS[name])) * KSI, "MPa",
                  N_("dovolené napětí v plném průřezu, křivka {m}", m="2024-T4" if name == "2024" else name), plain.CHART)
    deep = sheet.calc("y", "D/h_c", "", N_("průměr otvoru k výšce pole"))
    sheet.numeric("K_2", float(RegularGridInterpolator((DEPTH, SLENDER), K2)((np.clip(deep, 0.3, 0.7), np.clip(slim, 40, 250)))), "",
                  N_("opravný součinitel, odečet z grafu"), CHART)
    sheet.calc("q_u", "K_2*F_0*lam*t", "N/mm", N_("únosný smykový tok"), N_("Niu, rov. 13.3.5, str. 542"))
    sheet.note(N_("Graf je z knihy, zkoušky, ze kterých vznikl, kniha neuvádí."))
    sheet.head(N_("Posouzení"))
    _level(sheet, project)
    rf = sheet.calc("RF", "q_u/(j_u*q)", "", N_("rezerva do zhroucení stojiny"))
    return judged("collapse", COLLAPSE, ULTIMATE, rf, project.required, sheet)


def upright(part: Girder, q: float, project: Project) -> Check:
    """Nejmenší plocha a tuhost výztuhy podle Niua."""
    sheet = _start(part, q)
    sheet.head(N_("Výztuha"))
    sheet.given("A_s", part.section.area, "mm²", N_("plocha výztuhy ze střednic stěn"))
    sheet.calc("A_m", "(0.385 - 0.08*(d_c/h_c)**3)*d_c*t", "mm²", N_("nejmenší plocha výztuhy"), N_("Niu, rov. 13.3.2, str. 541"))
    if part.double:
        sheet.given("I_1", part.section.iy, "mm⁴", N_("moment setrvačnosti výztuhy k vlastnímu těžišti, ohyb ze stojiny"))
        sheet.given("e", part.arm, "mm", N_("těžiště výztuhy od střední roviny stojiny"))
        sheet.calc("I_s", "2*(I_1 + A_s*e**2)", "mm⁴", N_("moment setrvačnosti dvojice výztuh ke střední rovině stojiny"))
    else:
        sheet.given("I_s", part.section.iy, "mm⁴", N_("moment setrvačnosti výztuhy k vlastnímu těžišti, ohyb ze stojiny"))
    _level(sheet, project)
    sheet.given("E_m", 1e8 * KSI / 1000, "MPa", N_("konstanta vzorce, 10⁸ psi"), N_("Niu, rov. 13.3.3, str. 541"))
    sheet.calc("I_m", "j_u*q*d_c*h_c**3/(E_m*(h_c - D))", "mm⁴", N_("nejmenší moment setrvačnosti"), N_("Niu, rov. 13.3.3, str. 541"))
    sheet.head(N_("Posouzení"))
    rf = sheet.calc("RF", "I_s/I_m", "", N_("rezerva tuhosti výztuhy"))
    trouble = small(part)
    if trouble and rf >= project.required:
        return unjudged("stiffness", POST, ULTIMATE, trouble, BEYOND, sheet)
    return judged("stiffness", POST, ULTIMATE, rf, project.required, sheet)


def strength(part: Girder, q: float, project: Project) -> Check:
    """Stojina mezi otvory a nad nimi; výztuhy a pásnice výpočet nezapočítává."""
    return plain.strength(Web(name=part.name, material=part.skin, cases=part.cases, h=part.clear, t=part.t, b=part.b, d=part.d,
                              hole="flanged"), q, project)


def unfit(part: Girder) -> Note | None:
    """Proč se únosnost prstence nedá určit. Na zatížení to nezávisí."""
    if family(part.skin) not in DONUT:
        return N_("Graf pro prstence kolem otvoru je jen pro plechy 2024-T3 a 7075-T6.")
    if part.ring / part.d < WIDTH[0] - 1e-9:
        return N_("Prstenec je moc úzký, šířka W musí být aspoň 0,35 průměru otvoru.")
    trouble = plain.limits([("D/he", 0, part.d / part.depth, 0.5), ("tr + t [mm]", 1, part.ring_t + part.t, 8.6)])
    if trouble or stock(part.skin, part.ring_t):
        return trouble
    return N_("Prstenec má tloušťku {t:g} mm, hodnoty materiálu {m} platí nejvýš do {s:g} mm.",
              t=part.ring_t, m=part.skin.name, s=part.skin.high)


def ring(part: Girder, q: float, project: Project) -> Check:
    sheet = _start(part, q)
    name, ratio = family(part.skin), part.ring / part.d
    sheet.given("W", part.ring, "mm", N_("šířka prstence"))
    sheet.given("t_r", part.ring_t, "mm", N_("tloušťka prstence"))
    trouble, thick = unfit(part), stock(part.skin, part.ring_t)
    if trouble or not thick:
        return unjudged("ring", RING, ULTIMATE, trouble, BEYOND, sheet)
    sheet.head(N_("Prstenec"))
    _level(sheet, project)
    sheet.numeric("F_r", float(np.interp(ratio, WIDTH, DONUT[name])) * KSI, "MPa",
                  N_("únosný smykový tok na součet tlouštěk, odečet z grafu, nad W/D = 0,5 se nezvyšuje"), N_("Niu, obr. 13.4.2, str. 546"))
    sheet.calc("q_r", "F_r*(t_r + t)", "N/mm", N_("smykový tok, který prstenec převede kolem otvoru"))
    sheet.calc("RF_r", "q_r/(j_u*q)", "", N_("rezerva prstence podle grafu"))
    sheet.head(N_("Smyk v oslabeném průřezu"))
    weak = min(part.skin, thick, key=lambda m: m.fsu)
    sheet.given("F_su", weak.fsu, "MPa", N_("pevnost ve smyku"), weak.source)
    if thick != part.skin:
        sheet.note(N_("Prstenec je tlustší než polotovar stojiny, patří mu hodnoty {a}. Počítá se s nižší z obou pevností.", a=thick.title))
    sheet.calc("tau_1", "j_u*q*d_c/((d_c - D)*t + 2*W*t_r)", "MPa", N_("smyk mezi otvorem a výztuhami"))
    sheet.calc("tau_2", "j_u*q*h_c/((h_c - D)*t + 2*W*t_r)", "MPa", N_("smyk mezi otvorem a pásnicemi"))
    sheet.calc("RF_s", "F_su/max(tau_1, tau_2)", "", N_("rezerva ve smyku"))
    sheet.head(N_("Nýty prstence"))
    need = sheet.calc("P_R", "2*j_u*q*D*t_r/(t_r + 0.8*t)", "N", N_("síla na nýty jedné poloviny prstence"),
                      N_("Niu, rov. 13.4.1, str. 547"))
    sheet.note(N_("Počítají se nýty na jedné straně otvoru mezi dvěma rovnoběžnými tečnami otvoru. Rozhoduje střih nebo otlačení."))
    known = sheet.calc("RF_k", "min(RF_r, RF_s)", "", N_("rezerva prstence bez nýtů"))
    if not part.hold and known < project.required:
        sheet.note(N_("Chybí únosnost nýtů. Nevyhovuje ale už to, co zadané je."))
        return judged("ring", RING, ULTIMATE, known, project.required, sheet)
    if not part.hold:
        return unjudged("ring", RING, ULTIMATE, N_("Zadejte únosnost nýtů prstence. Na jedné straně otvoru musí při početním zatížení "
                                                   "unést {p:.0f} N.", p=need), OPEN, sheet)
    sheet.given("P_a", part.hold, "N", N_("únosnost nýtů na jedné straně otvoru"), N_("zadal uživatel"))
    sheet.calc("RF_n", "P_a/P_R", "", N_("rezerva nýtů"))
    sheet.head(N_("Posouzení"))
    rf = sheet.calc("RF", "min(RF_k, RF_n)", "", N_("rezerva prstence"))
    return judged("ring", RING, ULTIMATE, rf, project.required, sheet)
