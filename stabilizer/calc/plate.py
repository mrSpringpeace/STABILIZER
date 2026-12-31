"""Rovná obdélníková deska: počátek boulení v tlaku, ohybu, smyku a jejich kombinaci."""
from __future__ import annotations

import math

from scipy.optimize import brentq

from ..i18n import N_, Note
from ..model.project import Plate, Project
from . import plasticity as pl
from .result import BEYOND, ONSET, ULTIMATE, Check, judged, unjudged
from .ritz import Buckling, buckling
from .sheet import Sheet

RITZ = N_("vlastní číslo, Ritzova metoda")
TOLERANCE = 0.08                               # vzorec proti Ritzovi
PLASTIC = 0.95                                 # pod touto redukcí rozhoduje v kombinaci i interakční rovnice
TOLERANCE_MIX = 0.20                           # interakce proti společné úloze
NAMES = {"c": N_("Tlak ve směru x"), "b": N_("Ohyb v rovině"), "y": N_("Tlak ve směru y"), "s": N_("Smyk")}
TITLE = N_("Počátek boulení")
STRENGTH = N_("Pevnost nevybouleného plechu")


def edge_text(edges: str) -> str:
    return "–".join(edges)


def stresses(sheet: Sheet, plate: Plate, loads: tuple[float, ...]) -> dict[str, float]:
    """Napětí na účinné tloušťce; nulové složky vynechá."""
    out = {}
    for key, symbol, stress, value in zip("cbys", ("N_x", "N_b", "N_y", "N_xy"), ("sigma_x", "sigma_b", "sigma_y", "tau"), loads,
                                          strict=True):
        if not value:
            continue
        text = NAMES[key]
        if plate.flow:
            sheet.given(symbol, value, "N/mm", N_("zadané zatížení: {what}", what=text))
            out[key] = sheet.calc(f"f_{key}", f"{symbol}/t_e", "MPa", N_("napětí: {what}", what=text))
        else:
            sheet.given(stress, value, "MPa", N_("zadané napětí: {what}", what=text))
            out[key] = sheet.calc(f"f_{key}", f"{stress}*t/t_e", "MPa", N_("napětí na účinné tloušťce: {what}", what=text))
    return out


def formula(key: str, edges: str, ratio: float) -> tuple[str, Note] | None:
    """Vzorec pro součinitel k jako nezávislá kontrola, když pro dané okraje platí."""
    sides = "".join(sorted(edges[2:]))
    if key == "c" and edges == "SSSS":
        m = min(range(1, 60), key=lambda m: (m / ratio + ratio / m) ** 2)
        return f"({m}/r + r/{m})**2", N_("přesné řešení, {m} vln", m=m)
    if key == "y" and edges == "SSSS":
        m = min(range(1, 60), key=lambda m: (m * ratio + 1 / (m * ratio)) ** 2)
        return f"(1/r)**2*({m}*r + 1/({m}*r))**2", N_("přesné řešení, {m} vln", m=m)
    if key == "s" and edges in ("SSSS", "CCCC"):
        one, two = ("5.34", "4") if edges == "SSSS" else ("8.98", "5.6")
        return (f"{one} + {two}/r**2" if ratio >= 1 else f"{one}/r**2 + {two}"), N_("Gerard, Becker, NACA TN 3781")
    if key == "b" and edges == "SSSS" and ratio >= 0.6:
        return "23.9", N_("Gerard, Becker, NACA TN 3781")
    if key == "c" and edges[:2] == "SS" and sides == "FS":
        return "0.425 + 1/r**2", N_("Timoshenko, Gere, volný podélný okraj")
    if key == "c" and sides == "CC" and ratio >= 4:
        return "6.97", N_("Gerard, Becker, NACA TN 3781, dlouhá deska")
    if key == "c" and sides == "CF" and ratio >= 5:
        return "1.28", N_("Gerard, Becker, NACA TN 3781, dlouhá deska")
    return None


def terms_text(found: Buckling) -> Note:
    return N_("vlastní číslo, Ritzova metoda, {m} × {n} členů", m=found.terms[0], n=found.terms[1])


