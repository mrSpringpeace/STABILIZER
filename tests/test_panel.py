"""Vyztužený panel: příklad Niua na str. 612 a 633–638, vzorec ze zkoušek NACA TN 3785 a chování."""
import math
from dataclasses import replace

import numpy as np
import pytest

from stabilizer.calc import panel as pn
from stabilizer.calc.result import BEYOND, OPEN
from stabilizer.calc.solve import solve_part
from stabilizer.model.material import Material, find
from stabilizer.model.project import Case, Panel, Project

KSI, INCH, FLOW, LB = 6.894757293168, 25.4, 0.1751268, 4.448222


def metal(e: float, fcy: float, n: float) -> Material:
    return Material("m", "sheet", "", 0, 0, e * 1000 * KSI, 0.33, 80 * KSI, 70 * KSI, fcy * KSI, 45 * KSI, fcy * KSI, n)


WALLS = ((-1.01, 0, 0, 0, 0.108), (0, 0, 1.01, 0, 0.108), (0, 0, 0, 1.888, 0.096), (0, 1.888, -0.75, 1.888, 0.096))
JAY = Panel(name="J", material=metal(10.7, 67, 22), skin=metal(10.5, 67, 12), cases=(), shape="own", h=1, b1=1, tw=1,
            walls=tuple(tuple(v * INCH for v in w) for w in WALLS), length=30 * INCH, t=0.155 * INCH, b=5.08 * INCH, c=1.5,
            rivets="countersunk", pitch=0.94 * INCH, d=0.1875 * INCH, offset=0.57 * INCH, pull=1312 * LB)
ZED = Panel(name="Z", material=find("2024-T3", 1.6), skin=find("2024-T3", 1.6), cases=(), shape="Z", h=30.0, b1=16.0, tw=1.6, length=150.0,
            t=1.6, b=80.0, pitch=16.0, d=4.8, pull=5000.0)


def checks(part: Panel, flow: float = 100.0, **rules) -> dict:
    part = replace(part, cases=(Case("S", (flow,)),))
    assert not part.problems(), part.problems()
    return {c.key: c for c in solve_part(Project((part,), **rules), part).cases[0].checks}


# ── Niu ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("width, wanted", [(8, 2.58), (3, 2.2)])
def test_effective_width_example(width, wanted):
    skin = pn.Skin(10500 * KSI, 0.33, 1e6, 20, 0.05 * INCH)                   # str. 612, pružně, Fcc = 25 ksi
    assert pn.effective(skin, width * INCH, 25 * KSI) / INCH == pytest.approx(wanted, rel=0.01)


def test_niu_panel_section():
    now = pn.working(JAY, 43.5 * KSI)
    assert now.outer + now.inner == pytest.approx(JAY.b)                      # celý potah nese
    assert now.radius / INCH == pytest.approx(0.602, rel=0.01) and now.inertia / INCH ** 4 == pytest.approx(0.455, rel=0.02)


def test_niu_panel_strength():
    v = checks(JAY)["column"].sheet.values
    assert v["F_cc"] / KSI == pytest.approx(56.121, rel=0.04) and v["F"] / KSI == pytest.approx(43.5, rel=0.03)
    assert v["N_c"] / FLOW == pytest.approx(10738, rel=0.03)
    assert v["N_v"] / FLOW == pytest.approx(13011, rel=0.03) and v["N_v"] > v["N_c"]


def test_niu_rivets():
    v = checks(JAY)["wrinkling"].sheet.values
    assert v["q"] == pytest.approx(5.3, rel=0.03) and v["P_n"] * 2 / LB == pytest.approx(867, rel=0.05)
    wrinkled = 5.8 * math.pi ** 2 * 10500 / 12 / (1 - 0.33 ** 2) * (0.155 / 5.08) ** 2             # Km = 5,8 z obr. 14.4.14
    assert v["F_w_el"] / KSI == pytest.approx(wrinkled, rel=0.06)


# ── NACA TN 3785 ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("shape", ["Z", "H"])
def test_short_panels_against_the_test_formula(shape):
    ratio = []
    for alloy in ("2024-T3", "7075-T6"):
        for wide in (25, 50, 75):
            for deep in (15, 30, 45):
                for t in (1.6, 2.5):
                    part = replace(ZED, shape=shape, material=find(alloy, 1.6), skin=find(alloy, t), t=t, b=wide * t, h=deep * 1.6 + 1.6,
                                   b1=max(0.4 * deep, 9) * 1.6, b2=0.0 if shape == "Z" else 13.0, length=60.0 + 2 * deep)
                    if not replace(part, cases=(Case("S", (1.0,)),)).problems():
                        v = checks(part)["column"].sheet.values
                        ratio.append(pn.working(part, v["F_cc"]).load / v["P_g"])
                        assert v["N_c"] * part.b <= v["P_g"] * (1 + 1e-9)
    assert len(ratio) >= 24 and 0.8 < np.mean(ratio) < 1.02 and max(ratio) < 1.3


