"""Zakřivený vyztužený panel: příklady NACA TN 2661, zkoušky válců NACA TN 2662, Niu, str. 515, a chování."""
import math
from dataclasses import replace

import pytest

from stabilizer.calc import curved, general
from stabilizer.calc import panel as pn
from stabilizer.calc import tension as dt
from stabilizer.calc.result import BEYOND, OPEN
from stabilizer.calc.solve import solve_part
from stabilizer.model.material import find
from stabilizer.model.project import Case, Panel, Project

KSI, INCH, LB = 6.894757293168, 25.4, 4.448222
RING = 2 * math.pi * 15 * INCH
# t, AST, ARG [in], krut [in·kips] a tlak [kips] při porušení; NACA TN 2662, kap. 5, dvanáct výztuh Z
FIVE = ((0.0253, 0.0925, 0.251, 388.0, 0.0), (0.0260, 0.0916, 0.254, 0.0, 42.0), (0.0248, 0.0918, 0.254, 255.9, 26.4),
        (0.0250, 0.0915, 0.257, 129.6, 34.6), (0.0248, 0.0915, 0.257, 303.0, 13.5))
SIDE = Panel(name="T", material=find("2024-T3", 1.2), skin=find("2024-T3", 1.0), cases=(), shape="Z", h=25.0, b1=18.0, tw=1.2, length=400.0,
             t=1.0, b=140.0, c=2.0, pitch=18.0, d=4.0, pull=3200.0, radius=900.0, rib=150.0, hoop=16.0, onset="limit")


def checks(part: Panel, flow: float, shear: float, air: float = 0.0) -> dict:
    part = replace(part, cases=(Case("S", (flow, shear, air)),))
    assert not part.problems(), part.problems()
    return {c.key: c for c in solve_part(Project((part,), ultimate=True), part).cases[0].checks}


def torque(kips: float, radius: float, pitch: float) -> float:
    """Smykový tok z krutu na mnohoúhelníku mezi výztuhami, NACA TN 2661, kap. 9.2."""
    return kips * 1e3 * LB * INCH / (2 * math.pi * (radius * INCH) ** 2 * (1 - (pitch / radius) ** 2 / 6))


def cylinder(t: float, stringer: float, ring: float) -> Panel:
    return replace(SIDE, h=25.4, b1=19.05, tw=stringer / 2.42 * INCH, t=t * INCH, b=RING / 12, length=15 * INCH, c=4.0, d=3.2,
                   radius=15 * INCH, rib=ring * INCH ** 2)


# ── NACA ────────────────────────────────────────────────────────────────────

def test_naca_example_in_torsion():
    field = dt.Field(10.6e3, 0.32, 10.6e3, 10.6e3, 0.660, 0.465, (7.87 / 15) ** 2 / 24)
    k = dt.factor(11.36 / 3.5, 300 * 0.0253 / 7.87)
    tan = field.tangent(k, tau=11.36)
    assert k == pytest.approx(0.63, abs=0.005) and tan == pytest.approx(0.535, rel=0.005)
    assert k * 11.36 / tan / (0.465 + 0.5 * (1 - k)) == pytest.approx(20.6, rel=0.01)          # měřeno 20,2
    assert k * 11.36 * tan / (0.660 + 0.5 * (1 - k)) == pytest.approx(4.54, rel=0.015)


def test_naca_example_with_compression():
    field = dt.Field(10.6e3, 0.32, 10.6e3, 10.6e3, 0.660, 0.465, (7.87 / 15) ** 2 / 24)
    tan = field.tangent(0.59, 1.0, 0.878, 8.86, 10.55)
    assert tan == pytest.approx(0.544, rel=0.01)
    assert 0.59 * 8.86 / tan / (0.465 + 0.205 * 0.878) == pytest.approx(14.9, rel=0.01)


@pytest.mark.parametrize("t, radius, length, pitch, wanted", [
    (0.0248, 15.04, 15, 7.87, 3.36), (0.0265, 15.02, 15, 7.86, 3.74), (0.0393, 15.03, 15, 7.87, 6.04), (0.0428, 15.04, 15, 7.87, 7.16),
    (0.0260, 15.03, 45, 7.87, 2.84), (0.0400, 15.04, 21, 5.25, 7.88), (0.0250, 15.02, 5, 4.72, 6.54)])
