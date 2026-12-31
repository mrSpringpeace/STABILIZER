"""Pružné boulení rovné obdélníkové desky Ritzovou metodou.

Průhyb je součet součinů Legendreových polynomů násobených členem, který splní podepření okraje. Napětí se vztahují
ke k: N_kr = k·π²·D/b². Málo členů dává vyšší k, než je skutečné, proto se počet členů zvyšuje, dokud se k neustálí.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from numpy.polynomial import legendre
from scipy.linalg import eigh

POWER = {"F": 0, "S": 1, "E": 1, "C": 2}       # volný, kloub, kloub s výztuhou, vetknutí
SETTLED = 1e-3
MOST = 60


@dataclass(frozen=True)
class Held:
    """Výztuhy v okrajích „E“, bezrozměrně. Výztuha se kroutí s okrajem desky a vlastní tlak ji v kroucení zeslabuje."""
    gx: float = 0.0                            # GJ/(D·b) výztuh rovnoběžných s x
    ix: float = 0.0                            # Ip/(t·b³)
    gy: float = 0.0                            # totéž pro výztuhy rovnoběžné s y
    iy: float = 0.0


@dataclass(frozen=True)
class Shape:
    """Tvar vyboulení na síti 0–1 × 0–1, největší výchylka 1."""
    w: np.ndarray                              # [y, x]
    ratio: float                               # a/b


@dataclass(frozen=True)
class Buckling:
    factor: float                              # násobek zadaných k-napětí; inf, když zatížení deskou nehne
    terms: tuple[int, int]
    change: float                              # poměrná změna při posledním zvýšení počtu členů
    shape: Shape | None = None


@lru_cache(maxsize=512)
def _basis(n: int, low: str, high: str, points: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Funkce a dvě derivace v Gaussových bodech na 0–1: [derivace, funkce, bod], body, váhy."""
    x, w = legendre.leggauss(points)
    return _values(n, low, high, x), (x + 1) / 2, w / 2


def _values(n: int, low: str, high: str, x: np.ndarray) -> np.ndarray:
    p, q = POWER[low], POWER[high]
    u, v = (1 + x) / 2, (1 - x) / 2
    f = [u ** p * v ** q]
    f.append(p * u ** max(p - 1, 0) * v ** q - q * u ** p * v ** max(q - 1, 0))
    f.append(p * (p - 1) * u ** max(p - 2, 0) * v ** q - 2 * p * q * u ** max(p - 1, 0) * v ** max(q - 1, 0)
             + q * (q - 1) * u ** p * v ** max(q - 2, 0))
    unit = np.eye(n)
    g = [legendre.legval(x, unit)]
    for d in (1, 2):
        g.append(legendre.legval(x, legendre.legder(unit, d)) * 2.0 ** d if n > d else np.zeros((n, x.size)))
    out = np.array([f[0] * g[0], f[1] * g[0] + f[0] * g[1], f[2] * g[0] + 2 * f[1] * g[1] + f[0] * g[2]])
    size = 1 / (1.0 + np.arange(n)) ** 2       # vyrovná velikost druhých derivací
    return out * size[None, :, None]


def solve(ratio: float, edges: str, kx: float = 0.0, kb: float = 0.0, ky: float = 0.0, ks: float = 0.0, nu: float = 0.33,
          terms: tuple[int, int] = (12, 12), shape: bool = False, held: Held | None = None) -> tuple[float, Shape | None]:
    """Nejmenší kladný násobek zatížení pro daný počet členů.

    ``edges``: okraje x = 0, x = a, y = 0, y = b písmeny F, S, E, C. ``kx``, ``ky`` tlak, ``kb`` ohyb v rovině (tlak u y = b),
    ``ks`` smyk.
    """
    m, n = terms
    points = max(m, n) + 4
    a, _, wa = _basis(m, edges[0], edges[1], points)
    b, y, wb = _basis(n, edges[2], edges[3], points)

    def ia(i: int, j: int) -> np.ndarray:
        return (a[i] * wa) @ a[j].T

    def ib(i: int, j: int, w: np.ndarray | float = 1.0) -> np.ndarray:
        return (b[i] * wb * w) @ b[j].T
    r = ratio
    twist = np.kron(ia(2, 0), ib(0, 2))
    stiff = (np.kron(ia(2, 2), ib(0, 0)) / r ** 4 + np.kron(ia(0, 0), ib(2, 2)) + nu / r ** 2 * (twist + twist.T)
             + 2 * (1 - nu) / r ** 2 * np.kron(ia(1, 1), ib(1, 1)))
    load = np.kron(ia(1, 1), ib(0, 0, kx + kb * (2 * y - 1))) / r ** 2 + ky * np.kron(ia(0, 0), ib(1, 1))
    if ks:
        shear = np.kron(ia(1, 0), ib(0, 1))
        load = load - ks / r * (shear + shear.T)     # kladný smyk táhne úhlopříčku z rohu (0, 0)
    if held:                                         # ½·∫(GJ − σ·Ip)·w,xy² podél okraje; tah výztuhu nezpevňuje
        for i, end in enumerate((-1.0, 1.0)):
            if edges[2 + i] == "E":
                slope = _values(n, edges[2], edges[3], np.array([end]))[1]
                along = np.kron(ia(1, 1), slope @ slope.T) / r ** 2
                stiff, load = stiff + held.gx * along, load + held.ix * max(kx + kb * end, 0.0) * along
            if edges[i] == "E":
                slope = _values(m, edges[0], edges[1], np.array([end]))[1]
                along = np.kron(slope @ slope.T, ib(1, 1)) / r ** 3
                stiff, load = stiff + held.gy * along, load + held.iy * max(ky, 0.0) * along
    size = np.sqrt(np.diag(stiff))
    stiff, load = stiff / np.outer(size, size), load / np.outer(size, size)
    last = m * n - 1
    if shape:
        value, vector = eigh(load, stiff, subset_by_index=[last, last])
        value = float(value[0])
    else:
        value, vector = float(eigh(load, stiff, eigvals_only=True, subset_by_index=[last, last])[0]), None
    if value <= 1e-12:
        return math.inf, None
    if vector is None:
        return 1 / value / math.pi ** 2, None
    grid = np.linspace(-1, 1, 61)
    fine = np.linspace(-1, 1, max(61, min(int(60 * ratio) + 1, 361)))
    c = (vector[:, 0] / size).reshape(m, n)
    w = (_values(m, edges[0], edges[1], fine)[0].T @ c @ _values(n, edges[2], edges[3], grid)[0]).T
    return 1 / value / math.pi ** 2, Shape(w / w.flat[np.abs(w).argmax()], ratio)


