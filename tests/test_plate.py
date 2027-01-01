"""Rovná deska proti příkladům z Niua, Airframe Stress Analysis and Sizing, str. 462–464 a 471."""
import math
from dataclasses import replace

import pytest

from stabilizer.calc import expr
from stabilizer.calc.plasticity import eta, reduced
from stabilizer.calc.solve import solve_part
from stabilizer.model.project import Case, Plate, Project

from .conftest import INCH, KSI, metal

FLOW = KSI * INCH                              # 1000 lb/in v N/mm


def plate(a, b, t, *loads, m=None, **more):
    cases = tuple(Case(f"{i}", tuple(x * FLOW for x in v)) for i, v in enumerate(loads))
    return Plate(**{"name": "p", "material": m or metal(10, 45), "a": a * INCH, "b": b * INCH, "t": t * INCH, "cases": cases,
                    "onset": "ultimate"} | more)


def run(part, **rules):
    return solve_part(Project((part,), **rules), part)


def values(part, case=0, check=0):
    return run(part).cases[case].checks[check].sheet.values


def test_example_1_thin_plate():
    p = plate(8, 6, 0.04, (0.01, 0, 0, 0), (0, 0, 0, 0.01), (0, 0.01, 0, 0))
    assert values(p, 0)["F_c"] / KSI == pytest.approx(1.6 * 4.34 / 4, rel=0.03)       # přesně k = 4,34, kniha bere minimum křivky 4
    assert values(p, 1)["F_s"] / KSI == pytest.approx(3.111, rel=0.04)
    assert values(p, 2)["F_b"] / KSI == pytest.approx(9.6, rel=0.025)
    free = replace(p, edges="SSSF", cases=p.cases[:1])
    assert values(free)["F_c"] / KSI == pytest.approx(0.4, rel=0.03)


@pytest.mark.parametrize("n", [8, 13, 20])
def test_example_2_clad_plate_in_compression(n):
    clad = metal(10.5, 39, n, "1230")
    assert values(plate(9, 3, 0.125, (1, 0, 0, 0), m=clad))["F_c"] / KSI == pytest.approx(35.0, rel=0.02)
    v = values(plate(9, 3, 0.063, (1, 0, 0, 0), m=clad))
    assert v["lam"] == 0.9 and v["F_c"] / KSI == pytest.approx(13.503, rel=0.03)         # K = 3,69, kniha zaokrouhluje na 3,6


def test_example_3_shear():
    """Graf v knize dává 22,7 ksi, rovnice pro n = 13 až 20 dává 23,4 až 22,3 ksi."""
    found = [values(plate(9, 3, 0.125, (0, 0, 0, 1), m=metal(10.5, 39, n, "1230")))["F_s"] / KSI for n in (13, 17, 20)]
    assert found == sorted(found, reverse=True) and found[0] < 23.6 and found[-1] > 22.0


def test_interaction_example():
    """Str. 471: z grafu MS 0,15, rovnice pro hodnoty z knihy dává 0,138."""
    assert expr.evaluate("2/(c + sqrt(c**2 + 4*s**2))", {"c": 25263 / 35000, "s": 8421 / 22700}) == pytest.approx(1.138, abs=0.001)
    result = run(plate(9, 3, 0.125, (3, 0, 0, 1), m=metal(10.5, 39, 17, "1230"))).cases[0]
    assert result.checks[0].rf == pytest.approx(1.15, abs=0.02)


def test_elastic_combination_is_solved_at_once():
    """V pružné oblasti je Rs² + Rc = 1 mírně na bezpečné straně a rozhoduje společná úloha."""
    v = values(plate(9, 3, 0.03, (0.05, 0, 0, 0.05)))
    assert v["eta"] > 0.99 and v["x_i"] < v["x_cr"] < 1.08 * v["x_i"]
    assert v["x_cr"] == pytest.approx(v["x_el"] * v["eta"])


def test_plastic_combination_never_beats_the_book():
    for loads in ((3, 0, 0, 1), (1, 0, 0, 2), (0, 3, 0, 1.5), (2, 2, 0, 0)):
        v = values(plate(9, 3, 0.125, loads, m=metal(10.5, 39, 13, "1230")))
        assert v["eta"] < 0.95 and v["x_cr"] <= v["x_i"] * 1.0001


