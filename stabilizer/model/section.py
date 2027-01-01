"""Tenkostěnný průřez: stěny ve střednicích, průřezové hodnoty včetně středu smyku a výsečového momentu.

Osa y vodorovně, z svisle. Zaoblení rohů se zanedbává, stěny se potkávají v průsečíku střednic.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np

SHAPES = ("U", "Z", "L", "T", "I", "H", "O", "own")
NEAR = 1e-3                                    # body blíž než tohle jsou jeden [mm]
STRAIGHT = math.radians(15) + 1e-3            # menší zlom stěnu nepodepře, mez i s tolerancí kót
LIP_X = (12.7, 16.7, 19.8, 23.4, 27.8, 32.5, 40.0, 50.0, 60.3, 70.0, 78.6, 90.0)
LIP_Y = (0.325, 0.304, 0.277, 0.239, 0.205, 0.187, 0.157, 0.133, 0.118, 0.108, 0.102, 0.100)

Wall = tuple[float, float, float, float, float]     # y1, z1, y2, z2, t


@dataclass(frozen=True)
class Section:
    points: np.ndarray                         # [bod, (y, z)] od těžiště
    walls: tuple[tuple[int, int, float], ...]  # bod, bod, tloušťka
    area: float
    iy: float                                  # k ose y, tedy ∫z² dA
    iz: float
    iyz: float
    ys: float                                  # střed smyku od těžiště
    zs: float
    it: float
    iw: float
    centre: tuple[float, float]                # těžiště v souřadnicích zadání

    @property
    def sheets(self) -> tuple[float, ...]:
        """Tloušťky všech stěn."""
        return tuple(t for _, _, t in self.walls)

    def ends(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        a, b, _ = self.walls[i]
        return self.points[a], self.points[b]

    def width(self, i: int) -> float:
        a, b = self.ends(i)
        return float(np.hypot(*(b - a)))

    def degree(self, node: int) -> int:
        return sum(node in w[:2] for w in self.walls)

    def lip_ratio(self, i: int, node: int) -> float | None:
        """Šířka lemu vztažená k šířce stěny ``i``, když ji v bodě drží jen stěny s volným koncem; jinak None."""
        inertia, t = 0.0, self.walls[i][2]
        for j, (a, b, tj) in enumerate(self.walls):
            if j == i or node not in (a, b):
                continue
            if self.degree(b if a == node else a) > 1:
                return None
            inertia += self.width(j) ** 3 * tj / t
        return inertia ** (1 / 3) / self.width(i)

    def held(self, i: int) -> tuple[bool, bool]:
        """Které konce stěny drží sousední stěny. Úzký lem okraj nepodepře (Niu, obr. 10.7.5)."""
        a, b, t = self.walls[i]
        if 1 in (self.degree(a), self.degree(b)):
            return self.degree(a) > 1, self.degree(b) > 1
        out = []
        for node in (a, b):
            ratio = self.lip_ratio(i, node)
            out.append(ratio is None or ratio >= float(np.interp(self.width(i) / t, LIP_X, LIP_Y)))
        return out[0], out[1]

    def path(self, a: int, b: int) -> set[int]:
        """Stěny na nejkratší cestě mezi dvěma body."""
        ways: dict[int, list[int]] = {a: []}
        while b not in ways:
            ways = {**{q: [*way, i] for p, way in ways.items() for i, w in enumerate(self.walls) if p in w[:2]
                       for q in w[:2] if q not in ways}, **ways}
        return set(ways[b])

    def bent(self) -> bool:
        """Má průřez aspoň jeden roh, který podepře stěnu?"""
        for node in range(len(self.points)):
            far = [w[1] if w[0] == node else w[0] for w in self.walls if node in w[:2]]
            if len(far) > 2 or len(far) == 2 and len(self._straight([far[0], node, far[1]], [0, 0])) > 1:
                return True
        return False

    def plain(self) -> Section:
        """Týž průřez, kde je rovné pokračování jednou stěnou s nejmenší tloušťkou; změna tloušťky okraj nepodepře.

        Řada mírných zlomů se dělí v tom největším, dokud se žádný kus neodkloní o víc než ``STRAIGHT``. Nezáleží tak na pořadí stěn.
        """
        left, out = list(range(len(self.walls))), []
        while left:
            first = left.pop(0)
            nodes, chain = list(self.walls[first][:2]), [first]
            for forward in (True, False):
                while True:
                    at = nodes[-1] if forward else nodes[0]
                    near = [i for i in left if at in self.walls[i][:2]]
                    if self.degree(at) != 2 or not near:
                        break
                    a, b, _ = self.walls[near[0]]
                    left.remove(near[0])
                    nodes.insert(len(nodes) if forward else 0, b if a == at else a)
                    chain.insert(len(chain) if forward else 0, near[0])
            out += self._straight(nodes, chain)
        return self if len(out) == len(self.walls) else replace(self, walls=tuple(out))

    def _straight(self, nodes: list[int], chain: list[int]) -> list[tuple[int, int, float]]:
        """Rozdělí lomenou čáru na rovné kusy."""
        steps = np.diff(self.points[nodes], axis=0)
        y, z = steps.T
        turns = np.arctan2(y[:-1] * z[1:] - z[:-1] * y[1:], y[:-1] * y[1:] + z[:-1] * z[1:])
        if not len(turns) or float(np.ptp([0.0, *np.cumsum(turns)])) < STRAIGHT:
            return [(nodes[0], nodes[-1], min(self.walls[i][2] for i in chain))]
        ends = np.cumsum(np.hypot(y, z))
        sharp = np.flatnonzero(np.abs(turns) > np.abs(turns).max() - 1e-6)
        y, z = self.points[nodes[1:-1]].T                    # ze stejných zlomů ten nejblíž prostředku, pak podle místa v průřezu
        n = int(min(sharp, key=lambda i: tuple(np.round([abs(ends[i] - ends[-1] / 2), abs(y[i]), abs(z[i]), y[i], z[i]], 6)))) + 1
        return self._straight(nodes[:n + 1], chain[:n]) + self._straight(nodes[n:], chain[n:])

    def stress(self, n: float, my: float, mz: float) -> np.ndarray:
        """Napětí v bodech od tlakové síly a momentů; kladné My tlačí horní vlákna (+z), kladné Mz pravá (+y)."""
        det = self.iy * self.iz - self.iyz ** 2
        by, bz = (mz * self.iy - my * self.iyz) / det, (my * self.iz - mz * self.iyz) / det
        return n / self.area + by * self.points[:, 0] + bz * self.points[:, 1]


def shaped(shape: str, h: float, b1: float, b2: float, c1: float, c2: float, tw: float, t1: float, t2: float) -> tuple[Wall, ...]:
    """Stěny základních tvarů z vnějších rozměrů, jak jsou na výkrese."""
    top, low, s = h - t1 / 2, t2 / 2, tw / 2
    if shape == "L":
        return (0, t1 / 2, 0, h, tw), (0, t1 / 2, b1 - s, t1 / 2, t1)
    if shape == "T":
        return (0, 0, 0, top, tw), (-b1 / 2, top, 0, top, t1), (0, top, b1 / 2, top, t1)
    if shape == "I":
        return ((0, low, 0, top, tw), (-b1 / 2, top, 0, top, t1), (0, top, b1 / 2, top, t1),
                (-b2 / 2, low, 0, low, t2), (0, low, b2 / 2, low, t2))
    if shape == "O":
        y = b1 / 2 - s
        return (-y, t1 / 2, -y, top, tw), (-y, top, y, top, t1), (y, top, y, t1 / 2, tw), (y, t1 / 2, -y, t1 / 2, t1)
    if shape == "H":
        y, tip = b1 / 2 - s, b1 / 2 - tw + b2 - (t2 / 2 if c1 else 0)
        out = [(-y, top, y, top, t1), (y, top, y, low, tw), (y, low, tip, low, t2), (-y, top, -y, low, tw), (-y, low, -tip, low, t2)]
        if c1:
            out += [(tip, low, tip, c1, t2), (-tip, low, -tip, c1, t2)]
        return tuple(out)
    side = 1 if shape == "U" else -1
    tip1, tip2 = b1 - s - (t1 / 2 if c1 else 0), (b2 - s - (t2 / 2 if c2 else 0)) * side
    out = [(0, low, 0, top, tw), (0, top, tip1, top, t1), (0, low, tip2, low, t2)]
    if c1:
        out.append((tip1, top, tip1, h - c1, t1))
    if c2:
        out.append((tip2, low, tip2, c2, t2))
    return tuple(out)


def _graph(walls: tuple[Wall, ...]) -> tuple[list[tuple[float, float]], list[tuple[int, int, float]]]:
    """Společné body stěn; stěna se rozdělí v bodě, kterým na ni navazuje jiná, a rovné pokračování se spojí."""
    points: list[tuple[float, float]] = []

    def node(p: tuple[float, float]) -> int:
        for i, q in enumerate(points):
            if math.dist(p, q) < NEAR:
                return i
        points.append(p)
        return len(points) - 1
    ends = [(node((y1, z1)), node((y2, z2)), t) for y1, z1, y2, z2, t in walls]
    out: list[tuple[int, int, float]] = []
    for a, b, t in ends:
        p, q = np.array(points[a]), np.array(points[b])
        length = float(np.hypot(*(q - p)))
        inside = []
        if length > NEAR:
            for i, r in enumerate(points):
                along = float(np.dot(np.subtract(r, p), q - p)) / length
                if i not in (a, b) and NEAR < along < length - NEAR and math.dist(r, p + (q - p) * along / length) < NEAR:
                    inside.append((along, i))
        chain = [a, *(i for _, i in sorted(inside)), b]
        out += [(m, n, t) for m, n in zip(chain, chain[1:], strict=False)]
    for i in range(len(points)):
        at = [w for w in out if i in w[:2]]
        if len(at) == 2 and at[0][2] == at[1][2]:
            far = [w[1] if w[0] == i else w[0] for w in at]
            u, v = (np.subtract(points[f], points[i]) for f in far)
            size = float(np.hypot(*u) * np.hypot(*v))
            if size and far[0] != far[1] and abs(u[0] * v[1] - u[1] * v[0]) < 1e-9 * size and np.dot(u, v) < 0:
                out = [w for w in out if w not in at] + [(far[0], far[1], at[0][2])]
    used = sorted({i for w in out for i in w[:2]})
    return [points[i] for i in used], [(used.index(a), used.index(b), t) for a, b, t in out]


def fault(walls: tuple[Wall, ...]) -> str:
    """Proč ze stěn vlastní průřez nevznikne: "" | "short" | "loop" | "apart" | "cross"."""
    if not walls or any(math.dist(w[:2], w[2:4]) < 10 * NEAR for w in walls):
        return "short"
    points, found = _graph(walls)
    group = list(range(len(points)))
    for a, b, _ in found:
        if group[a] == group[b]:
            return "loop"
        group = [group[a] if g == group[b] else g for g in group]
    if len(set(group)) > 1:
        return "apart"

    def side(p, q, r) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    for i, (a, b, _) in enumerate(found):
        for c, d, _ in found[:i]:
            p, q, r, s = (points[k] for k in (a, b, c, d))
            if len({a, b, c, d}) == 4 and side(p, q, r) * side(p, q, s) < 0 and side(r, s, p) * side(r, s, q) < 0:
                return "cross"
    return ""


@lru_cache(maxsize=256)
def section(walls: tuple[Wall, ...], closed: bool = False) -> Section:
    raw, joined = _graph(walls)
    points = np.array(raw, float)
    a, b = (np.array([w[k] for w in joined], int) for k in (0, 1))
    t = np.array([w[2] for w in joined], float)
    size = np.hypot(*(points[b] - points[a]).T) * t
    area = float(size.sum())
    centre = ((points[a] + points[b]) / 2 * size[:, None]).sum(0) / area
    points = points - centre

    def mix(f: np.ndarray, g: np.ndarray) -> float:
        """∫ f·g dA pro veličiny lineární po stěnách."""
        return float((size / 6 * (2 * f[a] * g[a] + 2 * f[b] * g[b] + f[a] * g[b] + f[b] * g[a])).sum())
    y, z = points.T
    iy, iz, iyz = mix(z, z), mix(y, y), mix(y, z)
    it = float((size * t ** 2).sum() / 3)
    if closed:                                 # dvouose symetrická trubka: Bredt, deplanace zanedbaná
        ring = [joined[0][0], joined[0][1]]
        while len(ring) < len(joined):
            ring.append(next(n for w in joined if ring[-1] in w[:2] for n in w[:2] if n not in ring))
        loop = points[ring]
        inside = abs(float(np.sum(loop[:, 0] * np.roll(loop[:, 1], -1) - loop[:, 1] * np.roll(loop[:, 0], -1)))) / 2
        return Section(points, tuple(joined), area, iy, iz, iyz, 0.0, 0.0, 4 * inside ** 2 / float((size / t ** 2).sum()) + it, 0.0,
                       (float(centre[0]), float(centre[1])))
    omega, known = np.zeros(len(points)), {joined[0][0]}
    for _ in points:                           # výsečová souřadnice s pólem v těžišti po stromu stěn
        for m, n, _ in joined:
            for p, q in ((m, n), (n, m)):
                if p in known and q not in known:
                    omega[q] = omega[p] + points[p][0] * points[q][1] - points[p][1] * points[q][0]
                    known.add(q)
        if len(known) == len(points):
            break
    else:
        raise ValueError("apart")
    one = np.ones(len(points))
    omega -= mix(omega, one) / area
    ys, zs = np.linalg.solve([[iyz, -iz], [iy, -iyz]], [mix(omega, y), mix(omega, z)]) if iy * iz - iyz ** 2 > 1e-9 * iy * iz else (0, 0)
    omega = omega - ys * z + zs * y
    return Section(points, tuple(joined), area, iy, iz, iyz, float(ys), float(zs), it, max(mix(omega, omega), 0.0),
                   (float(centre[0]), float(centre[1])))