def buckling(ratio: float, edges: str, kx: float = 0.0, kb: float = 0.0, ky: float = 0.0, ks: float = 0.0, nu: float = 0.33,
             shape: bool = False, held: Held | None = None) -> Buckling:
    """Jako :func:`solve`, ale členy přidává, dokud se výsledek neustálí."""
    loads = dict(kx=kx, kb=kb, ky=ky, ks=ks, nu=nu, held=held)
    m, n = (min(8 + math.ceil(2.5 * max(r - 1, 0)), MOST - 8) for r in (ratio, 1 / ratio))
    before, _ = solve(ratio, edges, **loads, terms=(m, n))
    while True:
        m, n = m + (4 if ratio >= 0.5 else 2), n + (4 if ratio <= 2 else 2)
        now, _ = solve(ratio, edges, **loads, terms=(m, n))
        if math.isinf(now):
            return Buckling(math.inf, (m, n), 0.0)
        change = abs(before / now - 1)
        if change < SETTLED or max(m, n) >= MOST:
            break
        before = now
    picture = solve(ratio, edges, **loads, terms=(m, n), shape=True)[1] if shape else None
    return Buckling(now, (m, n), change, picture)


def twisting(edges: str, held: Held, kx: float = 0.0, kb: float = 0.0, ky: float = 0.0, ks: float = 0.0) -> float:
    """Násobek zatížení, při kterém se první výztuha zkroutí vlastním tlakem: σ = GJ/Ip, bez tuhosti v deplanaci."""
    push = [(held.gx, held.ix * max(kx + kb * end, 0.0)) for e, end in zip(edges[2:], (-1, 1), strict=True) if e == "E"]
    push += [(held.gy, held.iy * max(ky, 0.0)) for e in edges[:2] if e == "E"]
    return min((g / i / math.pi ** 2 for g, i in push if i > 0), default=math.inf)


def supported(edges: str) -> bool:
    """Deska bez dost podepřených okrajů by se pohybovala jako celek."""
    held = [e != "F" for e in edges]
    return "C" in edges or (held[0] and held[1]) or (held[2] and held[3]) or (any(held[:2]) and any(held[2:]))


@dataclass(frozen=True)
class Strip:
    k: float                                   # k největšího tlakového napětí na stěně
    wave: float                                # délka půlvlny dělená šířkou, inf pro nekonečnou
    w: np.ndarray                              # průhyb přes šířku na 31 bodech


def _strip(r: float, low: float, high: float, edges: str, nu: float) -> tuple[float, np.ndarray]:
    """Pás s jednou půlvlnou sinus délky r·b; napětí od ``low`` do ``high`` přes šířku, největší tlak 1."""
    b, y, w = _basis(10, edges[0], edges[1], 16)

    def ib(i: int, j: int, s: np.ndarray | float = 1.0) -> np.ndarray:
        return (b[i] * w * s) @ b[j].T
    q = (math.pi / r) ** 2
    bend = ib(2, 0)
    stiff = q ** 2 * ib(0, 0) + ib(2, 2) - nu * q * (bend + bend.T) + 2 * (1 - nu) * q * ib(1, 1)
    value, vector = eigh(q * ib(0, 0, low + (high - low) * y), stiff, subset_by_index=[9, 9])
    shape = vector[:, 0] @ _values(10, edges[0], edges[1], np.linspace(-1, 1, 31))[0]
    return (1 / float(value[0]) / math.pi ** 2 if value[0] > 1e-12 else math.inf), shape / shape[np.abs(shape).argmax()]


@lru_cache(maxsize=4096)
def strip(low: float, high: float, edges: str, length: float = math.inf, nu: float = 0.33) -> Strip:
    """Stěna profilu délky ``length`` šířek: nejnižší k přes všechny celé počty půlvln."""
    grid = np.geomspace(0.25, 60, 40)
    found = [_strip(r, low, high, edges, nu)[0] for r in grid]
    best = int(np.argmin(found))
    if math.isinf(length):
        if best == len(grid) - 1:              # volný okraj: nejníž je nekonečná vlna
            return Strip(_strip(1000.0, low, high, edges, nu)[0], math.inf, _strip(1000.0, low, high, edges, nu)[1])
        tight = np.geomspace(grid[max(best - 1, 0)], grid[best + 1], 25)
        r = float(min(tight, key=lambda r: _strip(r, low, high, edges, nu)[0]))
    else:
        count = length / grid[best]
        waves = {max(1, math.floor(count) + d) for d in range(-2, 4)}
        r = min((length / m for m in waves), key=lambda r: _strip(r, low, high, edges, nu)[0])
    return Strip(_strip(r, low, high, edges, nu)[0], r, _strip(r, low, high, edges, nu)[1])