def test_tension_helps_and_alone_never_buckles():
    pushed, held = (values(plate(6, 3, 0.03, (0.05, 0, y, 0)))["x_cr"] for y in (0, -0.05))
    assert held > pushed
    result = run(plate(6, 3, 0.03, (-0.05, 0, 0, 0))).cases[0]
    assert result.checks[0].state == "ok" and result.checks[0].rf == 1e6
    assert result.governing.key == "strength"


def test_rf_multiplies_the_load():
    p = plate(9, 3, 0.05, (0.5, 0.1, 0.05, 0.4))
    rf = run(p).cases[0].checks[0].rf
    again = replace(p, cases=(Case("x", tuple(v * rf for v in p.cases[0].loads)),))
    assert run(again).cases[0].checks[0].rf == pytest.approx(1, rel=1e-4)


def test_stress_and_flow_give_the_same():
    p = plate(9, 3, 0.05, (0.3, 0, 0, 0.2), m=metal(10.5, 39, 13, "1230"))
    q = replace(p, flow=False, cases=(Case("x", tuple(v / p.t for v in p.cases[0].loads)),))
    assert run(p).cases[0].checks[0].rf == pytest.approx(run(q).cases[0].checks[0].rf)
    assert run(p).cases[0].checks[1].rf == pytest.approx(run(q).cases[0].checks[1].rf)


# ── co se má posoudit a co se nesmí schovat ─────────────────────────────────

def test_nothing_is_green_before_the_onset_is_chosen():
    result = run(plate(9, 3, 0.125, (0.1, 0, 0, 0), onset=""))
    assert result.state == "open" and result.cases[0].checks[0].rf is None and result.cases[0].checks[0].reason


def test_allowed_buckling_leaves_the_ultimate_strength_open():
    p = plate(9, 3, 0.05, (0.45, 0, 0, 0), onset="limit")
    x = values(p)["x_cr"]
    scaled = replace(p, cases=(Case("x", tuple(v * x / 1.2 * 1.5 for v in p.cases[0].loads)),))     # vyboulí se při 1,2násobku provozního
    checks = run(scaled).cases[0].checks
    assert checks[0].state == "ok" and checks[0].rf == pytest.approx(1.2, rel=1e-3)
    assert [c.key for c in checks] == ["onset", "strength", "post"] and run(scaled).state == "open"


def test_limit_and_ultimate_loads():
    p = plate(9, 3, 0.05, (0.2, 0, 0, 0))
    base = run(p).cases[0].checks
    limit = run(p, ultimate=False).cases[0].checks
    assert limit[0].rf == pytest.approx(base[0].rf / 1.5) and limit[1].rf < base[1].rf
    percent = run(replace(p, onset="percent", percent=50), ultimate=False).cases[0].checks[0]
    assert percent.rf == pytest.approx(base[0].rf / 0.5)


def test_strength_of_a_stocky_plate():
    m = metal(10.5, 39, 13, ftu=62, fsu=37)
    v = run(plate(3, 3, 0.25, (0, 0, 0, 10), m=m)).cases[0].checks[1]
    assert v.rf == pytest.approx(min(37 / 40, 39 / (math.sqrt(3) * 40 / 1.5)), rel=1e-3) and v.state == "bad"


def test_tension_and_shear_at_ultimate_load_act_together():
    m = metal(10.5, 70, 70, ftu=78, fsu=47)          # kluz blízko pevnosti, při početním zatížení rozhoduje pevnost
    def rf(tension, shear):
        return run(plate(3, 2, 0.25, (-tension * 0.25, 0, 0, shear * 0.25), m=m), safety=1.5).cases[0].checks[1].rf
    assert rf(60, 0) == pytest.approx(78 / 60, rel=1e-3) and rf(0, 40) == pytest.approx(47 / 40, rel=1e-3)
    assert rf(60, 33) == pytest.approx(1 / math.hypot(60 / 78, 33 / 47), rel=1e-3) and rf(60, 33) < 1 < min(78 / 60, 47 / 33)


@pytest.mark.parametrize("change", [{"t": 0.0}, {"a": 0.0}, {"a": 1e5}, {"edges": "FFSF"}, {"cases": ()},
                                    {"edges": "SSSF", "cases": (Case("s", (0, 0, 0, 1.0)),)},
                                    {"cases": (Case("0", (0, 0, 0, 0)),)}, {"onset": "percent", "percent": 0.0}])
