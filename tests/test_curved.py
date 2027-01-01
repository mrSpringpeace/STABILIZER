"""Zakřivené desky proti grafům NACA TN 3783 a příkladům Niua; boulení mezi nýty."""
import math
from dataclasses import replace

import pytest

from stabilizer.calc import curved, ritz
from stabilizer.calc.result import OPEN
from stabilizer.calc.solve import solve_part
from stabilizer.model.material import Material, find
from stabilizer.model.project import Case, Plate, Project

KSI, INCH = 6.894757293168, 25.4
CLAD = Material("2024-T3 Alclad", "sheet", "1230", 0, 0, 10500 * KSI, 0.33, 59 * KSI, 39 * KSI, 39 * KSI, 37 * KSI, 39 * KSI, 17)
THICK = Plate(name="A", material=CLAD, a=9 * INCH, b=3 * INCH, t=0.125 * INCH, radius=50 * INCH, onset="ultimate", cases=())
SKIN = Plate(name="B", material=find("2024-T3", 1.0), a=400.0, b=150.0, t=1.0, radius=800.0, onset="limit", cases=())


def checks(part: Plate, *loads: float, **rules) -> dict:
    part = replace(part, cases=(Case("S", loads),))
    return {c.key: c for c in solve_part(Project((part,), **rules), part).cases[0].checks}


def values(part: Plate, *loads: float) -> dict:
    return checks(part, *loads)["onset"].sheet.values


# ── řešení Donnellovy rovnice ───────────────────────────────────────────────

@pytest.mark.parametrize("ratio", [0.6, 1.0, 2.0, 5.0])
def test_zero_curvature_is_the_flat_plate(ratio):
    for kc, ks in ((1, 0), (0, 1), (1, 0.5)):
        flat = ritz.buckling(ratio, "SSSS", kx=kc, ks=ks).factor
        assert curved.buckling(ratio, 0.0, kc, ks).factor == pytest.approx(flat, rel=2e-3)


@pytest.mark.parametrize("ratio, z, k", [(1, 10, 12), (1, 100, 32), (1, 1000, 155), (2, 100, 25), (2, 1000, 115), (3, 100, 22),
                                         (3, 1000, 100), (12, 100, 19), (12, 1000, 61)])
def test_shear_matches_the_charts(ratio, z, k):
    assert curved.buckling(ratio, z, 0, 1).factor == pytest.approx(k, rel=0.06)      # TN 3783, obr. 49a


@pytest.mark.parametrize("z", [2, 5, 10, 30, 100])
def test_compression_matches_the_closed_form(z):
    k = 4 + 3 * z * z / math.pi ** 4 if z < math.pi ** 2 * 2 / math.sqrt(3) else 4 * math.sqrt(3) * z / math.pi ** 2
    assert curved.buckling(6, z, 1, 0).factor == pytest.approx(k, rel=0.02)


# ── Niu, str. 468 ───────────────────────────────────────────────────────────

def test_niu_example():
    v = values(THICK, 100, 0, 0, 0)
    assert v["Z"] == pytest.approx(1.43, abs=0.01) and v["k_c"] == pytest.approx(4.1, abs=0.1)
    assert v["F_c_el"] / KSI == pytest.approx(62.52, rel=0.03) and v["F_c"] / KSI == pytest.approx(35.5, rel=0.02)
    v = values(THICK, 0, 0, 0, 100)
    assert v["k_s"] == pytest.approx(6, abs=0.2) and v["F_s"] / KSI == pytest.approx(23.0, rel=0.02)


# TN 3783, obr. 38b: spodní okraj zkoušek křivých desek v tlaku, R/t, Z, k
LOWEST = [(1000, 25, 7.8), (1000, 80, 26), (1000, 300, 60), (500, 20, 9), (500, 50, 24), (500, 200, 90), (300, 10, 7), (300, 100, 40)]


@pytest.mark.parametrize("slender, z, k", LOWEST)
def test_compression_stays_below_the_tests(slender, z, k):
    b = math.sqrt(z * slender / math.sqrt(1 - 0.33 ** 2))
    v = values(replace(SKIN, a=3 * b, b=b, radius=float(slender)), 10, 0, 0, 0)
    assert v["Z"] == pytest.approx(z) and 0.4 * k < v["k_c"] < k


# ── chování ─────────────────────────────────────────────────────────────────

