"""Součinitele rovné desky proti klasickým hodnotám (Timoshenko a Gere; Gerard a Becker, NACA TN 3781)."""
import math

import numpy as np
import pytest
from scipy.optimize import brentq

from stabilizer.calc.ritz import Held, buckling, twisting


def exact(r):
    return min((m / r + r / m) ** 2 for m in range(1, 60))


@pytest.mark.parametrize("ratio", [0.2, 0.5, 1, 1.3, 2 ** 0.5, 1.55, 3, 5, 8, 12, 20])
def test_compression_is_exact_for_any_length(ratio):
    """Pevný počet členů by u dlouhé desky vyšel na nebezpečnou stranu."""
    assert buckling(ratio, "SSSS", kx=1).factor == pytest.approx(exact(ratio), rel=1e-3)


def test_wave_count_changes_at_square_root_of_two():
    def waves(r):
        row = buckling(r, "SSSS", kx=1, shape=True).shape.w[30, 1:-1]
        return 1 + int((np.diff(np.sign(row[np.abs(row) > 0.02])) != 0).sum())
    assert buckling(2 ** 0.5, "SSSS", kx=1).factor == pytest.approx(4.5, rel=1e-4)
    assert (waves(1.38), waves(1.45), waves(3)) == (1, 2, 3)


@pytest.mark.parametrize(("k", "args"), [
    (10.07, (1, "CCCC", {"kx": 1})), (6.97, (4 * 0.66, "SSCC", {"kx": 1})), (9.34, (1, "SSSS", {"ks": 1})), (5.35, (15, "SSSS", {"ks": 1})),
    (14.71, (1, "CCCC", {"ks": 1})), (8.98, (15, "CCCC", {"ks": 1})), (25.6, (1, "SSSS", {"kb": 1})), (23.9, (2 / 3, "SSSS", {"kb": 1})),
    (23.9, (8, "SSSS", {"kb": 1})), (2.0, (1, "SSSS", {"kx": 1, "ky": 1})), (1.28, (1.64 * 4, "SSCF", {"kx": 1, "nu": 0.3}))])
def test_classical_coefficients(k, args):
    ratio, edges, loads = args
    assert buckling(ratio, edges, **loads).factor == pytest.approx(k, rel=0.005)


@pytest.mark.parametrize("ratio", [2, 5, 20])
def test_free_edge(ratio):
    assert buckling(ratio, "SSSF", kx=1, nu=0.3).factor == pytest.approx(0.425 + 1 / ratio ** 2, rel=0.015)


@pytest.mark.parametrize("loads", [{"kx": 1}, {"ks": 1}, {"ky": 1}, {"kx": 1, "ks": 0.7, "ky": 0.2}])
def test_turning_the_plate_changes_nothing(loads):
    turned = {{"kx": "ky", "ky": "kx"}.get(k, k): v for k, v in loads.items()}
    one, two = buckling(2.5, "SCSS", **loads).factor, buckling(1 / 2.5, "SSSC", **turned).factor
    assert one == pytest.approx(two / 2.5 ** 2, rel=2e-3)


def test_signs():
    assert math.isinf(buckling(1, "SSSS", kx=-1).factor)
    for edges in ("SSSS", "CCSS"):
        assert buckling(2, edges, ks=1).factor == pytest.approx(buckling(2, edges, ks=-1).factor, rel=1e-6)
    top, bottom = buckling(2, "SSCS", kb=1).factor, buckling(2, "SSCS", kb=-1).factor
    assert bottom > top * 1.2                    # vetknutí pomůže jen na tlačené straně


def test_restraint_never_lowers_the_load():
    for loads in ({"kx": 1}, {"ks": 1}, {"kb": 1}):
        k = [buckling(1.7, e, **loads).factor for e in ("SSSS", "CSSS", "CCSS", "CCCS", "CCCC")]
        assert k == sorted(k)


def test_shear_wave_follows_the_tension_diagonal():
    """Kladný smyk (šipka na horním okraji doprava) táhne úhlopříčku z levého dolního rohu a vlna běží podél ní."""
    w = np.abs(buckling(1, "SSSS", ks=1, shape=True).shape.w)
    assert w[15, 15] > 2 * w[15, 45] and w[45, 45] > 2 * w[45, 15]