def test_skin_buckling_of_the_naca_cylinders(t, radius, length, pitch, wanted):
    """Teorie bez snížení souhlasí s tabulkou 8 do 10 %, program pak přínos zakřivení ještě dělí 1,16."""
    z = pitch ** 2 / radius / t * math.sqrt(1 - 0.32 ** 2)
    found = curved.buckling(length / pitch, z, 0.0, 1.0).factor * math.pi ** 2 * 10600 / 12 / (1 - 0.32 ** 2) * (t / pitch) ** 2
    assert found == pytest.approx(wanted, rel=0.1)


@pytest.mark.parametrize("t, stringer, ring, turn, push", FIVE)
def test_cylinders_in_torsion_and_compression_fail_above_the_prediction(t, stringer, ring, turn, push):
    """Skutečné zatížení při porušení je 1,5 až 2,2násobek vypočteného: dovolené hodnoty jsou dolní meze a složky se sčítají."""
    part = cylinder(t, stringer, ring)
    assert part.section.area == pytest.approx(stringer * INCH ** 2, rel=0.01)
    found = checks(part, push * 1e3 * LB / RING, torque(turn, 15, RING / 12 / INCH))
    rf = min(c.rf for c in found.values() if c.track == "ultimate")
    assert 1.45 < 1 / rf < 2.2


@pytest.mark.parametrize("t, radius, length, pitch, stringer, ring, turn", [
    (0.0248, 15.04, 15, 7.87, 0.230, 0.197, 669),
    (0.0393, 15.03, 15, 7.87, 0.335, 0.320, 1261), (0.0250, 15.02, 5, 4.72, 0.192, 0.246, 972)])
def test_torn_skin_of_the_naca_cylinders(t, radius, length, pitch, stringer, ring, turn):
    part = replace(SIDE, h=45.0, b1=25.0, tw=stringer * INCH ** 2 / 90, t=t * INCH, b=pitch * INCH, length=length * INCH, c=4.0,
                   radius=radius * INCH, rib=ring * INCH ** 2)                                 # na potah má vliv jen plocha výztuhy
    assert 1.1 < 1 / checks(part, 0.0, torque(turn, radius, pitch))["skin"].rf < 1.45


def test_general_instability_curve():
    """Nižší z obou přímek na obr. 34, nikdy neklesá a nad koncem grafu neroste."""
    sizes = [n * 1e-5 for n in range(1, 120)]
    values = [dt.general(s) / KSI for s in sizes]
    assert values == sorted(values) and values[-1] == 20
    assert dt.general(2e-4) / KSI == pytest.approx(6.2, abs=0.1) and dt.general(6e-4) / KSI == pytest.approx(14.9, abs=0.2)


# ── Niu, str. 515 ───────────────────────────────────────────────────────────

def test_niu_factor_and_moment():
    assert dt.factor(6.55, 300 * 0.05 / 76 * 2) == pytest.approx(0.63, abs=0.01)
    part = replace(SIDE, t=0.05 * INCH, b=6 * INCH, length=20 * INCH, radius=76 * INCH)
    v = checks(part, 0.0, 96.0)["shear"].sheet.values
    assert v["M_t"] * 1000 == pytest.approx(v["k"] * v["tau"] * part.t * part.b * part.length ** 2 * v["T"] / 24 / part.radius)
    moment = 0.63 * 11000 * 6 * 0.05 * 20 ** 2 / 24 / 76                                      # kniha 456 in·lb
    assert moment == pytest.approx(456, rel=0.01)


# ── chování ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("length, radius", [(100.0, 1000.0), (100.0, 300.0), (300.0, 1000.0)])
def test_shell_term_against_the_curved_plate(length, radius):
    """Plech bez výztuh: široký panel se musí shodnout s řešením zakřivené desky."""
    e, nu, t = 71000.0, 0.33, 1.0
    d = e * t ** 3 / 12 / (1 - nu * nu)
    shell = general.Shell(1 / radius, 1 / e / t, 1 / e / t, 2 / e / t)
    wide = 6 * length
    plate = curved.buckling(1 / 6, wide ** 2 / radius / t * math.sqrt(1 - nu * nu), 0.0, 1.0).factor * math.pi ** 2 * d / wide ** 2
    found = general.buckling(d, d, d, length, 0.0, 1.0, shell)
    assert 0.96 * plate < found <= plate * 1.001


