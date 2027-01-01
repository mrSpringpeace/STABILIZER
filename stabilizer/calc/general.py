"""Boulení celého panelu mezi žebry: široká ortotropní deska, kloubově podepřená na žebrech.

Výztuhy běží od žebra k žebru, šířka panelu je proti jejich délce velká. D1 je ohybová tuhost podél výztuh, D2 napříč (jen potah)
a D3 tuhost v kroucení, vše na jednotku šířky. U válcového panelu s výztuhami podél povrchových přímek přidá tuhost napínání
potahu při změně poloměru (Donnellova rovnice ortotropní skořepiny, výztuhy rozprostřené, jejich výstřednost zanedbaná).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.linalg import eigh
from scipy.optimize import minimize_scalar

TERMS = 14


@dataclass(frozen=True)
class Shell:
    """Zakřivení ``curve`` = 1/R a poddajnosti stěny v její rovině: podél výztuh, napříč a smíšená 1/Gt − 2ν/Et."""
    curve: float
    along: float
    around: float
    mixed: float

    def stiffness(self, m: np.ndarray, k: float, length: float) -> np.ndarray:
        """Přídavek k ohybové tuhosti v jednotkách, kde délka výztuh je π."""
        give = self.around * m ** 4 + self.mixed * m ** 2 * k ** 2 + self.along * k ** 4
        return self.curve ** 2 * m ** 4 / give * (length / math.pi) ** 4


def _lowest(k: float, d1: float, d2: float, d3: float, push: float, shear: float, extra: np.ndarray | float = 0.0) -> float:
    """Nejmenší kladný násobek zatížení pro vlnové číslo ``k`` napříč výztuhami, délka výztuh je π."""
    m = np.arange(1, TERMS + 1, dtype=float)
    stiff = np.diag(d1 * m ** 4 + 2 * d3 * m ** 2 * k ** 2 + d2 * k ** 4 + extra).astype(complex)
    load = np.diag(push * m ** 2).astype(complex)
    for i in range(TERMS):
        for j in range(TERMS):
            if (i + j) % 2:
                load[i, j] = -8j * shear * k * m[i] * m[j] / (math.pi * (m[i] ** 2 - m[j] ** 2))
    top = float(eigh(load, stiff, eigvals_only=True)[-1])
    return 1 / top if top > 0 else math.inf


def buckling(d1: float, d2: float, d3: float, length: float, push: float, shear: float,
             shell: Shell | None = None) -> float:
    """Násobek zadaných toků ``push`` (tlak podél výztuh) a ``shear`` při vyboulení celého panelu."""
    size = d1                                                 # bezrozměrně, ať je úloha dobře podmíněná
    wave, terms = (d1 / d2) ** 0.25, np.arange(1, TERMS + 1, dtype=float)

    def miss(g: float) -> float:
        k = math.exp(g) * wave
        return _lowest(k, 1.0, d2 / size, d3 / size, push, shear, shell.stiffness(terms, k, length) / size if shell else 0.0)
    grid = np.linspace(-6, 1.5, 61)
    values = [miss(g) for g in grid]
    at = int(np.argmin(values))
    low, high = grid[max(at - 1, 0)], grid[min(at + 1, len(grid) - 1)]
    best = minimize_scalar(miss, bounds=(low, high), method="bounded", options={"xatol": 1e-6})
    return min(float(best.fun), min(values)) * size * (math.pi / length) ** 2
