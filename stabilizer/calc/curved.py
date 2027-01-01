"""Pružné boulení válcově zakřivené desky podle Donnellovy rovnice, kloubové okraje.

Osa x je podél povrchových přímek, šířka b se měří po oblouku. Z = b²/(R·t)·√(1 − ν²).
Přetlak na vydutou stranu desku po obvodu napíná: ``pull`` je toto napětí dělené vztažným napětím F_E.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from scipy.linalg import eigh
from scipy.optimize import minimize_scalar

from .ritz import SETTLED, Buckling, Shape

PRESSED = 5.0                                  # násobek vnějšího tlaku, do kterého se přínos přetlaku započítává
GAIN = ((0.015, 0.0228), (0.02, 0.0285), (0.03, 0.040), (0.05, 0.0575), (0.08, 0.081), (0.1, 0.091), (0.2, 0.133), (0.3, 0.157),
        (0.6, 0.197), (1.0, 0.217), (2.0, 0.241), (3.0, 0.248))      # NASA SP-8007, obr. 4-5: p/E·(R/t)², Δγ
ROUND = 1500                                   # R/t, do kterého platí redukce na nepřesnost tvaru


def knockdown(slender: float) -> float:
    """Kolik z přínosu zakřivení zbude v tlaku na skutečném, ne dokonale přesném plechu; ``slender`` = R/t."""
    return 1 - 0.901 * (1 - math.exp(-math.sqrt(slender) / 16))


def relief(load: float) -> float:
    """Δγ: o kolik přetlak zmenší vliv nepřesnosti tvaru; ``load`` = p/E·(R/t)². Pod rozsahem křivky úměrně k nule, opatrněji než křivka."""
    if load < GAIN[0][0]:
        return GAIN[0][1] * max(load, 0.0) / GAIN[0][0]
    at, gain = np.log(GAIN).T
    return float(np.exp(np.interp(math.log(load), at, gain)))


def pressed(ratio: float, z: float, pull: float = 0.0) -> tuple[float, int, int]:
    """Nejnižší součinitel v čistém tlaku podél přímek a jeho půlvlny podél a po oblouku. Členy řady se tu neváží, stačí je projít."""
    top = math.sqrt(2 * math.sqrt(3) * z) / math.pi + pull ** 0.25      # osově souměrné vlny; mnohem kratší už k jen zvyšují
    m = np.arange(1, math.ceil(ratio * (4 * top + 8)) + 2)
    q = np.arange(1, math.ceil(2 * top + 8) + 1)
    x = (m / ratio) ** 2
    plate = np.add.outer(x, q ** 2.0) ** 2
    k = (plate + 12 * z * z / math.pi ** 4 * (x ** 2)[:, None] / plate + pull * q ** 2) / x[:, None]
    i, j = np.unravel_index(int(k.argmin()), k.shape)
    return float(k[i, j]), int(m[i]), int(q[j])


def wave(ratio: float, z: float, pull: float = 0.0) -> Shape:
    """Tvar vyboulení v čistém tlaku."""
    _, m, q = pressed(ratio, z, pull)
    x = np.linspace(0, math.pi, max(61, min(int(60 * ratio) + 1, 361), min(8 * m + 1, 1601)))
    y = np.linspace(0, math.pi, max(61, 8 * q + 1))
    w = np.outer(np.sin(q * y), np.sin(m * x))
    return Shape(w / w.flat[np.abs(w).argmax()], ratio)


def outside(z: float) -> tuple[float, float]:
    """Nejnižší součinitel válce pod vnějším tlakem a poměr jeho délky k půlvlně po obvodu; Z s délkou válce."""
    def k(log: float) -> float:
        wave = math.exp(2 * log)
        return (1 + wave) ** 2 / wave + 12 * z * z / (math.pi ** 4 * wave * (1 + wave) ** 2)
    near = min(np.linspace(-4, 8, 601), key=k)
    found = minimize_scalar(k, bounds=(near - 0.05, near + 0.05), method="bounded", options={"xatol": 1e-9})
    return float(found.fun), math.exp(found.x)


def _solve(ratio: float, z: float, kc: float, ks: float, pull: float, m: int, n: int, shape: bool) -> tuple[float, np.ndarray | None]:
    i, j = (v.ravel() for v in np.meshgrid(np.arange(1, m + 1), np.arange(1, n + 1), indexing="ij"))
    best, where = 0.0, None
    for odd in (0, 1):                         # smyk váže jen členy se stejnou paritou součtu
        pick = (i + j) % 2 == odd
        p, q, x = i[pick], j[pick], i[pick] / ratio
        plate = (x ** 2 + q ** 2) ** 2
        size = np.sqrt(plate + 12 * z * z / math.pi ** 4 * x ** 4 / plate + pull * q ** 2)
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
def buckling(ratio: float, z: float, kc: float = 0.0, ks: float = 0.0, shape: bool = False, pull: float = 0.0) -> Buckling:
    """Násobek zadaných k (tlak podél přímek, smyk). Kladný smyk táhne úhlopříčku z rohu (0, 0)."""
    m, n = min(6 + math.ceil(3 * ratio), 60), min(max(8, math.ceil(6 / ratio)), 40)
    before = math.inf
    while True:
        now, _ = _solve(ratio, z, kc, ks, pull, m, n, False)
        change = abs(before / now - 1) if math.isfinite(before) else math.inf
        if change < SETTLED or m * n > 1400:
            break
        before, m, n = now, m + max(4, m // 3), n + 3
    picture = _solve(ratio, z, kc, ks, pull, m, n, True)[1] if shape else None
    return Buckling(now, (m, n), change, None if picture is None else Shape(picture, ratio))
