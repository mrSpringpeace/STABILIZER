"""Neúplný diagonální tah: plech po vyboulení smykem mezi výztuhami. Metoda a grafy NACA TN 2661 (Kuhn, Peterson, Levin, 1952)."""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq

from ..i18n import N_, Note
from ..model.material import Material
from .sheet import Sheet

KSI = 6.894757293168
NACA = "NACA TN 2661"
RATIO = (0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)                    # obr. 12(b), tloušťka paty k tloušťce plechu
BOTH = (0.0, 0.25, 0.5, 0.75, 1.0, 1.2, 1.34, 1.43, 1.49, 1.57, 1.62)
ONE = (0.0, 0.085, 0.225, 0.45, 0.7, 0.95, 1.125, 1.19, 1.24, 1.29, 1.31)
FLEX = (0.0, 1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0, 3.25, 3.5, 3.75, 4.0)    # obr. 18, poddajnost pásnic ωd
C2 = (0.0, 0.0, 0.01, 0.025, 0.048, 0.08, 0.125, 0.195, 0.3, 0.42, 0.565, 0.7, 0.84, 0.97)
C3 = (1.0, 1.0, 1.0, 0.99, 0.975, 0.96, 0.94, 0.92, 0.89, 0.86, 0.83, 0.8, 0.765, 0.725)
SPLIT = ((0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.0), (0.0, 0.78, 0.83, 0.87, 0.9, 0.93, 0.95, 0.97, 0.985, 1.0))   # obr. 21
LEVEL = (0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)      # obr. 19, k
ALLOWED = {"2024": (62.0, (27.5, 26.65, 25.7, 24.95, 24.35, 23.8, 23.4, 23.05, 22.8, 22.4, 22.1, 21.95, 21.8, 21.65, 21.55)),
           "7075": (72.0, (34.8, 33.45, 32.3, 31.25, 30.4, 29.7, 29.1, 28.65, 28.3, 27.9, 27.75, 27.65, 27.55, 27.5, 27.45))}
CRIPPLING = {"2024": (26.0, 21.0), "7075": (32.5, 26.0)}                               # rov. 36 a 37, výztuhy z jedné a z obou stran
NEED = N_("Požadavek na tah nezávisí na zatížení, vyplývá z vln vybouleného plechu. Splněný RF neomezuje, při nesplněném se plech "
          "nesmí vyboulit.")
NO_ALLOY = N_("Zkoušky s diagonálním tahem jsou jen pro slitiny 2024-T3 a 7075-T6.")


def family(m: Material) -> str:
    """Slitina ze zkoušek; prázdné = žádná. Stavy T351 a T3511 jsou T3 po vyrovnání tahem, T42 a T62 zkoušky nepokrývají."""
    found = re.match(r"(2024-T3|7075-T6)(?:511?)?(?!\d)", m.name)
    return found[1][:4] if found else ""


def constant(m: Material, skin: Material, double: bool) -> float:
    """Konstanta pro zborcení výztuhy [ksi]; zkoušky mají plech i výztuhu ze stejné slitiny, jinak se bere nižší."""
    return min(CRIPPLING[family(x)][double] for x in (m, skin))


def constant_steps(sheet: Sheet, m: Material, skin: Material, double: bool) -> None:
    sheet.given("C", constant(m, skin, double) * KSI, "MPa", N_("konstanta ze zkoušek, dolní okraj rozptylu"),
                N_("NACA TN 2661, rov. 36 a 37"))
    if family(m) != family(skin):
        sheet.note(N_("Zkoušky měly plech i výztuhu ze stejné slitiny. Tady se liší, proto platí nižší z obou konstant."))


def factor(ratio: float, curve: float = 0.0) -> float:
    """Podíl smyku přenášený diagonálním tahem, ``ratio`` je zatížení k zatížení při vyboulení, ``curve`` přídavek zakřivení (rov. 50)."""
    return math.tanh((0.5 + curve) * math.log10(ratio)) if ratio > 1 else 0.0