def onset(sheet: Sheet, plate: Plate, loads: tuple[float, ...]) -> tuple[float, object, Note | None]:
    """Násobek zadaného zatížení na počátku boulení, tvar vyboulení a důvod, proč výsledek neplatí."""
    m, trouble = plate.material, None
    sheet.head(N_("Zadání"))
    sheet.given("a", plate.a, "mm", N_("délka desky ve směru x"))
    sheet.given("b", plate.b, "mm", N_("šířka desky ve směru y"))
    sheet.given("t", plate.t, "mm", N_("tloušťka plechu"))
    pl.material_steps(sheet, m)
    if m.clad:
        sheet.given("lam", pl.cladding(m.clad, plate.t), "", N_("redukce tloušťky plátováním"), N_("Niu, obr. 11.2.6, str. 458"))
        sheet.calc("t_e", "lam*t", "mm", N_("účinná tloušťka"))
    else:
        sheet.calc("t_e", "t", "mm", N_("účinná tloušťka, plech není plátovaný"))
    f = stresses(sheet, plate, loads)

    sheet.head(N_("Pružné boulení"))
    ratio = sheet.calc("r", "a/b", "", N_("poměr stran, okraje {e}", e=edge_text(plate.edges)))
    base = sheet.calc("F_E", "pi**2*E/(12*(1 - nu**2))*(t_e/b)**2", "MPa", N_("vztažné napětí, k = 1"), N_("Niu, rov. 11.2.3, str. 454"))
    single: dict[str, float] = {}
    active = {k: v for k, v in f.items() if k in "bs" or v > 0}
    for key, value in active.items():
        sign = math.copysign(1.0, value)
        found = buckling(ratio, plate.edges, nu=m.nu, **{"k" + key.replace("c", "x"): sign})
        sheet.numeric(f"k_{key}", found.factor, "", N_("součinitel boulení: {what}", what=NAMES[key]), terms_text(found))
        hand = formula(key, plate.edges, ratio)
        if hand:
            check = sheet.calc(f"k_{key}_v", hand[0], "", N_("kontrola vzorcem"), hand[1])
            if not (key == "b" and check < found.factor) and abs(check / found.factor - 1) > TOLERANCE:
                trouble = N_("Vzorec a přímý výpočet součinitele se liší o víc než {p} %. Prověřte okraje a poměr stran.",
                             p=round(TOLERANCE * 100))
        sheet.calc(f"F_{key}_el", f"k_{key}*F_E", "MPa", N_("pružné kritické napětí: {what}", what=NAMES[key]), N_("Niu, rov. 11.3.1"))
    if not active:
        return math.inf, None, None

    sheet.head(N_("Plasticita"))
    for key in active:
        single[key] = (pl.shear if key == "s" else pl.compression)(sheet, f"F_{key}", f"F_{key}_el")
        sheet.calc(f"R_{key}", f"abs(f_{key})/F_{key}", "", N_("poměr zatížení ke kritickému: {what}", what=NAMES[key]))
    given = {"kx": f.get("c", 0.0), "kb": f.get("b", 0.0), "ky": f.get("y", 0.0), "ks": f.get("s", 0.0)}
    scale = max(map(abs, given.values()))
    both = buckling(ratio, plate.edges, nu=m.nu, shape=True, **{k: v / scale for k, v in given.items()})
    if len(f) == 1:
        key = next(iter(single))
        x = sheet.calc("x_cr", f"1/R_{key}", "", N_("násobek zadaného zatížení při vyboulení"))
        _sensitivity(sheet, x, m.n, lambda n: _one(key, sheet.values, n))
        return x, both.shape, trouble

    sheet.head(N_("Kombinace zatížení"))
    if math.isinf(both.factor):
        sheet.note(N_("Tahové složky desku stabilizují, při tomto poměru zatížení se nevyboulí."))
        return math.inf, None, trouble
    sheet.numeric("x_el", both.factor * base / scale, "", N_("pružný násobek všech složek najednou"), terms_text(both))
    mid, bend, y, s = (f.get(k, 0.0) for k in "cbys")
    edge = max((mid + bend, mid - bend), key=lambda v: v * v + y * y - v * y)
    sheet.numeric("f_x", edge, "MPa", N_("normálové napětí ve směru x na více namáhaném okraji"))
    for name in ("y", "s"):
        if name not in f:
            sheet.values[f"f_{name}"] = 0.0
    sheet.calc("s_n", "sqrt(f_x**2 + f_y**2 - f_x*f_y)" if y else "abs(f_x)", "MPa", N_("srovnávací normálové napětí"))
    if s:
        sheet.calc("s_e", "sqrt(s_n**2 + (f_s/0.55)**2)", "MPa", N_("srovnávací napětí se smykem, Fsy = 0,55 Fcy"))
        sheet.calc("w", "(s_n**2 + (f_s/0.55)**2/(1.1*(1 + nu)))/s_e**2", "", N_("váha mezi rovnicí pro tlak a pro smyk"),
                   N_("přechod mezi rov. 11.2.7 a 11.2.8"))
    else:
        sheet.calc("s_e", "s_n", "MPa", N_("srovnávací napětí"))
        sheet.calc("w", "1", "", N_("váha mezi rovnicí pro tlak a pro smyk"))
    v = sheet.values
    x = sheet.numeric("x_cr", _mixed(v, m.n), "", N_("násobek zadaného zatížení při vyboulení, řešení rovnice x = η · x_el"),
                      N_("Niu, rov. 11.2.7 a 11.2.8"))
    sheet.calc("eta", "(1 + 0.002*E*n*w/F_cy*(x_cr*s_e/F_cy)**(n - 1))**(-1/2)", "", N_("plastická redukce při tomto násobku"))
    keys = "".join(sorted(f))
    rule = {"cs": ("2/(R_c + sqrt(R_c**2 + 4*R_s**2))", N_("Rs² + Rc = 1, Niu, obr. 11.5.2")),
            "bs": ("1/sqrt(R_b**2 + R_s**2)", N_("Rs² + Rb² = 1, Niu, obr. 11.5.3"))}.get(keys)
    hand_x = None
    if set(f) == set(active):
        if rule:
            hand_x = sheet.calc("x_i", rule[0], "", N_("kontrola interakční rovnicí"), rule[1])
        elif keys == "bc":
            rb, rc = v["R_b"], v["R_c"]
            hand_x = sheet.numeric("x_i", brentq(lambda q: (q * rb) ** 1.75 + q * rc - 1, 0, 1 / max(rb, rc)), "",
                                   N_("kontrola interakční rovnicí"), N_("Rb^1,75 + Rc = 1, Niu, obr. 11.5.4"))
    if hand_x and x > hand_x * (1 + TOLERANCE_MIX):
        trouble = N_("Společná úloha dává o víc než {p} % vyšší únosnost než interakční rovnice. Prověřte okraje a podíl plasticity.",
                     p=round(TOLERANCE_MIX * 100))
    _sensitivity(sheet, x, m.n, lambda n: _mixed(v, n))
    if hand_x and hand_x < x and v["eta"] < PLASTIC:
        sheet.note(N_("Plasticita snižuje napětí o víc než 5 %. Přímý výpočet kombinace v ní není ověřený zkouškami, proto rozhoduje "
                      "přísnější interakční rovnice."))
        x = sheet.calc("x_cr", "x_i", "", N_("rozhodující násobek zadaného zatížení"))
    return x, both.shape, trouble


