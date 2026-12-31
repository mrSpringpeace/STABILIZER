"""Prut s rovnoměrným příčným zatížením a osovým tlakem, konce pružně vetknuté.

Vetknutí určuje součinitel c od 1 (kloub) do 4 (úplné vetknutí): prut vybočí při P = c·π²·E·I/L².
"""
from __future__ import annotations

import math


def moments(c: float, mu: float) -> tuple[float, float]:
    """Moment uprostřed a v podpoře jako násobek w·L²; mu = P·L²/(E·I). Uprostřed táhne stranu odvrácenou od zatížení."""
    if mu >= c * math.pi ** 2 * (1 - 1e-9):
        return math.inf, math.inf
    u, limit = math.sqrt(max(mu, 0.0)) / 2, math.pi * math.sqrt(c) / 2
    if u < 1e-3:
        turn, sway, slope = 1.0, 1.0, 1.0      # řady tan a sec pro malé u
    else:
        turn, sway, slope = 3 * (math.tan(u) - u) / u ** 3, 2 * (1 / math.cos(u) - 1) / u ** 2, math.tan(u) / u
    if c <= 1:
        return sway / 8, 0.0
    soft = -math.tan(limit) / (2 * limit)      # poddajnost konců E·I/(K·L), při které vyjde právě c
    held = turn / 24 / (soft + slope / 2)
    return sway / 8 - held / math.cos(u), held