def test_curvature_helps_and_fades_out():
    for load in ((10, 0, 0, 0), (0, 0, 0, 10), (8, 0, 0, 8)):
        x = [values(replace(SKIN, radius=r), *load)["x_cr"] for r in (400.0, 800.0, 1400.0, 1e7, 0.0)]
        assert x[0] > x[1] > x[2] > x[4] * 0.999
        assert x[3] == pytest.approx(x[4], rel=0.002 if 0 in (load[0], load[3]) else 0.08)


def test_clamped_edges_never_lose():
    for load in ((10, 0, 0, 0), (0, 0, 0, 10)):
        assert values(replace(SKIN, edges="CCCC"), *load)["x_cr"] > values(SKIN, *load)["x_cr"]


def test_bending_is_taken_as_uniform_compression():
    assert values(SKIN, 9, 1, 0, 0)["x_cr"] == pytest.approx(values(SKIN, 10, 0, 0, 0)["x_cr"])


def test_curvature_never_makes_the_plate_weaker():
    flat = replace(SKIN, radius=0.0)
    for load in ((4, 6, 0, 0), (0, 10, 0, 0), (0, 10, 0, 5), (5, 0, 0, 0)):
        bent = checks(SKIN, *load)["onset"].rf
        assert bent >= checks(flat, *load)["onset"].rf * 0.9999
        assert bent >= checks(SKIN, load[0], load[1], 0.1, load[3])["onset"].rf * 0.999                      # příčný tlak navíc nepomůže


def test_tension_is_not_counted_on():
    """Tah nepomůže; v pružné oblasti výsledek nemění, blízko meze kluzu ho snižuje."""
    with_it, without = (values(SKIN, *v)["x_cr"] for v in ((-50, 0, -30, 10), (0, 0, 0, 10)))
    assert with_it <= without and with_it == pytest.approx(without, rel=1e-3)
    for ny in (0.01, 1, 5):
        assert checks(replace(SKIN, a=240, b=120, radius=1200), -25, 125, ny, 25)["onset"].rf <= checks(
            replace(SKIN, a=240, b=120, radius=1200), -25, 125, 0, 25)["onset"].rf * 1.001
    part = replace(SKIN, a=300, t=1, radius=1400)
    still = [checks(part, -20, bend, 0, 30)["onset"].rf for bend in (0, 1, 15, 20)]
    assert still == pytest.approx([still[0]] * 4, rel=1e-3)                                   # žádný okraj není tlačený
    assert values(SKIN, 0, 10, -30, 5)["x_cr"] == pytest.approx(values(SKIN, 0, 10, 0, 5)["x_cr"], rel=1e-3)
    assert checks(SKIN, -50, 0, 0, 0)["onset"].rf > 1000


def test_hoop_compression_falls_back_to_the_flat_plate():
    assert values(SKIN, 5, 0, 2, 0)["x_cr"] == pytest.approx(values(replace(SKIN, radius=0.0), 5, 0, 2, 0)["x_cr"])


def test_buckled_curved_plate_is_not_accepted():
    assert checks(SKIN, 60, 0, 0, 0)["post"].state == OPEN


@pytest.mark.parametrize("kw", [{"radius": 10.0}, {"radius": -5.0}, {"edges": "SSSF"}, {"rivets": "brazier"}])
def test_impossible_inputs_are_reported(kw):
    assert replace(SKIN, cases=(Case("S", (1, 0, 0, 0)),), **kw).problems()


# ── boulení mezi nýty, Niu, str. 615 ────────────────────────────────────────

@pytest.mark.parametrize("head, pitch", [("universal", 1.68), ("countersunk", 0.84)])
def test_rivet_pitch_example(head, pitch):
    m = replace(find("7075-T6", 1.27), e=10500 * KSI)
    part = replace(SKIN, material=m, radius=0.0, t=0.05 * INCH, rivets=head, pitch=pitch * INCH)
    check = checks(part, 32 * KSI * 0.05 * INCH, 0, 0, 0)["rivets"]
    assert check.rf == pytest.approx(1, abs=0.06)


def test_rivets_matter_only_in_compression():
    part = replace(SKIN, rivets="countersunk", pitch=20.0)
    assert "rivets" not in checks(part, 0, 0, 0, 10) and "rivets" not in checks(SKIN, 10, 0, 0, 0)
    assert checks(part, 5, 5, 0, 0)["rivets"].rf == pytest.approx(checks(part, 10, 0, 0, 0)["rivets"].rf)