def _one(key: str, v: dict[str, float], n: float) -> float:
    if key == "s":
        return pl.reduced(v["F_s_el"], v["G"], v["F_sy"], n) / abs(v["f_s"])
    return pl.reduced(v[f"F_{key}_el"], v["E"], v["F_cy"], n) / abs(v[f"f_{key}"])


def _mixed(v: dict[str, float], n: float) -> float:
    s = v["s_e"]
    return pl.reduced(v["x_el"] * s, v["E"] * v["w"], v["F_cy"], n) / s


def _sensitivity(sheet: Sheet, x: float, n: float, again) -> None:
    """Exponent n není zaručený, proto list ukáže, co udělá jeho změna."""
    low, high = again(max(n / 1.5, 2.0)), again(n * 1.5)
    if max(abs(low / x - 1), abs(high / x - 1)) > 0.005:
        sheet.note(N_("Citlivost na n: pro n = {a:.0f} vychází násobek {x:.3f}, pro n = {b:.0f} vychází {y:.3f}.",
                      a=max(n / 1.5, 2.0), x=low, b=n * 1.5, y=high))


def strength(plate: Plate, loads: tuple[float, ...], project: Project) -> Check:
    """Statická pevnost na skutečné tloušťce: kluz při provozním a pevnost při početním zatížení."""
    sheet, m = Sheet(), plate.material
    for name, value, text in (("F_cy", m.fcy, N_("mez kluzu v tlaku")), ("F_ty", m.fty, N_("mez kluzu v tahu")),
                              ("F_tu", m.ftu, N_("pevnost v tahu")), ("F_su", m.fsu, N_("pevnost ve smyku"))):
        sheet.given(name, value, "MPa", text, m.source)
    x, bend, y, s = (v / plate.t if plate.flow else v for v in loads)
    worst = max((x + bend, x - bend), key=lambda v: v * v + y * y - v * y)
    sheet.given("t", plate.t, "mm", N_("tloušťka plechu"))
    sheet.numeric("s_x", worst, "MPa", N_("největší normálové napětí ve směru x, tlak kladně"))
    sheet.given("s_y", y, "MPa", N_("normálové napětí ve směru y, tlak kladně"))
    sheet.given("tau", abs(s), "MPa", N_("smykové napětí"))
    limit = project.to_ultimate / project.safety
    sheet.given("j_l", limit, "", N_("provozní zatížení jako násobek zadaného"))
    sheet.given("j_u", project.to_ultimate, "", N_("početní zatížení jako násobek zadaného"))
    sheet.calc("s_v", "sqrt(s_x**2 + s_y**2 - s_x*s_y + 3*tau**2)", "MPa", N_("srovnávací napětí"), N_("von Mises"))
    rf = [sheet.calc("RF_y", "min(F_cy, F_ty)/(j_l*s_v)", "", N_("kluz při provozním zatížení"))]
    push, pull = max(worst, x - bend, x + bend, y), -min(worst, x - bend, x + bend, y)
    if push > 0:
        sheet.numeric("s_c", push, "MPa", N_("největší tlak"))
        rf.append(sheet.calc("RF_c", "F_cy/(j_u*s_c)", "", N_("tlak při početním zatížení")))
    if pull > 0:
        sheet.numeric("s_t", pull, "MPa", N_("největší tah"))
        rf.append(sheet.calc("RF_t", "F_tu/(j_u*s_t)", "", N_("tah při početním zatížení")))
    if s:
        rf.append(sheet.calc("RF_s", "F_su/(j_u*tau)", "", N_("smyk při početním zatížení")))
    return judged("strength", STRENGTH, ULTIMATE, min(rf), project.required, sheet)


