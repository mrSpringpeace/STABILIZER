"""Pružné boulení stojiny s otvory ve smyku metodou konečných prvků.

Prvek má osm uzlů a počítá stěnu i desku (Mindlin, smyk redukovaně). Napětí kolem otvoru vznikne smykovým posunutím
okrajů, které drží tuhé pásnice. Řada otvorů je nekonečná: stačí jedna rozteč a sousední pole jsou posunutá o fázi.
Vše je v jednotkách výšky stojiny h = 1.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.sparse import coo_matrix, csc_matrix, csr_matrix, diags
from scipy.sparse.linalg import LinearOperator, eigsh, splu

THIN = 0.003                                   # tloušťka pro výpočet ku výšce; smyk desky pak nehraje roli
AROUND, ACROSS = 8, 6                          # prvků na stranu pole a od otvoru k okraji
PHASES = 7


@dataclass(frozen=True)
class Mesh:
    xy: np.ndarray                             # [uzel, 2], střed otvoru v počátku
    cells: np.ndarray                          # [prvek, 8]: rohy a středy stran dokola
    length: float                              # délka pole ve směru x
    around: int                                # prvků kolem otvoru


@dataclass(frozen=True)
class Hole:
    """Boulení stojiny s otvorem."""
    k: float                                   # q_kr = k·π²·D/h²
    stiffness: float                           # smyková tuhost ku plné stojině
    peak: float                                # největší napětí u okraje otvoru ku průměrnému smyku q/t
    phase: float                               # posun mezi sousedními otvory
    mesh: Mesh
    w: np.ndarray                              # výchylka uzlů, největší 1; u řady komplexní


def outline(width: float, height: float, radius: float, count: tuple[int, int]) -> np.ndarray:
    """Obrys zaobleného obdélníku od poloviny pravého dolního rohu proti směru hodin; ``count`` dílků na svislé a vodorovné straně."""
    r = min(radius, width / 2, height / 2)
    sides = (height - 2 * r, width - 2 * r) * 2
    centre = [(width / 2 - r, height / 2 - r), (r - width / 2, height / 2 - r), (r - width / 2, r - height / 2),
              (width / 2 - r, r - height / 2)]
    out = []
    for i, side in enumerate(sides):
        arc = r * math.pi / 4
        start = i * math.pi / 2                # směr vnější normály strany
        n = count[i % 2]
        for s in np.arange(n) / n * (side + 2 * arc):
            if s < arc or s > arc + side:
                back = s < arc
                angle = start - (arc - s) / r if back else start + (s - arc - side) / r
                c = centre[i - 1] if back else centre[i]
                out.append((c[0] + r * math.cos(angle), c[1] + r * math.sin(angle)))
            else:
                c, d = centre[i - 1], s - arc
                out.append((c[0] + r * math.cos(start) - d * math.sin(start), c[1] + r * math.sin(start) + d * math.cos(start)))
    return np.array(out)


def mesh(length: float, width: float, height: float, radius: float, around: int = AROUND, across: int = ACROSS, wide: float = 1.0) -> Mesh:
    """Prvky se řídí kratší stranou pole; ``wide`` je, kolikrát víc jich je od otvoru k okraji, když je mezera delší než ona."""
    short = min(length, 1.0)
    m = 2 * round(across * wide)
    count = [2 * min(max(round(around * side / short), around), 3 * around) for side in (1.0, length)]
    inner = outline(width, height, radius, count)
    s, z = (np.arange(n) / n - 0.5 for n in count)
    x, y = length / 2, 0.5
    outer = np.concatenate([np.stack(p, 1) for p in ((0 * s + x, 2 * y * s), (-2 * x * z, 0 * z + y), (0 * s - x, -2 * y * s),
                                                     (2 * x * z, 0 * z - y))])
    grade = np.linspace(0, 1, m + 1)[:, None, None] ** 1.4
    grade[1::2] = (grade[:-1:2] + grade[2::2]) / 2
    xy = (inner + (outer - inner) * grade).reshape(-1, 2)
    ring = len(inner)
    j, i = (v.ravel() for v in np.meshgrid(np.arange(0, m, 2), np.arange(0, ring, 2), indexing="ij"))

    def at(dj: int, di: int) -> np.ndarray:
        return (j + dj) * ring + (i + di) % ring
    cells = np.stack([at(0, 0), at(2, 0), at(2, 2), at(0, 2), at(1, 0), at(2, 1), at(1, 2), at(0, 1)], 1)
    used = np.unique(cells)
    new = np.full(len(xy), -1)
    new[used] = np.arange(used.size)
    return Mesh(xy[used], new[cells], length, ring // 2)


def _shape(order: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Funkce prvku [bod, uzel], derivace [bod, 2, uzel] a váhy v Gaussových bodech."""
    g, w = np.polynomial.legendre.leggauss(order)
    r, s = (v.ravel() for v in np.meshgrid(g, g, indexing="ij"))
    ri, si = np.array([-1, 1, 1, -1, 0, 1, 0, -1.0]), np.array([-1, -1, 1, 1, -1, 0, 1, 0.0])
    r, s = r[:, None], s[:, None]
    a, b = 1 + r * ri, 1 + s * si
    corner = np.abs(ri * si) > 0
    n = np.where(corner, a * b * (r * ri + s * si - 1) / 4, np.where(ri == 0, (1 - r * r) * b / 2, (1 - s * s) * a / 2))
    dr = np.where(corner, ri * b * (2 * r * ri + s * si) / 4, np.where(ri == 0, -r * b, (1 - s * s) * ri / 2))
    ds = np.where(corner, si * a * (r * ri + 2 * s * si) / 4, np.where(ri == 0, (1 - r * r) * si / 2, -s * a))
    return n, np.stack([dr, ds], 1), np.outer(w, w).ravel()


