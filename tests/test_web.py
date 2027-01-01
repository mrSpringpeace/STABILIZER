"""Stojiny s otvory: řešič proti NASA CR-132548, metody proti zkouškám NACA WR L-323 a L-402 a příkladu Niua."""
import math
from dataclasses import replace

import numpy as np
import pytest

from stabilizer.calc.cutout import shear
from stabilizer.calc.result import BEYOND, OK, OPEN
from stabilizer.calc.solve import solve_part
from stabilizer.model.material import find
from stabilizer.model.new import new_part
from stabilizer.model.project import Case, Project, Web

KSI, INCH, LB = 6.894757293168, 25.4, 4.4482216
FLOW = KSI * INCH                                            # kip/in → N/mm


def web(q: float = 20.0, **kw) -> Web:
    part = replace(new_part("web", "A", "S"), cases=(Case("S", (q,)),), onset="limit")
    return replace(part, **kw)


def checks(part: Web, **rules) -> dict:
    return {c.key: c for c in solve_part(Project((part,), **rules), part).cases[0].checks}


def inch(t, h, d, b, hole, q=1.0, material=None) -> Web:
    """Vzorek zadaný v palcích, zatížení q v kip/in."""
    t = t * INCH
    return web(q * FLOW, material=material or find("2024-T3", t), h=h * INCH, t=t, b=b * INCH, d=d * INCH, hole=hole)


# ── vlastní řešič ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("d, load", [(0.2, 3940), (0.4, 3014), (0.6, 2482)])
def test_square_plate_with_hole_matches_nasa_analysis(d, load):
    """Zjemňovaná síť se ustálí na 3762, 2901 a 2457 lb, tedy až o 4,5 % pod výpočtem NASA."""
    found = shear(1.0, d, d, d / 2, "C", False, 0.3)
    stiff = 10.2e6 * 0.063 ** 3 / 12 / (1 - 0.3 ** 2)
    pull = found.k * math.pi ** 2 * stiff / 10 ** 2 * 10 * math.sqrt(2)      # síla v úhlopříčce [lb]
    assert pull == pytest.approx(load, rel=0.055) and pull < load


@pytest.mark.parametrize("edge, k", [("S", 5.34), ("C", 8.98)])
def test_row_with_a_vanishing_hole_is_a_long_plate(edge, k):
    found = shear(0.8, 0.05, 0.05, 0.025, edge, True, 0.3, 10, 9)
    assert found.k == pytest.approx(k, rel=0.03) and found.stiffness == pytest.approx(1, abs=0.02)


def test_mesh_is_fine_enough():
    for args in ((1.2, 0.56, 0.56, 0.28), (1.6, 0.8, 0.5, 0.06)):
        assert shear(*args).k == pytest.approx(shear(*args, "S", True, 0.33, 12, 9).k, rel=0.02)


def test_row_repeats_with_the_phase():
    found = shear(1.2, 0.56, 0.56, 0.28)
    x, y = found.mesh.xy.T
    ends = [np.flatnonzero(np.abs(x - s * 0.6) < 1e-9) for s in (1, -1)]
    right, left = (found.w[e[np.argsort(y[e])]] for e in ends)
    assert right == pytest.approx(left * np.exp(1j * found.phase), abs=1e-6)


def test_small_hole_raises_stress_four_times():
    assert shear(1.0, 0.1, 0.1, 0.05, "S", True, 0.33, 12, 12).peak == pytest.approx(4, rel=0.05)


# ── zkoušky ─────────────────────────────────────────────────────────────────

# L-323, tabulka 1 a obr. 5: L, t, h, D, b [in], zhroucení a pozorovaný počátek boulení [kip]
KUHN = [(30.63, .0202, 4.02, 2.63, 4.38, 2.44, 1.43), (33.25, .0320, 4.02, 2.63, 4.75, 6.43, 3.5),
        (40.25, .0526, 4.06, 2.63, 5.75, 20.7, 8),
        (57.75, .0614, 4.05, 2.63, 8.25, 46.4, 26), (40.25, .0200, 5.00, 3.50, 5.75, 2.31, .8), (42.00, .0324, 5.02, 3.50, 6.00, 6.28, 2.5),
        (42.88, .0426, 5.08, 3.50, 6.13, 15.1, 4.5), (45.50, .0527, 5.00, 3.50, 6.50, 21.6, 9), (52.5, .0619, 5.02, 3.50, 7.50, 28.0, 14),
        (49.0, .0200, 6.02, 4.50, 7.00, 2.23, .6), (49.0, .0327, 6.02, 4.50, 7.00, 5.53, 1.5), (52.5, .0406, 6.00, 4.50, 7.50, 14.4, 3),
        (54.25, .0510, 6.05, 4.50, 7.75, 20.7, 8), (57.75, .0611, 6.05, 4.50, 8.25, 23.65, 13), (54.25, .0326, 10.05, 4.50, 7.75, 5.4, .75),
        (54.25, .0383, 10.0, 4.50, 7.75, 13.15, 2.5), (56.0, .0539, 10.03, 4.50, 8.00, 22.3, 4.5),
        (56.0, .0613, 10.06, 4.50, 8.00, 24.4, 9)]


@pytest.mark.parametrize("length, t, h, d, b, fell, seen", KUHN)
def test_flanged_webs_are_below_the_tests(length, t, h, d, b, fell, seen):
    found = checks(inch(t, h, d, b, "flanged"))
    assert found["onset"].sheet.values["x_cr"] < seen / length * 1.01
    collapse = found["collapse"]
    if collapse.state == BEYOND:
        assert max(h, b) / t > 250
    else:
        assert 1.3 < fell / length / collapse.rf < 4.2


