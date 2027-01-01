"""Vyztužený panel: příklad Niua na str. 612 a 633–638, vzorec ze zkoušek NACA TN 3785 a chování."""
import math
from dataclasses import replace

import numpy as np
import pytest
from scipy.optimize import brentq

from stabilizer.calc import general
from stabilizer.calc import panel as pn
from stabilizer.calc.beamcolumn import moments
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


def checks(part: Panel, flow: float = 100.0, shear: float = 0.0, air: float = 0.0, **rules) -> dict:
    part = replace(part, cases=(Case("S", (flow, shear, air)),))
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
                    if not replace(part, cases=(Case("S", (1.0, 0.0, 0.0)),)).problems():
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


TESTED = {0.4: (12.8, 1.68, 4.9), 0.79: (8.2, 1.97, 6.36), 1.0: (6.7, 1.9, 5.99)}    # tw/ts: bA/tw, d/ts, p/ts, NACA TN 2435, tab. 4, 7, 8


def langley(ratio: float, high: float, wide: float, length: float) -> Panel:
    """Panel 75S-T6 s lisovanými výztuhami Z podle NACA TN 2435: tw/ts, H/tw, bs/ts a L/√c v palcích, potah 0,064 in, c = 3,75."""
    t, foot, d, pitch = 0.064 * INCH, *TESTED[ratio]
    tw, e = ratio * t, 10.5e3 * KSI
    bar, sheet = (replace(find("7075-T6", 1.6), low=0.0, e=e, fcy=f * KSI, core=f * KSI) for f in (79.0, 74.4))
    return replace(ZED, material=bar, skin=sheet,
                   h=high * tw, b1=(0.4 * (high - 1) + 0.5) * tw, b2=(foot + 0.5) * tw, tw=tw, t=t, b=wide * t,
                   length=length * math.sqrt(3.75) * INCH, c=3.75, d=d * t, pitch=pitch * t, pull=1e6, offset=0.0)


def mean(part: Panel, flow: float) -> float:
    """Průměrné napětí v ksi z toku na jednotku šířky."""
    return flow / (part.section.area / part.b + part.t) / KSI


@pytest.mark.parametrize("high, wide, buckled", [(21, 39, 28.5), (26, 49, 17.2), (31, 59, 12.3), (28.5, 53.5, 14.5)])
def test_solved_panel_of_naca_tn_2435(high, wide, buckled):
    """Str. 6 až 9 a obr. 20: 3 kips/in, L/√c = 20 in, průměrné napětí při zhroucení 29 až 30 ksi."""
    part = langley(0.79, high, wide, 20.0)
    found = checks(part)
    assert 0.81 * 30 < mean(part, found["column"].sheet.values["N_c"]) < 1.11 * 29.2
    assert 0.88 * buckled < mean(part, found["onset"].sheet.values["x_cr"] * 100) < buckled


@pytest.mark.parametrize("ratio, high, wide, length, tested", [
    (0.4, 21, 25, 11.8, 14.7), (0.4, 31, 23, 12.8, 29.0), (0.4, 31, 23, 10.5, 35.3), (0.4, 41, 24, 21.1, 22.7), (0.4, 41, 20, 11.9, 36.0),
    (0.79, 16, 28, 16.2, 30.5), (0.79, 26, 48, 25.3, 25.2), (0.79, 26, 27, 22.9, 36.0), (0.79, 26, 25, 18.6, 42.0),
    (1.0, 16, 32, 17.1, 42.7), (1.0, 26, 49, 32.0, 27.0), (1.0, 26, 37, 25.6, 37.5), (1.0, 36, 53, 36.5, 27.7)])
def test_panels_in_compression_against_naca_tn_2435(ratio, high, wide, length, tested):
    """Body odečtené z obr. 13, 16 a 17. Bez opory potahu vycházela dlouhým panelům až pětina."""
    part = langley(ratio, high, wide, length)
    assert 0.78 < mean(part, checks(part)["column"].sheet.values["N_c"]) / tested < 1.15 and not part.notes()


def test_tall_stringers_close_together_get_a_warning():
    """Zkušební panel se šesti výztuhami a volnými okraji se zkroutil celý: 27,3 ksi proti 38."""
    part = langley(0.79, 26, 15, 25.0)
    assert mean(part, checks(part)["column"].sheet.values["N_c"]) > 1.3 * 27.3
    assert any("zkroutit" in text[0] for text in part.notes())