def _points(m: Mesh, order: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n, d, w = _shape(order)
    jac = np.einsum("gin,enj->egij", d, m.xy[m.cells])
    det = np.linalg.det(jac)
    return n, np.einsum("egij,gjn->egin", np.linalg.inv(jac), d), det * w


def _assemble(blocks: np.ndarray, dofs: np.ndarray, size: int) -> csr_matrix:
    n = dofs.shape[1]
    return coo_matrix((blocks.ravel(), (np.repeat(dofs, n, 1).ravel(), np.tile(dofs, (1, n)).ravel())), (size, size)).tocsr()


def _dofs(cells: np.ndarray, each: int) -> np.ndarray:
    return (cells[:, :, None] * each + np.arange(each)).reshape(len(cells), -1)


def _tie(m: Mesh) -> tuple[np.ndarray, np.ndarray]:
    """Dvojice uzlů na pravém a levém konci rozteče."""
    x, y = m.xy.T
    right, left = (np.flatnonzero(np.abs(x - s * m.length / 2) < 1e-9) for s in (1, -1))
    return right[np.argsort(y[right])], left[np.argsort(y[left])]


def _thick(m: Mesh, order: int, ring: tuple[float, float]) -> tuple[np.ndarray, np.ndarray]:
    """Tloušťka a ohybová tuhost v Gaussových bodech ku samotnému plechu; prstenec kolem kruhového otvoru."""
    at = np.einsum("gn,enj->egj", _shape(order)[0], m.xy[m.cells])
    inside = np.hypot(at[..., 0], at[..., 1]) < np.hypot(*m.xy.T).min() + ring[0]
    return 1 + ring[1] * inside, 1 + ring[1] ** 3 * inside


def _plane(m: Mesh, nu: float, row: bool, ring: tuple[float, float]) -> tuple[np.ndarray, float, float]:
    """Síly v bodech 2 × 2 při průměrném smyku 1, tuhost ku plné stojině a nejvyšší napětí na okraji otvoru."""
    size = 2 * len(m.xy)
    c = np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]]) / (1 - nu * nu)

    def strain(order: int) -> tuple[np.ndarray, np.ndarray]:
        _, g, w = _points(m, order)
        b = np.zeros((*g.shape[:2], 3, 16))
        b[..., 0, 0::2] = b[..., 2, 1::2] = g[:, :, 0]
        b[..., 1, 1::2] = b[..., 2, 0::2] = g[:, :, 1]
        return b, w
    b, w = strain(2)
    thick = _thick(m, 2, ring)[0]
    dofs = _dofs(m.cells, 2)
    stiff = _assemble(np.einsum("egki,kl,eglj,eg->eij", b, c, b, w * thick, optimize=True), dofs, size)
    x, y = m.xy.T
    given = np.zeros(size)
    given[0::2] = y                            # zkos 1
    edge = np.abs(np.abs(y) - 0.5) < 1e-9
    if not row:
        edge |= np.abs(np.abs(x) - m.length / 2) < 1e-9
    fixed = np.repeat(edge, 2)
    own = np.arange(size)
    if row:
        right, left = _tie(m)
        for k in range(2):
            own[2 * right + k] = 2 * left + k
    free = np.flatnonzero(~fixed & (own == np.arange(size)))
    number = np.full(size, -1)
    number[free] = np.arange(free.size)
    keep = np.flatnonzero(number[own] >= 0)
    t = csr_matrix((np.ones(keep.size), (keep, number[own][keep])), (size, free.size))
    base = np.where(fixed, given, 0.0)
    u = base + t @ splu((t.T @ stiff @ t).tocsc()).solve(-(t.T @ (stiff @ base)))
    mean = float(u @ (stiff @ u)) / m.length       # z práce smykového toku na zkosu 1
    stress = np.einsum("kl,egli,ei,eg->egk", c, b, u[dofs], thick) / mean
    # na okraji otvoru je jen tečné napětí, takže stačí jeho protažení (strana prvku s uzly 0, 7 a 3)
    at = m.cells[: m.around][:, [0, 7, 3]]
    peak = 0.0
    for g in (-0.9, -0.5, 0.0, 0.5, 0.9):
        slope = np.array([g - 0.5, -2 * g, g + 0.5])
        along = np.einsum("n,enj->ej", slope, m.xy[at])
        moved = np.einsum("n,enj->ej", slope, u.reshape(-1, 2)[at])
        peak = max(peak, float(np.abs((along * moved).sum(1) / (along ** 2).sum(1)).max()))
    return stress, mean * 2 * (1 + nu), peak / mean


