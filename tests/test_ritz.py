"""Součinitele rovné desky proti klasickým hodnotám (Timoshenko a Gere; Gerard a Becker, NACA TN 3781)."""
import math

import numpy as np
import pytest

from stabilizer.calc.ritz import buckling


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