def test_skin_holds_the_stringer_only_as_much_as_it_can():
    thick = {t: checks(replace(ZED, length=500.0, t=t))["column"].sheet.values for t in (0.8, 1.6, 3.2)}
    assert thick[0.8]["F_d"] < thick[1.6]["F_d"] < thick[3.2]["F_d"]
    sparse = checks(replace(ZED, length=500.0, pitch=2 * ZED.b))["column"].sheet.values
    assert sparse["k_f"] == pytest.approx(thick[1.6]["k_f"] / 4) and sparse["F_d"] < thick[1.6]["F_d"]
    v = thick[1.6]
    assert v["k_f"] == pytest.approx(2 * ZED.skin.e * 1.6 ** 3 / 12 / (1 - ZED.skin.nu ** 2) / ZED.b)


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
                                {"cm": 0.5}, {"cs": 5.0}, {"length": 0.0},
                                {"shape": "own", "walls": ((0.0, 0.0, 0.0, 30.0, 1.6), (0.0, 30.0, 15.0, 30.0, 1.6))}])
def test_impossible_inputs_are_reported(kw):
    assert replace(ZED, cases=(Case("S", (1.0, 0.0, 0.0)),), **kw).problems()


# ── tlak na potah ───────────────────────────────────────────────────────────

def _beam(c: float, mu: float, n: int = 4000) -> tuple[float, float]:
    """Totéž konečnými diferencemi: E·I = w = L = 1, pružina na koncích podle c."""
    from scipy.linalg import solve_banded
    x, h = np.linspace(0, 1, n + 1), 1 / n
    limit = math.pi * math.sqrt(c) / 2
    spring = -2 * limit / math.tan(limit)

    def shape(q: float, end: float) -> np.ndarray:
        band = np.zeros((3, n - 1))
        band[0, 1:] = band[2, :-1] = 1 / h ** 2
        band[1] = -2 / h ** 2 + mu
        out = np.zeros(n + 1)
        out[1:-1] = solve_banded((1, 1), band, -(q * x * (1 - x) / 2 - end)[1:-1])
        return out
    load, turn = shape(1, 0), shape(0, 1)
    slope = [(-3 * s[0] + 4 * s[1] - s[2]) / 2 / h for s in (load, turn)]
    end = spring * slope[0] / (1 - spring * slope[1])
    return 0.125 - end + mu * (load + end * turn)[n // 2], end


@pytest.mark.parametrize("c, mu", [(1.5, 5), (2, 9.63), (3.5, 0.5), (3.5, 24)])
def test_beam_column_against_finite_differences(c, mu):
    assert moments(c, mu) == pytest.approx(_beam(c, mu), rel=1e-4)


def test_beam_column_known_cases():
    assert moments(1, 0) == pytest.approx((1 / 8, 0)) and moments(4, 0) == pytest.approx((1 / 24, 1 / 12))
    assert moments(2, 9.63)[0] == pytest.approx(0.149, rel=0.01)              # Niu, str. 639 a 640
    assert moments(3.5, 9.1)[1] == pytest.approx(0.1, rel=0.02)
    assert math.isinf(moments(2, 2 * math.pi ** 2)[0])


NIU_AIR = 50 / 5.08 * KSI                                                     # w = 50 lb/in na výztuhu, v kPa


def test_niu_panel_with_pressure():
    carried = brentq(lambda flow: checks(JAY, flow, air=NIU_AIR)["bending"].rf - 1, 500, 1900)
    assert carried / FLOW == pytest.approx(9434, rel=0.03)                    # str. 640
    v = checks(JAY, carried, air=NIU_AIR)["bending"].sheet.values
    assert v["x_a"] < v["x_b"]                                                # rozhoduje potah uprostřed jako v knize
    assert v["s_a"] == pytest.approx(v["F_p"], rel=1e-6) and v["s_b"] == pytest.approx(v["F_v"], rel=1e-6)


def test_pressure_side_and_vanishing_pressure():
    part = replace(ZED, length=400.0)
    out, suck = checks(part, 100.0, air=20.0)["bending"], checks(part, 100.0, air=-20.0)["bending"]
    assert out.rf != pytest.approx(suck.rf, rel=1e-3)
    none = checks(part, 100.0, air=1e-6)
    assert none["bending"].rf <= none["column"].rf * 1.01
    assert none["onset"].sheet.values["x_cr"] == pytest.approx(checks(part, 100.0)["onset"].sheet.values["x_cr"], rel=0.01)
    found = [checks(part, 100.0, air=p)["bending"].rf for p in (1.0, 10.0, 30.0)]
    assert found[0] > found[1] > found[2]


@pytest.mark.parametrize("flow", [0.0, 1e-3, -1e-3])
def test_pressure_alone_is_continuous(flow):
    base = checks(replace(ZED, length=400.0), 0.0, air=30.0)
    now = checks(replace(ZED, length=400.0), flow, air=30.0)
    assert now["bending"].rf == pytest.approx(base["bending"].rf, rel=1e-3) and "column" not in base


def test_suction_pulls_the_rivets():
    assert checks(ZED, air=-60.0)["wrinkling"].sheet.values["Q"] == pytest.approx(0.06 * 80 * 16)
    weak = replace(ZED, pull=300.0)
    assert checks(weak, air=-60.0)["wrinkling"].rf < checks(weak, air=60.0)["wrinkling"].rf


# ── smyk ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("theta, wanted", [(1, 13.17), (2, 10.8), (3, 9.95), (5, 9.25), (10, 8.7), (20, 8.4), (40, 8.25), (1e4, 8.125)])
def test_wide_orthotropic_plate_in_shear(theta, wanted):
    assert general.buckling(1, 1, 1 / theta, 1, 0, 1) / 4 == pytest.approx(wanted, rel=0.004)      # Timoshenko, Gere


@pytest.mark.parametrize("d", [1, 0.1, 0.01, 0.001])
def test_parabola_is_on_the_safe_side(d):
    push, shear = general.buckling(1, d, d, 1, 1, 0), general.buckling(1, d, d, 1, 0, 1)
    assert push == pytest.approx(math.pi ** 2, rel=1e-3)                      # široký prut
    for share in (0.1, 0.3, 1, 3, 10):
        x = general.buckling(1, d, d, 1, push, share * shear)
        assert x + (x * share) ** 2 > 1


def test_shear_with_compression():
    part = replace(ZED, b=60.0, length=300.0, skin=find("2024-T3", 2.0), t=2.0)
    alone, both = checks(part, 0.0, 40.0), checks(part, 100.0, 40.0)
    assert list(alone) == ["onset", "shear", "strength"] and "shear" not in checks(part)
    assert both["shear"].rf < alone["shear"].rf and both["shear"].rf < both["column"].rf
    assert checks(part, 100.0, -40.0)["shear"].rf == both["shear"].rf
    v = checks(part, 100.0, 40.0, 20.0)["onset"].sheet.values
    assert v["x_i"] == pytest.approx(v["x_cr"], rel=1e-6)
    assert both["onset"].sheet.values["x_cr"] > v["x_cr"]


def test_general_buckling_of_a_shallow_panel():
    part = replace(ZED, h=8.0, b1=9.0, length=600.0, b=40.0)
    v = checks(part, 0.0, 5.0)["shear"].sheet.values
    d1, d2 = part.material.e * v["I"] / part.b, part.skin.e * part.t ** 3 / 12 / (1 - part.skin.nu ** 2)
    assert v["N_g"] == pytest.approx(general.buckling(d1, d2, d2, 600.0, 0, 1), rel=1e-6)
    assert v["N_g"] < v["F_s"] * part.t and v["x_g"] == pytest.approx(v["N_g"] / 5)


def test_shear_after_skin_buckling_needs_the_rib():
    part = replace(ZED, t=1.0, b=150.0, skin=find("2024-T3", 1.0))
    found = checks(part, 60.0, 10.0)["shear"]
    assert found.state == OPEN and found.rf is None
    assert checks(replace(part, rib=300.0, rivets="universal"), 60.0, 10.0)["shear"].rf > 0


def test_shear_reserve_does_not_jump_at_skin_buckling():
    part = replace(ZED, rib=300.0, rivets="universal")
    x = checks(part, 20.0, 40.0)["onset"].sheet.values["x_cr"]
    low, high = (checks(part, 20.0 * s, 40.0 * s) for s in (0.99 * x, 1.01 * x))
    assert low["shear"].rf * 0.99 == pytest.approx(high["shear"].rf * 1.01, rel=1e-3) and low["skin"].state == "ok"
    bare = checks(replace(part, rib=0.0), 20.0 * 0.99 * x, 40.0 * 0.99 * x)["shear"]
    assert 1 < bare.rf < 1.02                                   # bez plochy žebra rezerva končí na vyboulení