@dataclass(frozen=True)
class Field:
    """Vyboulené pole: ``across`` a ``along`` jsou poměry plochy výztuhy a pásnice k ploše plechu, který k nim patří."""
    e: float                                   # plech
    nu: float
    ea: float                                  # výztuha napříč (svislá) a podélná
    el: float
    across: float
    along: float
    bow: float = 0.0                           # zkrácení oblouku na tětivu, (h/R)²/24

    def tangent(self, k: float, across: float = 1.0, along: float = 1.0, tau: float = 1.0, push: float = 0.0) -> float:
        """tg α z rovnosti přetvoření, rov. 30 a 44; ``along`` zmenšuje spolupůsobící plech u podélné výztuhy při tlaku.

        U rovného plechu na smykovém napětí ``tau`` nezáleží, zakřivený se s rostoucím napětím narovnává a úhel roste. ``push`` je
        tlak v podélné výztuze od osové síly, její zkrácení úhel zvětšuje (kap. 11).
        """
        if k <= 0:
            return 1.0

        def miss(tan: float) -> float:
            double = 2 * tan / (1 + tan * tan)                 # sin 2α
            sheet = (2 * k / double + (1 - k) * (1 + self.nu) * double) / self.e
            upright = -k * tan / (self.across + 0.5 * (1 - k) * across) / self.ea
            flange = -(k / tan / (self.along + 0.5 * (1 - k) * along) + push / tau) / self.el
            return tan * tan - (sheet - flange) / (sheet - upright + self.bow / tau)
        high = 20.0
        while miss(high) <= 0:                                 # velký tlak s malým smykem: vlny skoro kolmo k výztuze
            high *= 4
        return float(brentq(miss, 1e-4 if self.bow or push else 0.05, high, xtol=1e-10))


def peak(ratio: float, k: float) -> float:
    """Největší k průměrnému napětí ve výztuze, obr. 15; ``ratio`` je rozteč výztuh k jejich délce."""
    return 1 + (1 - k) * max(0.78 - 0.65 * ratio, 0.0)


def allowed(m: Material, k: float) -> float:
    """Dovolené smykové napětí stojiny [MPa] pro napětí s opravou na úhel."""
    top, curve = ALLOWED[family(m)]
    return float(np.interp(k, LEVEL, curve)) * m.ftu / top


def forced(m: Material, k: float, ratio: float, double: bool, skin: Material | None = None) -> float:
    """Dovolené napětí výztuhy proti vynucenému zborcení paty od vln plechu; ``ratio`` je tloušťka paty k tloušťce plechu."""
    elastic = constant(m, skin or m, double) * KSI * k ** (2 / 3) * ratio ** (1 / 3)
    fcy = m.core if m.clad else m.fcy
    if elastic <= 0:
        return 0.0
    return float(brentq(lambda f: f * (1 + 0.002 * m.e / fcy * (f / fcy) ** (m.n - 1)) - elastic, 0.0, elastic * (1 + 1e-12)))


def reach(used: Callable[[float], float]) -> float:
    """Násobek početního zatížení, při kterém využití ``used`` dosáhne jedné."""
    high = 1.0
    while used(high) < 1:
        high *= 2
        if high > 1e6:
            return math.inf
    return float(brentq(lambda x: min(used(x), 2.0) - 1, 0.0, high, xtol=1e-12, rtol=1e-12))


def general(size: float) -> float:
    """Smykové napětí při ztrátě stability celého vyztuženého válce [MPa], obr. 34; ``size`` je bezrozměrný parametr zkoušek.

    Obrázek má dvě přímky, které se v části rozsahu překrývají. Bere se nižší a nad koncem grafu poslední hodnota.
    """
    low, high, end = 3.9e-4, 7.8e-4, 20.0
    value = min(0.7 + 2.755e4 * size, 9.0) if size < low else min(9.0 + (end - 9.0) * (size - low) / (high - low), end)
    return value * KSI


def factor_steps(sheet: Sheet, ratio: str, source: Note | str = N_("NACA TN 2661, rov. 27"), curve: str = "") -> float:
    """Zapíše poměr zatížení k vyboulení a součinitel diagonálního tahu při početním zatížení."""
    sheet.calc("r", ratio, "", N_("početní zatížení k zatížení při vyboulení"))
    if sheet.values["r"] > 5:
        sheet.note(N_("Při opakovaném zatížení doporučuje Niu poměr nejvýš 5 kvůli únavě."), N_("Niu, str. 487"))
    rise = f"(0.5 + {curve})" if curve else "0.5"
    return sheet.calc("k", f"tanh({rise}*log10(max(r, 1)))", "", N_("součinitel diagonálního tahu, 0 smyk, 1 čistý tah"), source)


def at_limit(sheet: Sheet, x: float, k: float, rows: list[tuple[str, float, str, Note]]) -> None:
    """Stav na mezi únosnosti: napětí neroste úměrně zatížení, proto RF není prostý podíl."""
    sheet.head(N_("Na mezi únosnosti"))
    sheet.note(N_("Napětí ani dovolené hodnoty nejsou úměrné zatížení, RF se proto hledá opakovaným výpočtem."))
    sheet.numeric("k_x", k, "", N_("součinitel diagonálního tahu při {x:.4g} násobku početního zatížení", x=x))
    for name, value, unit, text in rows:
        sheet.numeric(name, value, unit, text)