def test_large_radius_is_the_flat_panel():
    flat, bowed = (checks(replace(SIDE, radius=r), 20.0, 30.0) for r in (0.0, 1e8))
    for key in ("onset", "column", "shear", "skin"):
        assert bowed[key].rf == pytest.approx(flat[key].rf, rel=1e-3)
    assert "overall" in bowed and "overall" not in flat


def test_curvature_delays_buckling_and_bends_the_stringer():
    flat, bowed = (checks(replace(SIDE, radius=r), 0.0, 60.0) for r in (0.0, 900.0))
    assert bowed["onset"].sheet.values["x_cr"] > 1.2 * flat["onset"].sheet.values["x_cr"]
    v = bowed["shear"].sheet.values
    assert v["T"] < flat["shear"].sheet.values["T"] and v["s_1"] > 0 and v["s_2"] > 0


def test_floating_frames_support_less():
    tied, loose = (checks(replace(SIDE, floating=f), 0.0, 60.0) for f in (False, True))
    a, b = tied["shear"].sheet.values, loose["shear"].sheet.values
    assert b["F_s"] < a["F_s"] and b["s_z"] > a["s_z"] and b["M_z"] > 0 and "M_z" not in a
    assert b["s_t"] > a["s_t"] and loose["onset"].rf < tied["onset"].rf      # špička napětí ve výztuze ale u plovoucích není


def test_reserve_is_a_load_factor():
    first = checks(SIDE, 20.0, 45.0)
    for key in ("shear", "skin"):
        x = first[key].rf
        assert checks(SIDE, 20.0 * x, 45.0 * x)[key].rf == pytest.approx(1, rel=1e-6)
        assert checks(SIDE, 20.0 * x, 45.0 * x)[key].sheet.values["U"] == pytest.approx(1, rel=1e-6)


def test_frame_radius_of_gyration_is_asked_for():
    found = checks(replace(SIDE, hoop=0.0), 0.0, 60.0)["overall"]
    assert found.state == OPEN
    need = found.reason[1]["r"]
    assert checks(replace(SIDE, hoop=need + 0.01), 0.0, 60.0)["overall"].rf == pytest.approx(1, abs=0.02)


def test_outside_the_tests_is_not_judged():
    assert checks(SIDE, 20.0, 30.0, 10.0)["onset"].state == BEYOND
    assert checks(replace(SIDE, radius=200.0), 0.0, 90.0)["shear"].state == BEYOND                # méně než dvanáct výztuh po obvodu
    assert checks(replace(SIDE, rib=0.0), 0.0, 60.0)["shear"].state == OPEN
    assert replace(SIDE, radius=60.0).problems() and replace(SIDE, hoop=-1.0).problems()
    assert 7.87 / 15.03 < pn.DENSE


def test_fuselage_of_bruhn():
    """Str. C11.38 až C11.40: k 0,75, přídavek ve výztuze 6,09 a v přepážce 7,61 ksi, ohyb výztuhy 299 lb·in, dovolené při vlnách 24,9 ksi.
    Kniha udává jen plochu a moment setrvačnosti výztuhy, rozměry Z jsou zvolené tak, aby vyšly stejně."""
    metals = {k: replace(find("2024-T3", t), e=10600 * KSI, nu=0.3) for k, t in (("material", 1.2), ("skin", 0.8))}
    part = replace(SIDE, **metals, h=0.955 * INCH, b1=1.375 * INCH, tw=0.05 * INCH, t=0.032 * INCH, length=15 * INCH, b=7.25 * INCH, c=4.0,
                   radius=30 * INCH, rib=0.2 * INCH ** 2)
    assert part.section.area == pytest.approx(0.18 * INCH ** 2, rel=0.005)
    v = checks(part, 20.4e3 * 0.18 / 7.25 * LB / INCH, 192 * LB / INCH)["shear"].sheet.values
    assert v["k"] == pytest.approx(0.75, rel=0.05) and v["F_s"] / KSI == pytest.approx(3.14, rel=0.09)
    assert v["s_t"] / KSI == pytest.approx(6.09, rel=0.02) and v["s_z"] / KSI == pytest.approx(7.61, rel=0.13)
    assert v["M_t"] * 1e3 / (LB * INCH) == pytest.approx(299, rel=0.1) and v["F_0"] / KSI == pytest.approx(24.9, rel=0.04)