def restrained(wave, spring):
    """Přesné k pásu šířky 1 s půlvlnou délky ``wave``; ``spring(k)`` je tuhost okraje v natočení dělená D/b.

    w = cosh(αy)/cosh(α/2) − cos(βy)/cos(β/2) splní w = 0, podmínka momentu na okraji dá rovnici pro k.
    """
    q = math.pi / wave

    def f(k):
        s = math.pi * math.sqrt(k)
        a, b = math.sqrt(q * (s + q)), math.sqrt(q * (s - q))
        return (a * a + b * b) * math.cos(b / 2) + spring(k) * (a * math.tanh(a / 2) * math.cos(b / 2) + b * math.sin(b / 2))
    grid = np.linspace(1.0001 / wave ** 2, 60 + 2 / wave ** 2, 4000)
    found = [f(k) for k in grid]
    at = next(i for i in range(len(grid) - 1) if found[i] * found[i + 1] < 0)
    return brentq(f, grid[at], grid[at + 1])


@pytest.mark.parametrize(("eps", "k"), [(0.5, 4.20), (1, 4.36), (2, 4.62), (5, 5.13), (10, 5.60), (20, 6.04), (50, 6.51)])
def test_elastic_edges_match_naca_chart(eps, k):
    """NACA TN 3781, obr. 15, minima křivek. Pružina s tuhostí ε·D/b je výztuha s GJ = ε·D/b·(λ/π)² při vlně λ."""
    waves = np.linspace(0.6, 1.05, 46)
    best = min(waves, key=lambda w: restrained(w, lambda _k: eps))
    assert restrained(best, lambda _k: eps) == pytest.approx(k, rel=0.006)
    held = Held(gx=eps * (best / math.pi) ** 2)
    assert buckling(best, "SSEE", kx=1, held=held).factor == pytest.approx(restrained(best, lambda _k: eps), rel=1e-3)


@pytest.mark.parametrize("ratio", [1, 2.5, 4.3])
@pytest.mark.parametrize(("g", "i"), [(0.2, 0), (1, 0), (0.2, 0.004), (3, 0.02)])
def test_stiffener_in_torsion_is_exact(ratio, g, i):
    """Kroutící se výztuha má na půlvlnu tuhost (GJ − σ·Ip)·(π/λ)²."""
    k = min(restrained(ratio / m, lambda k, m=m: (g - math.pi ** 2 * k * i) * (math.pi * m / ratio) ** 2) for m in range(1, 9))
    assert buckling(ratio, "SSEE", kx=1, held=Held(g, i)).factor == pytest.approx(k, rel=1e-3)
    turned = buckling(1 / ratio, "EESS", ky=1, held=Held(0, 0, g / ratio, i / ratio ** 3)).factor
    assert turned / ratio ** 2 == pytest.approx(k, rel=2e-3)


@pytest.mark.parametrize("loads", [{"kx": 1}, {"ks": 1}, {"kb": 1}, {"ky": 1}])
def test_stiffener_lies_between_hinged_and_clamped(loads):
    def k(edges, held=None):
        return buckling(1.7, edges, held=held, **loads).factor
    found = [k("SSSS"), *(k("EEEE", Held(g, 0, g, 0)) for g in (0, 0.1, 1, 10, 1e5)), k("CCCC")]
    assert found[0] == pytest.approx(found[1], rel=1e-6) and found[-2] == pytest.approx(found[-1], rel=2e-3)
    assert all(a <= b * (1 + 1e-4) for a, b in zip(found, found[1:], strict=False))


def test_weak_stiffener_twists_first():
    """σ = GJ/Ip bez tuhosti v deplanaci; tah a smyk výztuhu nezeslabují."""
    held = Held(0.1, 0.005, 0.1, 0.005)
    assert twisting("SSEE", held, kx=1) == pytest.approx(0.1 / 0.005 / math.pi ** 2)
    assert twisting("SSSE", held, kb=1) < math.inf and math.isinf(twisting("SSES", held, kb=1))
    assert math.isinf(twisting("EEEE", held, kx=-1, ks=1)) and math.isinf(twisting("SSEE", held, ky=1))