# L-402, tabulka 5: t, h, D, b [in] a průměrné napětí při zhroucení [ksi]
BEADED = [(.0316, 5.27, 1.05, 3, 9.61), (.0394, 5.27, 1.10, 3, 10.83), (.0506, 5.27, 1.05, 3, 13.32),
          (.0641, 5.27, 1.03, 3, 15.95),
          (.0302, 4.27, 1.08, 3.5, 11.58), (.0400, 4.27, 1.05, 3, 12.65), (.0502, 4.27, 1.03, 3, 14.51), (.0640, 4.31, 1.03, 3, 17.60),
          (.0311, 5.27, 1.60, 3.5, 10.10), (.0376, 5.27, 1.60, 3.5, 11.76), (.0503, 5.27, 1.60, 3.5, 13.11),
          (.0635, 5.31, 1.60, 3.5, 15.29)]


@pytest.mark.parametrize("t, h, d, b, stress", BEADED)
def test_beaded_webs_are_below_the_tests(t, h, d, b, stress):
    collapse = checks(inch(t, h, d, b, "beaded"))["collapse"]
    assert 1.05 < stress * t / collapse.rf < 1.4


# L-402, tabulka 6: holé otvory D = 1 in po 1,25 in, průměrné napětí při zhroucení [ksi]
PLAIN = [(.0311, 5.26, 4.14), (.0402, 5.27, 5.05), (.0514, 5.27, 5.83), (.0649, 5.27, 6.58), (.0307, 5.34, 4.20), (.0400, 5.27, 5.22),
         (.0499, 5.31, 5.99), (.0643, 5.20, 6.83)]


@pytest.mark.parametrize("t, h, stress", PLAIN)
def test_plain_holes_are_below_the_tests(t, h, stress):
    found = checks(inch(t, h, 1.0, 1.25, "round"))
    weakest = min(found["onset"].sheet.values["x_cr"], found["strength"].rf)
    assert weakest < stress * t


# ── Niu, str. 536–538 ───────────────────────────────────────────────────────

def test_niu_example():
    found = checks(web(0.35 * FLOW, material=find("7075-T6", 1.016), h=2.7 * INCH, t=0.04 * INCH, b=3 * INCH, d=1.5 * INCH))
    v = found["collapse"].sheet.values
    assert v["F_0"] / KSI == pytest.approx(18.5, rel=0.03) and v["K_1"] == pytest.approx(0.51, abs=0.01)
    assert v["q_u"] / FLOW == pytest.approx(0.377, rel=0.03) and found["collapse"].rf - 1 == pytest.approx(0.08, abs=0.03)
    s = found["strength"].sheet.values
    assert s["tau_1"] / KSI == pytest.approx(17.5, rel=0.01) and s["tau_2"] / KSI == pytest.approx(19.688, rel=0.01)
    assert v["q_n"] == pytest.approx(1.34 * 0.35 * FLOW, rel=0.01)


def test_flanged_method_keeps_to_its_range():
    for part in (web(d=20.0), web(d=85.0, b=70.0 / 0.5), web(b=300.0), web(material=find("6061-T6", 1.0)),
                 web(material=find("2024-T3511", 6.0), t=1.0)):
        found = checks(part)
        assert found["collapse"].state == BEYOND and found["collapse"].reason and found["collapse"].rf is None
        assert found["onset"].rf


# ── holé a nekruhové otvory ─────────────────────────────────────────────────

def test_buckled_web_without_flange_is_not_accepted():
    assert checks(web(20.0, hole="round"))["post"].state == OPEN
    light = checks(web(5.0, hole="round"))
    assert "post" not in light and {c.state for c in light.values()} == {OK}


def test_shapes_agree_where_they_meet():
    part = web(hole="round")
    same = web(hole="slot", height=part.d), web(hole="rect", height=part.d, radius=part.d / 2)
    for other in same:
        for key in ("onset", "strength"):
            assert checks(other)[key].rf == pytest.approx(checks(part)[key].rf, rel=1e-6)


def test_bigger_or_sharper_hole_is_never_stronger():
    sizes = [checks(web(hole="rect", d=60.0, height=v, radius=r)) for v, r in ((30.0, 14.0), (50.0, 14.0), (50.0, 5.0), (70.0, 5.0))]
    for key in ("onset", "strength"):
        rf = [s[key].rf for s in sizes]
        assert rf == sorted(rf, reverse=True)


def test_single_hole_is_stiffer_than_a_row_and_clamping_helps():
    row, one = (checks(web(hole="round", b=130.0, row=r))["onset"].rf for r in (True, False))
    assert one > row and checks(web(hole="round", b=130.0, edge="C"))["onset"].rf > 1.3 * row


def test_direction_of_shear_does_not_matter():
    a, b = checks(web(20.0)), checks(web(-20.0))
    assert [c.rf for c in a.values()] == [c.rf for c in b.values()]


def test_too_large_hole_is_beyond():
    assert checks(web(hole="rect", d=100.0, height=60.0, radius=10.0))["onset"].state == BEYOND


@pytest.mark.parametrize("kw", [{"d": 120.0}, {"h": 0.0}, {"hole": "slot", "height": 0.0}, {"hole": "rect", "height": 40.0},
                                {"hole": "rect", "height": 40.0, "radius": 30.0}])
def test_impossible_webs_are_reported(kw):
    assert web(**kw).problems()


def test_limit_loads_and_safety():
    a, b = checks(web(20.0)), checks(web(20.0), ultimate=False, safety=1.5)
    assert a["collapse"].rf == pytest.approx(1.5 * b["collapse"].rf)