@lru_cache(maxsize=256)
def shear(length: float, width: float, height: float, radius: float, edge: str = "S", row: bool = True, nu: float = 0.33,
          around: int = AROUND, across: int = ACROSS, ring: tuple[float, float] = (0.0, 0.0)) -> Hole:
    """Součinitel boulení ve smyku; rozměry dělené výškou stojiny.

    ``row``: nekonečná řada otvorů s roztečí ``length``; jinak jeden otvor v poli podepřeném po celém obvodu.
    ``ring``: šířka prstence kolem kruhového otvoru ku výšce a jeho tloušťka ku plechu. Počítá se, jako by po plechu klouzal.
    """
    phase = 0.0
    if row:                                    # vlastní číslo je ve fázi vodorovné, k jejímu nalezení stačí hrubší síť
        solve = _task(mesh(length, width, height, radius, 6, 4), edge, row, nu, ring)[0]
        grid = np.linspace(0, math.pi, PHASES)
        found = [solve(p)[0] for p in grid]
        i = int(np.argmin(found))
        phase = float(grid[i])
        if 0 < i < PHASES - 1:
            best = minimize_scalar(lambda p: solve(p)[0], bounds=(grid[i - 1], grid[i + 1]), method="bounded", options=dict(xatol=0.05))
            phase = float(best.x)
    gap = (1 - height if row else max(length - width, 1 - height)) / min(length, 1.0)
    wide = min(max(gap, 1.0), 2.0 if row else 3.0)
    m = mesh(length, width, height, radius, around, across, wide)
    k, w = _task(m, edge, row, nu, ring)[0](phase)
    solve, stiffness, peak = _task(mesh(length, width, height, radius, 3 * around // 2, 3 * across // 2, wide), edge, row, nu, ring)
    fine = solve(phase)[0]
    k = fine - max(k - fine, 0.0) / (1.5 ** 3 - 1)        # chyba sítě klesá aspoň s třetí mocninou velikosti prvku
    return Hole(k, stiffness, peak, phase, m, w / w[np.abs(w).argmax()])


def _task(m: Mesh, edge: str, row: bool, nu: float,
          ring: tuple[float, float]) -> tuple[Callable[[float], tuple[float, np.ndarray]], float, float]:
    """Úloha pro danou síť: funkce, která fázi přiřadí k a tvar, smyková tuhost a špička napětí."""
    stress, stiffness, peak = _plane(m, nu, row, ring)
    size, t = 3 * len(m.xy), THIN
    dofs = _dofs(m.cells, 3)                   # w, natočení βx, βy; průhyb kolmo na okraj dw/dx = −β
    d = np.array([[1, nu, 0], [nu, 1, 0], [0, 0, (1 - nu) / 2]])
    _, g, wt = _points(m, 3)
    b = np.zeros((*g.shape[:2], 3, 24))
    b[..., 0, 1::3] = b[..., 2, 2::3] = g[:, :, 0]
    b[..., 1, 2::3] = b[..., 2, 1::3] = g[:, :, 1]
    blocks = np.einsum("egki,kl,eglj,eg->eij", b, d, b, wt * _thick(m, 3, ring)[1], optimize=True)
    n, g, wt = _points(m, 2)
    b = np.zeros((*g.shape[:2], 2, 24))
    b[..., 0::3] = g
    b[..., 0, 1::3] = b[..., 1, 2::3] = n
    blocks += np.einsum("egki,egkj,eg->eij", b, b, wt * _thick(m, 2, ring)[0] * 5 * (1 - nu) / t ** 2, optimize=True)
    stiff = _assemble(blocks, dofs, size)
    s = np.stack([stress[..., [0, 2]], stress[..., [2, 1]]], -2)
    load = np.zeros((len(m.cells), 24, 24))
    load[:, 0::3, 0::3] = -np.einsum("egin,egij,egjm,eg->enm", g, s, g, wt, optimize=True)
    load = _assemble(load, dofs, size)

    x, y = m.xy.T
    sides = np.abs(np.abs(y) - 0.5) < 1e-9, (np.abs(np.abs(x) - m.length / 2) < 1e-9) & (not row)
    fixed = np.zeros((len(m.xy), 3), bool)
    fixed[:, 0] = sides[0] | sides[1]
    fixed[:, 1] = sides[0] | (sides[1] & (edge == "C"))
    fixed[:, 2] = sides[1] | (sides[0] & (edge == "C"))
    fixed = fixed.ravel()
    own, far = np.arange(size), np.zeros(size, bool)
    if row:
        right, left = _tie(m)
        for k in range(3):
            own[3 * right + k] = 3 * left + k
            far[3 * right + k] = True
    free = np.flatnonzero(~fixed & ~far)
    number = np.full(size, -1)
    number[free] = np.arange(free.size)
    keep = np.flatnonzero(number[own] >= 0)

    def solve(phase: float) -> tuple[float, np.ndarray]:
        real = not row or phase in (0.0, math.pi)
        turn = np.exp(1j * phase)
        values = np.where(far[keep], turn.real if real else turn, 1.0)
        tie = csr_matrix((values, (keep, number[own][keep])), (size, free.size))
        a, k = tie.conj().T @ load @ tie, tie.conj().T @ stiff @ tie
        scale = diags(1 / np.sqrt(k.diagonal().real))
        a, k = (scale @ a @ scale).tocsr(), csc_matrix(scale @ k @ scale)
        inverse = LinearOperator(k.shape, splu(k).solve, dtype=k.dtype)
        start = np.random.default_rng(1).normal(size=free.size).astype(k.dtype)
        value, vector = eigsh(a, 1, M=k, Minv=inverse, which="LA", v0=start, tol=1e-7)
        return 1 / float(value[0]) / math.pi ** 2, (tie @ (scale @ vector[:, 0]))[0::3]

    return solve, stiffness, peak
