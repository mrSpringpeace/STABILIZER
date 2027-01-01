"""Boulení celého průřezu metodou konečných pásů: jedna půlvlna sinus po délce, kubický průhyb napříč stěnou.

Konce jsou kloubové s volnou deplanací. Jedním výpočtem vyjde boulení stěn i distorze, kdy se pásnice vychýlí i s lemem.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from scipy.linalg import eigh

from ..model.section import Section

DIV = 4                                        # pásů na jednu stěnu
SAME = 0.8                                     # nad tímto podílem klasického řešení jde o vybočení celého prutu
STILL = 0.3                                    # posun rohu, do kterého jde ještě o boulení stěn
POINTS, WEIGHTS = np.polynomial.legendre.leggauss(6)


@dataclass(frozen=True)
class Mode:
    """Vybočený průřez: lomená čára každé stěny před a po, největší posun 1."""
    wave: float                                # délka půlvlny [mm]
    lines: tuple[tuple[np.ndarray, np.ndarray], ...]    # [bod, (y, z)] a posun


@dataclass(frozen=True)
class Wave:
    length: float
    factor: float
    corner: float                              # největší posun rohu vůči největšímu posunu


def _strip(b: float, t: float, s1: float, s2: float, e: float, nu: float) -> tuple[list[np.ndarray], np.ndarray]:
    """Tuhost jako mnohočlen v μ = π/a (mocniny 0, 1, 2, 4) a matice zatížení při μ². Neznámé u, v, w, θ na obou okrajích."""
    k, load = [np.zeros((8, 8)) for _ in range(4)], np.zeros((8, 8))
    shear, bend, plane = e / 2 / (1 + nu), e * t ** 3 / 12 / (1 - nu ** 2), e / (1 - nu ** 2)
    o = np.outer
    for g, weight in zip((POINTS + 1) / 2, WEIGHTS / 2 * b, strict=True):
        u, v, du, dv, h, h1, h2 = np.zeros((7, 8))
        u[[0, 4]] = v[[1, 5]] = 1 - g, g
        du[[0, 4]] = dv[[1, 5]] = -1 / b, 1 / b
        at = [2, 3, 6, 7]
        h[at] = 1 - 3 * g ** 2 + 2 * g ** 3, b * (g - 2 * g ** 2 + g ** 3), 3 * g ** 2 - 2 * g ** 3, b * (g ** 3 - g ** 2)
        h1[at] = np.array([-6 * g + 6 * g ** 2, b * (1 - 4 * g + 3 * g ** 2), 6 * g - 6 * g ** 2, b * (3 * g ** 2 - 2 * g)]) / b
        h2[at] = np.array([-6 + 12 * g, b * (-4 + 6 * g), 6 - 12 * g, b * (6 * g - 2)]) / b ** 2
        m, d = weight * t, weight * bend
        k[0] += m * (plane * o(du, du) + shear * o(dv, dv)) + d * o(h2, h2)
        k[1] += m * (shear * (o(u, dv) + o(dv, u)) - plane * nu * (o(du, v) + o(v, du)))
        k[2] += m * (plane * o(v, v) + shear * o(u, u)) + d * (2 * (1 - nu) * o(h1, h1) - nu * (o(h2, h) + o(h, h2)))
        k[3] += d * o(h, h)
        load += m * (s1 * (1 - g) + s2 * g) * (o(u, u) + o(v, v) + o(h, h))
    return k, load


class Strips:
    """Průřez s napětím v bodech; matice se sestaví jednou, délka vlny se jen dosazuje."""

    def __init__(self, s: Section, stress: np.ndarray, e: float, nu: float, thin: Callable[[float], float] = lambda t: t,
                 held: tuple[tuple[int, int, float, float], ...] = (), ends: Callable[[float], np.ndarray] | None = None):
        """``ends(a)`` je přídavek tuhosti od uložení konců pro posuny v, w a natočení φ celého průřezu při půlvlně a."""
        self.section, xy, st = s, [tuple(p) for p in s.points], [float(f) for f in stress]
        self.chains: list[list[int]] = []
        self.parts: list[list[float]] = []      # poloha uzlů na stěně; řada nýtů dostane uzel přesně ve svém místě
        pieces = []
        for n, (i, j, t) in enumerate(s.walls):
            inner = {q / DIV for q in range(1, DIV)}
            for wall, start, part, _ in held:
                at = part if s.walls[wall][0] == start else 1 - part
                if wall == n and min(abs(at - q / DIV) for q in range(DIV + 1)) > 1e-6:
                    inner.add(at)
            self.parts.append([0.0, *sorted(inner), 1.0])
            chain = [i]
            for f in self.parts[-1][1:-1]:
                xy.append((xy[i][0] * (1 - f) + xy[j][0] * f, xy[i][1] * (1 - f) + xy[j][1] * f))
                st.append(st[i] * (1 - f) + st[j] * f)
                chain.append(len(xy) - 1)
            chain.append(j)
            self.chains.append(chain)
            pieces += [(a, b, t) for a, b in zip(chain, chain[1:], strict=False)]
        size = 4 * len(xy)
        self.k, self.load = [np.zeros((size, size)) for _ in range(4)], np.zeros((size, size))
        for i, j, t in pieces:
            d = np.subtract(xy[j], xy[i])
            b = float(np.hypot(*d))
            c, sn = d / b
            te = thin(t)
            stiff, load = _strip(b, te, st[i] * t / te, st[j] * t / te, e, nu)
            turn = np.kron(np.eye(2), [[c, 0, sn, 0], [0, 1, 0, 0], [-sn, 0, c, 0], [0, 0, 0, 1]])
            at = np.ix_(*[[4 * i + q for q in range(4)] + [4 * j + q for q in range(4)]] * 2)
            for whole, piece in zip(self.k, stiff, strict=True):
                whole[at] += turn.T @ piece @ turn
            self.load[at] += turn.T @ load @ turn

        for wall, start, part, spring in held:    # řada nýtů drží posun v rovině průřezu, natočení jen pružina [N·mm/mm]
            at = part if s.walls[wall][0] == start else 1 - part
            node = min(zip(self.parts[wall], self.chains[wall], strict=True), key=lambda p: abs(p[0] - at))[1]
            for q in (4 * node, 4 * node + 2):
                self.k[0][q, q] += 1e6 * self.k[0].diagonal().max()
            self.k[0][4 * node + 3, 4 * node + 3] += spring

        self.ends, self.whole = ends, self._whole(size) if ends else None

    def _whole(self, size: int) -> np.ndarray:
        """Posun a natočení průřezu z posunů konců stěn, nejmenší čtverce s vahou plochy. Vyboulení stěn mezi nimi uložení nedrží."""
        s = self.section
        count = len(s.points)
        weight, move, pick = np.zeros(count), np.zeros((2 * count, 3)), np.zeros((2 * count, size))
        plain = s.plain()                                    # změna tloušťky uprostřed stěny není roh
        for n, (i, j, t) in enumerate(plain.walls):
            weight[[i, j]] += plain.width(n) * t / 2
        for i, (y, z) in enumerate(s.points):
            move[2 * i], move[2 * i + 1] = (1.0, 0.0, s.zs - z), (0.0, 1.0, y - s.ys)
            pick[2 * i, 4 * i] = pick[2 * i + 1, 4 * i + 2] = 1.0
        scaled = move * np.repeat(weight, 2)[:, None]
        return np.linalg.solve(scaled.T @ move, scaled.T @ pick)

    def _solve(self, length: float) -> tuple[float, np.ndarray]:
        mu = math.pi / length
        k = self.k[0] + mu * self.k[1] + mu ** 2 * self.k[2] + mu ** 4 * self.k[3]
        if self.ends is not None:
            k = k + mu ** 2 * self.whole.T @ self.ends(length) @ self.whole
        unit = 1 / np.sqrt(np.diag(k))
        last = len(k) - 1
        value, vector = eigh(mu ** 2 * self.load * np.outer(unit, unit), k * np.outer(unit, unit), subset_by_index=[last, last])
        return (1 / float(value[0]) if value[0] > 1e-12 else math.inf), (vector[:, 0] * unit).reshape(-1, 4)

    def at(self, length: float) -> Wave:
        """Nejnižší násobek napětí pro půlvlnu dané délky."""
        factor, move = self._solve(length)
        size = np.hypot(move[:, 0], move[:, 2])
        plain = self.section.plain()
        corners = [i for i in range(len(plain.points)) if plain.degree(i) > 1] or list(range(len(plain.points)))
        return Wave(length, factor, float(size[corners].max() / size.max()))

    def mode(self, length: float) -> Mode:
        _, move = self._solve(length)
        xy, lines = self.section.points, []
        for chain, parts, (i, j, _) in zip(self.chains, self.parts, self.section.walls, strict=True):
            d = xy[j] - xy[i]
            long = float(np.hypot(*d))
            along, across = d / long, np.array([-d[1], d[0]]) / long
            start, shift = [], []
            for n, (p, q) in enumerate(zip(chain, chain[1:], strict=False)):
                b = long * (parts[n + 1] - parts[n])
                for g in np.linspace(0, 1, 6)[n > 0:]:
                    a, c = move[p][[0, 2]], move[q][[0, 2]]
                    h = (1 - 3 * g ** 2 + 2 * g ** 3, b * (g - 2 * g ** 2 + g ** 3), 3 * g ** 2 - 2 * g ** 3, b * (g ** 3 - g ** 2))
                    w = np.array(h) @ [a @ across, move[p][3], c @ across, move[q][3]]
                    start.append(xy[i] + d * (parts[n] + g * (parts[n + 1] - parts[n])))
                    shift.append(along * ((a * (1 - g) + c * g) @ along) + across * w)
            lines.append((np.array(start), np.array(shift)))
        most = max(float(np.hypot(*s.T).max()) for _, s in lines)
        return Mode(length, tuple((p, s / most) for p, s in lines))


def lowest(strips: Strips, length: float, whole: Callable[[float], float], same: float = SAME) -> tuple[Wave | None, Wave | None]:
    """Nejnižší boulení průřezu a nejnižší distorze pro prut délky ``length``.

    ``whole(a)`` je klasické vybočení celého prutu s půlvlnou a; tvary, které mají aspoň
    podíl ``same`` jeho hodnoty, sem nepatří.
    """
    s = strips.section
    short = 0.4 * min(s.width(i) for i in range(len(s.walls)))
    seen: dict[int, Wave] = {}

    def at(m: int) -> Wave:
        if m not in seen:
            seen[m] = strips.at(length / m)
        return seen[m]

    def local(w: Wave) -> bool:
        return w.factor < same * whole(w.length)

    def best(fits: Callable[[Wave], bool]) -> Wave | None:
        found = [m for m, w in seen.items() if fits(w)]
        if not found:
            return None
        m = min(found, key=lambda m: seen[m].factor)
        for _ in range(12):                    # zpřesnění mezi sousedy na mřížce
            order = sorted(seen)
            i = order.index(m)
            near = [(a + b) // 2 for a, b in zip(order[max(i - 1, 0):i + 1], order[i:i + 2], strict=False) if b - a > 1]
            near = [k for k in near if k not in seen and k / m > 1.02 or m / max(k, 1) > 1.02]
            if not near:
                break
            now = min([m, *(k for k in near if fits(at(k)))], key=lambda k: seen[k].factor)
            if now == m and max(abs(k / m - 1) for k in near) < 0.06:
                break
            m = now
        return seen[m]
    for a in np.geomspace(min(short, length), length, max(8, min(26, round(6 * math.log2(length / short)) if length > short else 8))):
        at(max(1, round(length / a)))
    return best(local), best(lambda w: local(w) and w.corner > STILL)
