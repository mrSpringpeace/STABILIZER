"""Otvory mezi výztuhami: příklady Niua, kap. 13.3 a 13.4, a zkoušky prstenců NASA CR-132548."""
import math
from dataclasses import replace

import numpy as np
import pytest

from stabilizer.calc import girder, lightened
from stabilizer.calc import web as plain
from stabilizer.calc.cutout import shear
from stabilizer.calc.result import BAD, BEYOND, OK, OPEN
from stabilizer.calc.solve import solve_part
from stabilizer.model.material import Material, find
from stabilizer.model.new import new_part
from stabilizer.model.project import Case, Girder, Project

KSI, INCH, LB = 6.894757293168, 25.4, 4.4482216
FLOW = LB / INCH                                # lb/in → N/mm
NIU = Material("7075-T6 (Niu)", "sheet", "", 0.0, 0.0, 10500 * KSI, 0.33, 80 * KSI, 71 * KSI, 71 * KSI, 48 * KSI, 71 * KSI, 20, "Niu", "")


def book(q: float = 1008.0, **changed) -> Girder:
    """Str. 543: stojina 0,085 in s otvory 5 in, výztuhy L 1,1 × 1,0 × 0,125 in po 8 in."""
    size = dict(h=1.0, b1=1.1, tw=0.125, t=0.085, b=8.0, depth=13.0, length=12.6, clear=12.0, tf=0.156, pitch=0.85, d=5.0)
    part = Girder(name="N", material=NIU, skin=NIU, chord=NIU, cases=(Case("1", (q * FLOW, 0.0)),), shape="L", cap=600.0, stiff=500000.0,
                  pull=5800.0, joint=19800.0, seam=448.0, crush=430.0, modulus=10000.0, end="inner", hole="flanged", onset="percent",
                  percent=20.0, reason="zkouška", **{k: v * INCH for k, v in size.items()})
    return replace(part, **changed)


def checks(part: Girder) -> dict:
    return {c.key: c for c in girder.check(part, part.cases[0].loads, Project((part,)))}


# ── lemované otvory ─────────────────────────────────────────────────────────

def test_niu_example_with_flanged_holes():
    found = checks(book())
    v = found["collapse"].sheet.values
    assert v["F_0"] / KSI == pytest.approx(15.0, rel=0.02) and v["K_2"] == pytest.approx(0.81, abs=0.01)
    assert found["collapse"].rf == pytest.approx(1.02, abs=0.01)
    v = found["stiffness"].sheet.values
    assert v["A_m"] / INCH ** 2 == pytest.approx(0.246, abs=0.001) and v["I_m"] / INCH ** 4 == pytest.approx(0.0200, abs=0.0002)
    assert v["A_s"] / INCH ** 2 == pytest.approx(0.247, rel=0.01)
    v = found["rivets"].sheet.values
    assert v["q_R"] / FLOW == pytest.approx(2160, rel=0.002) and v["P_U"] / LB == pytest.approx(1134, rel=0.01)
    assert all(c.state == OK for c in found.values())


@pytest.mark.parametrize("slim, factor", [(127, 1.0), (100, 0.84), (94, 0.81), (89, 0.78), (80, 0.72)])
def test_factor_matches_the_readings_in_the_book(slim, factor):
    t = 8.0 / slim
    part = book(t=t * INCH, tw=max(t, 0.125) * INCH)
    assert lightened.collapse(part, 100.0, Project(())).sheet.values["K_2"] == pytest.approx(factor, abs=0.025)


def test_method_lies_between_an_unstiffened_web_and_the_net_section():
    """Výztuhy únosnost stojiny s otvory zvyšují; kde graf z knihy slibuje víc než zbylý plech, rozhodne pevnost průřezu."""
    over = 0
    for ratio in (0.4, 0.5, 0.7, 1.0):
        for d in (0.3, 0.4, 0.5, 0.6, 0.7):
            part = book(d=d * 12 * INCH, b=ratio * 12 * INCH)
            if part.problems() or lightened.outside(part):
                continue
            q = part.cases[0].loads[0]
            found = lightened.collapse(part, q, Project(())).sheet.values["q_u"]
            row = replace(new_part("web", "a", "b"), material=NIU, h=part.clear, t=part.t, b=part.b, d=part.d, hole="flanged")
            bare = plain._flanged(row, q, Project(()))
            if bare.rf:
                assert found > 1.3 * bare.sheet.values["q_u"]
            net = NIU.fsu * part.t * min(1 - part.d / part.b, 1 - part.d / part.clear)
            if found > net:
                over += 1
                assert lightened.strength(part, q, Project(())).rf < found / q
    assert over


@pytest.mark.parametrize("changed, word", [
    (dict(double=True, cut=5000.0), "z jedné strany"), (dict(d=1.0 * INCH), "D/hc"), (dict(t=0.15 * INCH, tw=0.15 * INCH), "t [mm]"),
    (dict(h=0.6 * INCH, b1=0.6 * INCH), "plochy"), (dict(skin=find("6061-T6", 2.159)), "2024"),
    (dict(tw=0.063 * INCH, h=1.6 * INCH, b1=1.6 * INCH, t=0.05 * INCH), "štíhlá")])
