"""Boulení celého panelu mezi žebry: široká ortotropní deska, kloubově podepřená na žebrech.

Výztuhy běží od žebra k žebru, šířka panelu je proti jejich délce velká. D1 je ohybová tuhost podél výztuh, D2 napříč (jen potah)
a D3 tuhost v kroucení, vše na jednotku šířky.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.linalg import eigh
from scipy.optimize import minimize_scalar

TERMS = 14


def _lowest(k: float, d1: float, d2: float, d3: float, push: float, shear: float) -> float:
    """Nejmenší kladný násobek zatížení pro vlnové číslo ``k`` napříč výztuhami, délka výztuh je π."""
    m = np.arange(1, TERMS + 1, dtype=float)
    stiff = np.diag(d1 * m ** 4 + 2 * d3 * m ** 2 * k ** 2 + d2 * k ** 4).astype(complex)
    load = np.diag(push * m ** 2).astype(complex)
    for i in range(TERMS):
        for j in range(TERMS):
            if (i + j) % 2:
                load[i, j] = -8j * shear * k * m[i] * m[j] / (math.pi * (m[i] ** 2 - m[j] ** 2))
    top = float(eigh(load, stiff, eigvals_only=True)[-1])
    return 1 / top if top > 0 else math.inf


def buckling(d1: float, d2: float, d3: float, length: float, push: float, shear: float) -> float:
    """Násobek zadaných toků ``push`` (tlak podél výztuh) a ``shear`` při vyboulení celého panelu."""
    size = d1                                                 # bezrozměrně, ať je úloha dobře podmíněná
    wave = (d1 / d2) ** 0.25

    def miss(g: float) -> float:
        return _lowest(math.exp(g) * wave, 1.0, d2 / size, d3 / size, push, shear)
    grid = np.linspace(-6, 1.5, 61)
    values = [miss(g) for g in grid]
    at = int(np.argmin(values))
    low, high = grid[max(at - 1, 0)], grid[min(at + 1, len(grid) - 1)]
    best = minimize_scalar(miss, bounds=(low, high), method="bounded", options={"xatol": 1e-6})
    return min(float(best.fun), min(values)) * size * (math.pi / length) ** 2
