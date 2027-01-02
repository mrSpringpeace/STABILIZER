"""Plastická redukce napětí při boulení podle Niua, rov. 11.2.7 a 11.2.8 (str. 456)."""
from __future__ import annotations

import math

from scipy.optimize import brentq

from ..i18n import N_, Note
from ..model.material import DEFAULT_N, Material
from .sheet import Sheet

ETA_C = N_("Niu, rov. 11.2.7, str. 456")
ETA_S = N_("Niu, rov. 11.2.8, str. 456")
FSY = 0.55                                     # Fsy = 0,55 Fcy


def eta(stress: float, modulus: float, fy: float, n: float) -> float:
    try:
        return (1 + 0.002 * modulus * n / fy * (max(stress, 0.0) / fy) ** (n - 1)) ** -0.5
    except OverflowError:                      # napětí mnohonásobně nad mezí kluzu
        return math.exp(-0.5 * (math.log(0.002 * modulus * n / fy) + (n - 1) * math.log(stress / fy)))


def reduced(elastic: float, modulus: float, fy: float, n: float) -> float:
    """Napětí F, pro které F = η(F)·F_el."""
    if elastic <= 0:
        return elastic
    return float(brentq(lambda f: f - eta(f, modulus, fy, n) * elastic, 0.0, elastic, xtol=1e-9 * elastic, rtol=1e-12))


def compression(sheet: Sheet, name: str, elastic: str, fcy: str = "F_cy", e: str = "E") -> float:
    """Zapíše iteraci do listu a vrátí skutečné kritické napětí v tlaku nebo ohybu."""
    v = sheet.values
    f = sheet.numeric(name, reduced(v[elastic], v[e], v[fcy], v["n"]), "MPa",
                      N_("skutečné napětí, řešení rovnice F = η · F_el"), ETA_C)
    tail = name.partition("_")[2]
    sheet.calc(f"eta_{tail}", f"(1 + 0.002*{e}*n/{fcy}*({name}/{fcy})**(n - 1))**(-1/2)", "",
               N_("plastická redukce při tomto napětí"), ETA_C)
    return f


def shear(sheet: Sheet, name: str, elastic: str) -> float:
    v = sheet.values
    if "F_sy" not in v:
        sheet.calc("G", "E/(2*(1 + nu))", "MPa", N_("modul ve smyku"), ETA_S)
        sheet.calc("F_sy", "0.55*F_cy", "MPa", N_("mez kluzu ve smyku"), ETA_S)
    f = sheet.numeric(name, reduced(v[elastic], v["G"], v["F_sy"], v["n"]), "MPa",
                      N_("skutečné napětí, řešení rovnice F = η · F_el"), ETA_S)
    tail = name.partition("_")[2]
    sheet.calc(f"eta_{tail}", f"(1 + 0.002*G*n/F_sy*({name}/F_sy)**(n - 1))**(-1/2)", "", N_("plastická redukce při tomto napětí"), ETA_S)
    return f


def cladding(clad: str, t: float) -> float:
    """Redukce tloušťky plátovaného plechu, Niu, obr. 11.2.6 (str. 458)."""
    return {"": 1.0, "1230": 0.9 if t < 0.064 * 25.4 else 0.95, "7072": 0.92, "6053": 0.8 if t < 0.04 * 25.4 else 0.9}[clad]


def core(m: Material, walls: tuple[float, ...]) -> float:
    """Nejmenší podíl jádra na tloušťce stěn; plátování se při vybočení poddá a prut neztužuje."""
    return min(cladding(m.clad, t) for t in walls) if m.clad else 1.0


def member_steps(sheet: Sheet, m: Material, walls: tuple[float, ...], text: Note, name: str = "E") -> float:
    """Modul pružnosti prutu; u plátovaného plechu zmenšený na jádro, jmenovitý zůstane jako ``E_0``."""
    if not m.clad:
        return sheet.given(name, m.e, "MPa", text, m.source)
    sheet.given("E_0", m.e, "MPa", text, m.source)
    sheet.given("lam_v", core(m, walls), "", N_("podíl jádra na tloušťce, plátování výztuhu ani prut při vybočení neztužuje"),
                N_("Niu, obr. 11.2.6, str. 458"))
    return sheet.calc(name, "lam_v*E_0", "MPa", N_("modul pružnosti jen s jádrem, vztažený na celou tloušťku"))


def material_steps(sheet: Sheet, m: Material, buckling: bool = True) -> None:
    """Hodnoty materiálu do listu; pro boulení se u plátovaného plechu bere pevnost jádra."""
    sheet.given("E", m.e, "MPa", N_("modul pružnosti z tahu"), m.source)
    sheet.given("nu", m.nu, "", N_("Poissonovo číslo"), m.source)
    core = buckling and bool(m.clad)
    sheet.given("F_cy", m.core if core else m.fcy, "MPa",
                N_("mez kluzu v tlaku, jádro plátovaného plechu") if core else N_("mez kluzu v tlaku"), m.source)
    unknown = N_("křivka není k dispozici, n = 20 podle Niua, str. 457") if m.n == DEFAULT_N else N_("zadal uživatel")
    sheet.given("n", m.n, "", N_("exponent křivky, typická hodnota"), m.n_source or unknown)