def test_flanged_method_keeps_to_its_range(changed, word):
    part = book(**changed)
    assert lightened.outside(part) and word in str(lightened.outside(part))
    found = checks(part)
    assert any(c.state == BEYOND for c in found.values())


def test_hole_lowers_buckling_and_loads_the_uprights():
    full, holed = checks(book(hole="", d=0.0)), checks(book())
    assert holed["onset"].sheet.values["x_cr"] < 0.5 * full["onset"].sheet.values["x_cr"]
    assert holed["crippling"].rf < full["crippling"].rf
    tiny = checks(book(d=0.62 * INCH))["onset"].sheet.values
    assert 0.9 < tiny["r_d"] <= 1


def test_rf_is_the_load_multiplier():
    for part in (book(), donut()):
        first = {k: c.rf for k, c in checks(part).items() if c.rf and c.rf < 1e5}
        more = replace(part, cases=(Case("1", (1.3 * part.cases[0].loads[0], 0.0)),))
        for key, c in checks(more).items():
            if key in first and key not in ("rivets",):
                assert c.rf == pytest.approx(first[key] / 1.3, rel=1e-3), key


def test_hole_too_large_for_the_bay_is_an_input_error():
    assert book(d=7.5 * INCH).problems() and book(d=0.0).problems() and not book().problems()
    assert donut(ring=2.1 * INCH).problems() and donut(ring_t=0.0).problems() and not donut().problems()


# ── prstenec ────────────────────────────────────────────────────────────────

def donut(q: float = 1500.0, **changed) -> Girder:
    plain_ring = dict(hole="ring", d=4 * INCH, ring=1.6 * INCH, ring_t=0.125 * INCH, hold=60000.0)
    return book(q, **{**plain_ring, **changed})


def test_niu_example_with_a_ring():
    """Str. 547: q = 2 483 lb/in, D = 5 in, W = 2,06 in → tr + t = 0,31 in, nýty 19 070 lb."""
    part = book(2483.0, b=10 * INCH, clear=12 * INCH, d=5 * INCH, hole="ring", ring=2.05 * INCH, ring_t=0.225 * INCH, hold=8 * 2720 * LB)
    c = lightened.ring(part, part.cases[0].loads[0], Project(()))
    v = c.sheet.values
    assert v["RF_r"] == pytest.approx(1.0, abs=0.03)
    assert v["P_R"] / LB == pytest.approx(19070, rel=0.002) and v["RF_n"] == pytest.approx(1.14, abs=0.005)


def test_ring_buckling_is_below_the_nasa_tests():
    """Deska 10 × 10 × 0,063 in s otvorem 4 in, lepený prstenec z jedné strany; bez otvoru 5 400 lb."""
    whole = shear(1.0, 0.05, 0.05, 0.025, "C", False, 0.3).k
    for width, load in ((0.2, 9100), (0.0828, 5000)):
        found = shear(1.0, 0.4, 0.4, 0.2, "C", False, 0.3, ring=(width, 1.0)).k
        assert 0.4 * load / 5400 < found / whole < load / 5400
    bare = shear(1.0, 0.4, 0.4, 0.2, "C", False, 0.3).k
    assert found > 1.1 * bare


def test_ring_mesh_is_fine_enough():
    for ring in ((0.16, 1.5), (0.1, 0.8)):
        coarse, fine = (shear(0.8, 0.4, 0.4, 0.2, "S", False, 0.33, *size, ring=ring).k for size in ((8, 6), (12, 12)))
        assert coarse == pytest.approx(fine, rel=0.03)


def test_ring_restores_buckling_but_never_beyond_the_plain_web():
    thin, thick = (checks(donut(ring_t=t * INCH))["onset"].sheet.values for t in (0.03, 0.2))
    assert thin["r_d"] < thick["r_d"] <= 1


def test_ring_needs_its_rivets():
    found = checks(donut(hold=0.0))
    assert found["ring"].state == OPEN and "N." in str(found["ring"].reason) and math.isfinite(found["ring"].sheet.values["P_R"])
    assert checks(donut(hold=1000.0))["ring"].state == BAD
    assert checks(donut(ring=1.2 * INCH))["ring"].state == BEYOND


def test_part_is_never_green_with_an_unassessed_hole():
    for part in (book(d=1.0 * INCH), donut(hold=0.0), donut(ring=1.2 * INCH)):
        assert solve_part(Project((part,)), part).state in (BEYOND, OPEN, BAD)
    assert np.isfinite(checks(donut())["web"].rf)


def test_missing_rivet_strength_stays_open_at_the_limit():
    """RF o 2e-13 pod jednou se bere jako vyhovující, chybějící únosnost nýtů proto musí zůstat otevřená."""
    part = replace(new_part("girder", "G", "A"), onset="percent", percent=40, hole="ring", d=34, ring=15.25, ring_t=1, hold=0, seam=200,
                   joint=5000, pull=3000, crush=200, modulus=1000, end="post", post=300, post_out=30000, post_in=30000, post_w=1500,
                   post_crush=200, cases=(Case("S", (95.593782, 0)),))
    assert not part.problems()
    found = {c.key: c for c in solve_part(Project((part,)), part).cases[0].checks}
    assert found["ring"].state == "open"
