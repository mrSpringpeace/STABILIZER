"""Pružné boulení válcově zakřivené desky podle Donnellovy rovnice, kloubové okraje.

Osa x je podél povrchových přímek, šířka b se měří po oblouku. Z = b²/(R·t)·√(1 − ν²).
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from scipy.linalg import eigh

from .ritz import SETTLED, Buckling, Shape

ROUND = 1500                                   # R/t, do kterého platí redukce na nepřesnost tvaru


def knockdown(slender: float) -> float:
    """Kolik z přínosu zakřivení zbude v tlaku na skutečném, ne dokonale přesném plechu; ``slender`` = R/t."""
    return 1 - 0.901 * (1 - math.exp(-math.sqrt(slender) / 16))


def _solve(ratio: float, z: float, kc: float, ks: float, m: int, n: int, shape: bool) -> tuple[float, np.ndarray | None]:
    i, j = (v.ravel() for v in np.meshgrid(np.arange(1, m + 1), np.arange(1, n + 1), indexing="ij"))
    best, where = 0.0, None
    for odd in (0, 1):                         # smyk váže jen členy se stejnou paritou součtu
        pick = (i + j) % 2 == odd
        p, q, x = i[pick], j[pick], i[pick] / ratio
        plate = (x ** 2 + q ** 2) ** 2
        size = np.sqrt(plate + 12 * z * z / math.pi ** 4 * x ** 4 / plate)
        dp, dq = (np.subtract.outer(v ** 2, v ** 2).astype(float) for v in (p, q))
        near = (p[:, None] + p) % 2 == 0
        dp[near] = dq[near] = np.inf
        both = (p * q).astype(float)
        load = 32 * ks / (math.pi ** 2 * ratio) * np.outer(both, both) / (dp * dq) + np.diag(kc * x ** 2)
        value, vector = eigh(load / np.outer(size, size), subset_by_index=[p.size - 1, p.size - 1])
        if value[0] > best:
            best = float(value[0])
            where = np.zeros((m, n))
            where[p - 1, q - 1] = vector[:, 0] / size
    if best <= 1e-12:
        return math.inf, None
    if not shape:
        return 1 / best, None
    x, y = np.linspace(0, math.pi, max(61, min(int(60 * ratio) + 1, 361))), np.linspace(0, math.pi, 61)
    w = (np.sin(np.outer(x, np.arange(1, m + 1))) @ where @ np.sin(np.outer(np.arange(1, n + 1), y))).T  # type: ignore[operator]
    return 1 / best, w / w.flat[np.abs(w).argmax()]


@lru_cache(maxsize=512)
def buckling(ratio: float, z: float, kc: float = 0.0, ks: float = 0.0, shape: bool = False) -> Buckling:
    """Násobek zadaných k (tlak podél přímek, smyk). Kladný smyk táhne úhlopříčku z rohu (0, 0)."""
    m, n = min(6 + math.ceil(3 * ratio), 60), min(max(8, math.ceil(6 / ratio)), 40)
    before = math.inf
    while True:
        now, _ = _solve(ratio, z, kc, ks, m, n, False)
        change = abs(before / now - 1) if math.isfinite(before) else math.inf
        if change < SETTLED or m * n > 1400:
            break
        before, m, n = now, m + max(4, m // 3), n + 3
    picture = _solve(ratio, z, kc, ks, m, n, True)[1] if shape else None
    return Buckling(now, (m, n), change, None if picture is None else Shape(picture, ratio))