def test_wrong_input_is_refused(change):
    p = replace(plate(9, 3, 0.05, (0.2, 0, 0, 0)), **change)
    assert p.problems() and run(p) is None


def test_formula_in_the_sheet_gives_the_written_value():
    for check in run(plate(9, 3, 0.125, (3, 0.5, 0.2, 1), m=metal(10.5, 39, 13, "1230"))).cases[0].checks:
        for s in check.sheet.steps:
            if s.formula:
                assert expr.evaluate(s.formula, dict(s.values)) == s.value


def test_plastic_reduction_solves_its_equation():
    for elastic in (5.0, 200.0, 900.0):
        f = reduced(elastic, 72000, 270, 12)
        assert f == pytest.approx(eta(f, 72000, 270, 12) * elastic) and f <= elastic


def held(**more):
    return plate(8, 4, 0.04, (0.05, 0, 0, 0), **{"edges": "SSEE", "jx": 100.0, "ix": 9000.0} | more)


def test_edge_stiffener_enters_the_sheet():
    v = values(held())
    d = v["E"] * v["t"] ** 3 / 12 / (1 - v["nu"] ** 2)
    assert v["g_x"] == pytest.approx(0.5 * v["E"] / 2 / (1 + v["nu"]) * 100 / d / v["b"])
    assert v["i_x"] == pytest.approx(0.5 * 9000 / v["t"] / v["b"] ** 3)
    assert v["k_c_S"] < v["k_c"] < v["k_c_C"]
    assert v["k_c"] < values(held(shared=False))["k_c"]                                   # celá výztuha drží víc než polovina
    curved = run(held(radius=1000.0)).cases[0].checks[0]
    assert curved.sheet.values["k_c0"] == pytest.approx(v["k_c"]) and curved.state in ("ok", "bad")


def test_stiffener_that_twists_first_is_not_accepted():
    check = run(held(jx=5.0, ix=60000.0)).cases[0].checks[0]
    assert (check.state, check.rf) == ("beyond", None) and "zkroutí" in check.reason[0]
    assert check.sheet.values["k_c"] == check.sheet.values["k_c_S"]


def test_edge_stiffener_needs_its_data():
    assert held().problems() == []
    assert len(held(jx=0.0).problems()) == 1
    assert len(held(ix=0.0).problems()) == 1                                               # tlačená výztuha bez Ip
    assert held(ix=0.0, cases=(Case("s", (0, 0, 0, 5.0)),)).problems() == []
    assert len(held(edges="EESS").problems()) == 1                                         # výztuha je v druhém směru


def test_wing_panel_of_bruhn():
    """Str. C5.10 a C5.11: potah křídla v tlaku a v tlaku se smykem, kniha M.S. 1,32 a 0,69, ve třetím stavu využití tlakem 0,906."""
    t, m = 0.035, replace(metal(10.7, 39, 11.5), nu=0.3)
    cases = run(plate(15, 5, t, (0.819 * t, 0, 0, 0), (0.819 * t, 0, 0, 0.854 * t), (1.722 * t, 0, 0, 0), m=m)).cases
    first, second, third = (c.checks[0] for c in cases)
    assert second.sheet.values["F_c"] / KSI == pytest.approx(1.9, rel=0.01)
    assert second.sheet.values["F_s"] / KSI == pytest.approx(2.76, rel=0.01)
    assert (first.rf, second.rf, third.rf) == pytest.approx((2.32, 1.69, 1 / 0.906), rel=0.015)


def test_fuselage_panel_of_bruhn():
    """Str. C9.6 a C9.7. Smyk: graf C9.4 pro kloubové okraje dává k asi 12, příklad bere vetknuté (20).
    Tlak: kniha má návrhovou křivku NACA TN 1928 (7,85 ksi), program je pod nejnižšími zkouškami."""
    t, m = 0.04, replace(metal(10.7, 39, 11.5), nu=0.3)
    part = replace(plate(15.75, 5.25, t, (t, 0, 0, t), m=m), radius=20 * INCH)
    v = values(part)
    assert v["Z"] == pytest.approx(32.9, rel=0.005) and v["k_s"] == pytest.approx(12, rel=0.12)
    assert 0.5 < v["F_c"] / KSI / 7.85 < 0.56