# ── chování ─────────────────────────────────────────────────────────────────

def test_check_set_and_tension():
    assert list(checks(ZED)) == ["onset", "stringer", "column", "rivets", "wrinkling"]
    pulled = checks(ZED, -100.0)
    assert list(pulled) == ["onset", "strength"] and pulled["strength"].rf > 0


def test_reserves_scale_with_the_load():
    one, two = checks(ZED, 50.0, ultimate=True), checks(ZED, 100.0, ultimate=True)
    for key in ("column", "rivets", "wrinkling"):
        assert one[key].rf == pytest.approx(2 * two[key].rf)


def test_longer_and_softer_panels_carry_less():
    carried = [checks(replace(ZED, length=x))["column"].rf for x in (150.0, 400.0, 900.0)]
    assert carried[0] > carried[1] > carried[2]
    assert checks(replace(ZED, length=400.0, c=2.0))["column"].rf >= carried[1]
    assert checks(replace(ZED, b=160.0))["onset"].sheet.values["F_c"] < checks(ZED)["onset"].sheet.values["F_c"]


def test_wall_forces_add_up_to_the_stringer_load():
    v = checks(ZED)["column"].sheet.values
    walls = sum(v[f"P_{i + 1}"] for i in range(len(ZED.section.walls)))
    ratio = ZED.skin.e / ZED.material.e
    assert walls == pytest.approx(v["P"] * v["A_s"] / (v["A_s"] + ZED.b * v["t_e"] * ratio), rel=1e-6)


def test_long_panel_is_euler():
    part = replace(JAY, length=3000.0)
    v = checks(part)["column"].sheet.values
    assert v["F"] == pytest.approx(math.pi ** 2 * v["E"] * 1.5 * (v["rho"] / 3000) ** 2, rel=1e-3)


def test_shown_widths_are_those_used():
    part = replace(ZED, b=200.0, t=1.0, skin=find("2024-T3", 1.0))
    v = checks(part)["column"].sheet.values
    now = pn.working(part, v["F"])
    assert now.outer < part.b / 2
    assert v["w_1"] == pytest.approx(now.outer, rel=1e-6) and v["P_c"] == pytest.approx(now.load, rel=1e-6)


def test_tripping_of_a_single_row_stringer_is_reported():
    v = checks(replace(ZED, length=500.0))["column"]
    assert v.picture is not None and v.sheet.values["N_o"] > v.sheet.values["N_c"]


def test_feet_and_rivet_rows():
    count = {shape: len(replace(ZED, shape=shape, b1=30.0).rows) for shape in ("Z", "U", "L", "T", "I", "H")}
    assert count == {"Z": 1, "U": 1, "L": 1, "T": 2, "I": 2, "H": 2}
    assert JAY.spread / INCH == pytest.approx(1.14)
    tee = replace(ZED, shape="T", b1=30.0)
    assert tee.section.points[tee.section.walls[tee.rows[0].wall][0]][1] < 0               # pásnice T leží na potahu


def test_unknown_rivet_strength_leaves_wrinkling_open():
    found = checks(replace(ZED, pull=0.0))["wrinkling"]
    assert found.state == OPEN and found.rf is None
    weak = checks(replace(ZED, pull=1.0))["wrinkling"]
    assert weak.rf < 0.05 * checks(ZED)["wrinkling"].rf


@pytest.mark.parametrize("kw", [{"d": 1.0}, {"pitch": 80.0}, {"b1": 60.0, "b2": 60.0, "b": 150.0}])
def test_wrinkling_outside_the_tests_is_not_judged(kw):
    assert checks(replace(ZED, **kw))["wrinkling"].state == BEYOND


def test_clad_skin_carries_less():
    clad = replace(ZED, skin=find("2024-T3 Alclad", 1.6))
    assert checks(clad)["column"].rf < checks(ZED)["column"].rf and checks(clad)["onset"].sheet.values["t_e"] < 1.6


@pytest.mark.parametrize("kw", [{"t": 0.0}, {"t": 9.0}, {"b": 20.0}, {"pitch": 0.0}, {"d": 0.0}, {"offset": 40.0}, {"c": 9.0},
                                {"length": 0.0}, {"shape": "own", "walls": ((0.0, 0.0, 0.0, 30.0, 1.6), (0.0, 30.0, 15.0, 30.0, 1.6))}])
def test_impossible_inputs_are_reported(kw):
    assert replace(ZED, cases=(Case("S", (1.0,)),), **kw).problems()