def onset_check(project: Project, part, sheet: Sheet, x: float, shape: object, trouble: Note | None, title: Note = TITLE) -> Check:
    """Porovná násobek při vyboulení se zatížením, které inženýr zvolil."""
    level = project.level(part)
    if trouble:
        return unjudged("onset", title, ONSET, trouble, BEYOND, sheet, shape)
    if level is None:
        return unjudged("onset", title, ONSET, N_("Zvolte, do jakého zatížení se díl nesmí boulit. Vyboulí se při {x} násobku zadaného "
                                                  "zatížení.", x="∞" if math.isinf(x) else f"{math.floor(x * 100) / 100:.2f}"),
                        sheet=sheet, picture=shape)
    if math.isinf(x):
        sheet.note(N_("Toto zatížení desku nevyboulí."))
        return judged("onset", title, ONSET, math.inf, project.required, sheet)
    sheet.head(N_("Posouzení"))
    sheet.given("j_o", level, "", N_("zatížení, do kterého se díl nesmí boulit, jako násobek zadaného"), part.reason)
    rf = sheet.calc("RF", "x_cr/j_o", "", N_("rezerva do počátku boulení"))
    return judged("onset", title, ONSET, rf, project.required, sheet, shape)


def after_buckling(project: Project, x: float, reason: Note) -> list[Check]:
    """Kontrola, která chybí, když se díl vyboulí dřív než při početním zatížení."""
    if x >= project.to_ultimate * project.required:
        return []
    return [unjudged("post", N_("Únosnost po vyboulení"), ULTIMATE, reason)]


def check(plate: Plate, loads: tuple[float, ...], project: Project) -> list[Check]:
    sheet = Sheet()
    x, shape, trouble = onset(sheet, plate, loads)
    return [onset_check(project, plate, sheet, x, shape, trouble), strength(plate, loads, project),
            *after_buckling(project, x, N_("Deska se vyboulí dřív než při početním zatížení a její únosnost po vyboulení program zatím "
                                           "neposuzuje."))]
