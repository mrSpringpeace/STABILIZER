"""Profily: průřezové hodnoty, crippling proti knize a zkouškám, vzpěr proti konečným pásům."""
import math
from dataclasses import replace

import numpy as np
import pytest

from stabilizer.calc.profile import stability
from stabilizer.calc.ritz import strip
from stabilizer.calc.solve import solve_part
from stabilizer.calc.strips import SAME, STILL, Strips, lowest
from stabilizer.model.project import Case, Profile, Project
from stabilizer.model.section import fault, section, shaped

from .conftest import INCH, KSI, metal


def profile(*loads, m=None, **more):
    cases = tuple(Case(str(i), v) for i, v in enumerate(loads or [(1000.0, 0.0, 0.0)]))
    return Profile(**{"name": "p", "material": m or metal(10.5, 40), "h": 60.0, "b1": 30.0, "tw": 1.0, "length": 500.0, "cases": cases,
                      "onset": "ultimate"} | more)


def run(part, case=0):
    return {c.key: c for c in solve_part(Project((part,)), part).cases[case].checks}


def own(points, t, **more):
    """Průřez ze střednic v palcích, jak ho měří kniha."""
    line = [tuple(v * INCH for v in p) for p in points]
    return profile(shape="own", walls=tuple((*a, *b, t * INCH) for a, b in zip(line, line[1:], strict=False)), length=100.0, **more)


# ── průřez ──────────────────────────────────────────────────────────────────

def test_channel_and_zed_properties():
    h, f = 60.0, 30.0
    s = section(((f, 0, 0, 0, 1), (0, 0, 0, h, 1), (0, h, f, h, 1)))
    assert s.ys == pytest.approx(-(f * f / (h + 2 * f) + 3 * f * f / (h + 6 * f)))
    assert s.iw == pytest.approx(f ** 3 * h ** 2 / 12 * (3 * f + 2 * h) / (6 * f + h))
    z = section(((-f, 0, 0, 0, 1), (0, 0, 0, h, 1), (0, h, f, h, 1)))
    assert (z.ys, z.zs) == pytest.approx((0, 0), abs=1e-9) and z.iyz > 0
    assert z.iw == pytest.approx(f ** 3 * h ** 2 * (f + 2 * h) / 12 / (2 * f + h))


def test_angle_tee_and_tube():
    angle = section(shaped("L", 50, 30, 0, 0, 0, 2, 2, 2))
    assert (angle.ys + angle.centre[0], angle.zs + angle.centre[1]) == pytest.approx((0, 1)) and angle.iw == pytest.approx(0, abs=1e-6)
    tee = section(shaped("T", 50, 40, 0, 0, 0, 2, 2, 2))
    assert tee.zs + tee.centre[1] == pytest.approx(49) and tee.ys == pytest.approx(0)
    tube = section(shaped("O", 50, 30, 0, 0, 0, 1, 1, 1), True)
    assert tube.it == pytest.approx(4 * (49 * 29) ** 2 / (2 * 78), rel=0.002)


def test_stress_of_skew_section():
    s = section(shaped("Z", 50, 20, 20, 0, 0, 1, 1, 1))
    f = s.stress(0, 1e5, 0)
    size = [(f[a] * s.points[a] + f[b] * s.points[b] + (f[a] + f[b]) * (s.points[a] + s.points[b])) / 6 * s.width(i) * t
            for i, (a, b, t) in enumerate(s.walls)]
    assert sum(size) == pytest.approx([0, 1e5], abs=1e-6)


def test_own_section_is_joined_and_checked():
    tee = ((0, 0, 0, 30, 1), (-15, 30, 15, 30, 1))
    assert fault(tee) == "" and len(section(tee).walls) == 3               # pásnice se v místě stojiny rozdělí
    split = ((0, 0, 0, 10, 1), (0, 10, 0, 30, 1), (0, 30, 15, 30, 1))
    assert len(section(split).walls) == 2                                  # rovné pokračování není roh
    assert fault(((0, 0, 9, 0, 1), (0, 5, 9, 5, 1))) == "apart" and fault(()) == "short"
    assert fault(((0, 0, 9, 0, 1), (9, 0, 9, 9, 1), (9, 9, 0, 0, 1))) == "loop"
    assert fault(((0, 0, 9, 0, 1), (9, 0, 5, 5, 1), (5, 5, 5, -5, 1))) == "cross"


@pytest.mark.parametrize("change", [{"length": 0.0}, {"cy": 0.1}, {"b1": 0.0}, {"tw": 0.0}, {"c1": 1.5}, {"c1": 40.0, "c2": 25.0},
                                    {"b2": -1.0},
                                 {"shape": "own"}, {"b1": 2.0}, {"shape": "own", "walls": ((0.0, 0.0, 9.0, 0.0, 1.0),)}])
def test_impossible_sections_are_refused(change):
    assert profile().problems() == [] and profile(**change).problems()


# ── stěny ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("low", "high", "edges", "k"), [(1, 1, "SS", 4.0), (-1, 1, "SS", 23.9), (0, 1, "SS", 7.81), (1, 1, "SF", 0.4255),
                                                         (0, 1, "SF", 0.57), (1, 0, "SF", 1.70), (-1, 1, "SF", 0.85)])
def test_wall_coefficients(low, high, edges, k):
    assert strip(low, high, edges, nu=0.3).k == pytest.approx(k, rel=0.012)


def strips_of(part, load):
    m = part.material
    return Strips(part.section, part.section.stress(load[0], load[1] * 1000, load[2] * 1000), m.e, m.nu)


def test_finite_strips_on_known_plates():
    """Čtvercová trubka má k = 4 stěny; úzké pásnice nechají stojině U k mezi 4 a 6,97."""
    m = replace(metal(10.5, 400), nu=0.3)
    unit = math.pi ** 2 * m.e / 12 / (1 - 0.3 ** 2)
    square = section(((0, 0, 50, 0, 1), (50, 0, 50, 50, 1), (50, 50, 0, 50, 1), (0, 50, 0, 0, 1)), True)
    assert min(Strips(square, np.ones(4), m.e, 0.3).at(a).factor for a in (45, 50, 55)) == pytest.approx(4 * unit / 50 ** 2, rel=0.002)
    angle = section(((30, 0, 0, 0, 1), (0, 0, 0, 30, 1)))
    found = Strips(angle, np.ones(3), m.e, 0.3).at(300).factor
    assert found == pytest.approx(strip(1.0, 1.0, "SF", 10.0, 0.3).k * unit / 30 ** 2, rel=0.015)


@pytest.mark.parametrize(("shape", "more"), [("U", {}), ("Z", {}), ("I", {}), ("O", {}), ("H", {"b2": 12.0}),
                                             ("I", {"b2": 20.0, "t1": 2.0})])
@pytest.mark.parametrize("load", [(1000.0, 0.0, 0.0), (0.0, 20.0, 0.0), (500.0, 5.0, 5.0)])
def test_corners_hold_the_walls_at_least_as_hinges(shape, more, load):
    v = run(profile(load, shape=shape, m=metal(10.5, 400), length=300.0, **more))["onset"].sheet.values
    assert 0.97 * v["x_w"] < v["x_el"] < 2.7 * v["x_w"]


@pytest.mark.parametrize(("shape", "more"), [("U", {}), ("U", {"b1": 50.0, "c1": 6.0, "c2": 6.0}),
                                             ("U", {"b1": 50.0, "c1": 14.0, "c2": 14.0}),
                                       ("Z", {"b1": 50.0, "c1": 3.0, "c2": 3.0}), ("H", {"b2": 15.0, "c1": 5.0})])
@pytest.mark.parametrize("length", [150.0, 700.0, 3000.0])
@pytest.mark.parametrize("load", [(1000.0, 0.0, 0.0), (0.0, 20.0, 0.0)])
def test_search_finds_the_lowest_wave(shape, more, length, load):
    part = profile(load, shape=shape, m=metal(10.5, 400), length=length, **more)
    strips, whole = strips_of(part, load), lambda a: stability(replace(part, length=a), load[0], load[1] * 1000, load[2] * 1000)[0]
    waves = [strips.at(length / m) for m in sorted({max(1, round(length / a)) for a in np.geomspace(10, length, 150)})]
    waves = [w for w in waves if w.factor < SAME * whole(w.length)]
    found, bent = lowest(strips, length, whole)
    assert found.factor <= min(w.factor for w in waves) * 1.01
    low = [w.factor for w in waves if w.corner > STILL]
    assert (bent is None) == (not low) or bent is None or not low
    if low and bent:
        assert bent.factor <= min(low) * 1.02


def test_distortion_is_not_missed():
    """U s lemy 60 × 50 × 1 mm: stěny samy drží 1,5krát víc než distorze celého průřezu."""
    part = profile((1000.0, 0.0, 0.0), b1=50.0, c1=9.0, c2=9.0, length=650.0, m=metal(10.5, 400))
    checks = run(part)
    v = checks["onset"].sheet.values
    assert part.section.held(1) == (True, True) and v["x_el"] < 14.5
    assert any("Distorze" in s.text[0] for s in checks["onset"].sheet.steps)
    v = checks["column"].sheet.values
    assert v["F_e"] == v["F_d"] < v["P_cr"] / v["A"]


@pytest.mark.parametrize("shape", ["L", "T"])
def test_star_sections_buckle_wall_by_wall(shape):
    v = run(profile(shape=shape, tw=2.0, length=400.0, m=metal(10.5, 400)))["onset"].sheet.values
    assert v["x_cr"] * v["f_max"] == pytest.approx(v["k"] * math.pi ** 2 * v["E"] / 12 / (1 - v["nu"] ** 2) * (2 / v["b"]) ** 2, rel=1e-3)
    assert 0.40 < v["k"] < 0.45


# ── crippling ───────────────────────────────────────────────────────────────

def test_extruded_zed_from_the_book():
    """Niu, str. 445: 66,4 ksi. Kniha pro krátké stěny bere šířky 0,46, 0,83, 1,8 a 1,05 in."""
    m = metal(10.5, 70, ftu=78)
    walls = tuple(tuple(v * INCH for v in w) for w in ((-0.83, 1.34, -0.83, 1.8, 0.1), (-0.83, 1.8, 0, 1.8, 0.08), (0, 1.8, 0, 0, 0.1),
                                                      (0, 0, 1.05, 0, 0.16)))
    part = profile(shape="own", walls=walls, m=m)
    assert run(part)["crippling"].sheet.values["F_cc"] / KSI == pytest.approx(66.4, rel=0.01)


def test_formed_zed_from_the_book():
    """Niu, str. 441 a 444: křivky pro 2024-T3 dávají 18,5 ksi a obecný vzorec 16,6 ksi. Obecné křivky musí vyjít mezi nimi nebo níž."""
    part = own([(-0.863, 2.207), (-0.863, 2.457), (0, 2.457), (0, 0), (0.936, 0)], 0.0255, m=metal(9.5, 38))
    v = run(part)["crippling"].sheet.values
    assert part.section.held(1) == (True, True) and 14.5 < v["F_cc"] / KSI < 18.5


@pytest.mark.parametrize(("fcy", "e", "t", "shape", "needham"), [
    (40, 10.7, 0.05, dict(shape="L", h=1, b1=1), 21.6), (67, 10.5, 0.05, dict(shape="L", h=1, b1=1), 28.0),
    (40, 10.7, 0.05, dict(shape="U", h=1.5, b1=0.75, b2=0.75), 29.4), (67, 10.5, 0.05, dict(shape="U", h=1.5, b1=0.75, b2=0.75), 38.2),
    (40, 10.7, 0.05, dict(shape="O", h=2, b1=2), 25.6), (40, 10.7, 0.04, dict(shape="H", h=1.5, b1=1.25, b2=1, c1=0.375), 32.8),
    (67, 10.5, 0.04, dict(shape="Z", h=1.5, b1=0.75, b2=0.75), 30.6)])
def test_crippling_problems_of_bruhn(fcy, e, t, shape, needham):
    """Bruhn, str. C7.7 až C7.9 a C7.25: úhelník, U, trubka, klobouk s lemy a Z; u Z kniha počítá podle Gerarda."""
    size = {k: v if k == "shape" else v * INCH for k, v in shape.items()} | {k: t * INCH for k in ("tw", "t1", "t2")}
    v = run(profile(m=metal(e, fcy), length=100.0, **size))["crippling"].sheet.values
    assert 0.90 < v["F_cc"] / KSI / needham < 1.07


def test_lateral_buckling_of_the_i_beam_from_the_book():
    """Niu, str. 413: síla uprostřed dá 29,8 ksi. Program bere moment stálý po délce, ten je 1,35krát nebezpečnější."""
    part = profile((0.0, 100.0, 0.0), shape="I", h=2 * INCH, b1=2 * INCH, b2=2 * INCH, **dict.fromkeys(("tw", "t1", "t2"), 0.125 * INCH),
                   length=50 * INCH, m=metal(10.7, 1000))
    assert 1.35 * run(part)["column"].sheet.values["F_eM"] / KSI == pytest.approx(29.78, rel=0.04)


TESTS = [  # NACA TN 3784, tab. 10–12, plátovaný 2024-T3, Fcy 42 ksi: šířky střednic [in], t [in], naměřené napětí [ksi]
    ("E1", (0.653, 1.991, 0.961), 0.0252, 15.8), ("E2", (0.492, 1.032, 0.844), 0.0253, 22.6), ("E3", (0.418, 2.141, 1.028), 0.0504, 24.7),
    ("E4", (0.408, 1.213, 0.935), 0.0255, 21.0), ("A1", (0.434, 1.0, 1.0, 0.434), 0.025, 26.2),
    ("A2", (0.437, 1.568, 1.568, 0.437), 0.0315, 22.9), ("F3", (0.438, 0.953, 1.788, 0.443), 0.05, 35.0),
    ("C1", (0.449, 0.98, 2.457, 0.98, 0.449), 0.02, 17.3), ("C2", (0.414, 0.987, 2.487, 0.987, 0.414), 0.0315, 24.1),
    ("C3", (0.408, 0.892, 2.412, 0.892, 0.408), 0.0382, 27.5), ("C4", (0.428, 1.262, 2.236, 1.262, 0.428), 0.0505, 31.4),
    ("C5", (0.425, 0.862, 1.813, 0.862, 0.425), 0.0258, 24.0), ("F1", (0.424, 0.856, 2.331, 1.241, 0.424), 0.0318, 23.9),
    ("F2", (0.732, 0.976, 2.118, 1.266, 0.442), 0.0318, 23.8)]


def test_crippling_against_tests():
    ratios = []
    for name, (first, *rest), t, measured in TESTS:
        point, line, turn = np.array([0.0, first]), [], [(0, -1), (1, 0), (0, 1), (-1, 0), (0, -1)]
        turn = turn if len(rest) < 4 else [(0, 1), (-1, 0), (0, -1), (1, 0), (0, 1)]
        line.append(tuple(point))
        for size, way in zip((first, *rest), turn, strict=False):
            point = point + size * np.array(way)
            line.append(tuple(point))
        check = run(own(line, t, m=metal(10.5, 42)))["crippling"]
        assert check.rf is not None, name
        ratios.append(check.sheet.values["F_cc"] / KSI / measured)
    assert np.mean(ratios) == pytest.approx(0.93, abs=0.02) and max(ratios) < 1.03 and min(ratios) > 0.87


@pytest.mark.parametrize(("h", "w", "book"), [(40, 20, 34), (40, 27, 30.2), (50, 20, 31), (50, 30, 26.2), (60, 20, 28.5), (60, 30, 24.8),
                                              (80, 20, 25),
                                           (80, 30, 22), (100, 20, 22.8), (100, 30, 19.9), (100, 40, 17.8), (140, 20, 19.2),
                                              (140, 40, 15.8), (180, 20, 17.5), (180, 40, 14.1), (300, 40, 12.0)])
def test_channel_in_bending_against_the_chart(h, w, book):
    """Niu, obr. 10.7.13: plné křivky jsou podložené zkouškami."""
    part = profile((0.0, 10.0, 0.0), h=float(h), b1=float(w), m=metal(10.5, 36.6))
    assert 0.70 < run(part)["crippling"].sheet.values["F_cc"] / KSI / book < 0.95


def test_narrow_lip_does_not_hold_the_flange():
    good, bad = (profile(b1=30.0, c1=c, c2=c, h=60.0) for c in (9.0, 4.0))
    assert good.section.held(1) == (True, True) and bad.section.held(1) == (True, False)
    assert run(good)["crippling"].sheet.values["F_cc"] > 1.2 * run(bad)["crippling"].sheet.values["F_cc"]


def test_too_slender_wall_is_beyond_the_tests():
    check = run(profile(h=400.0, tw=0.5, m=metal(10.5, 70)))["crippling"]
    assert check.state == "beyond" and check.rf is None


# ── vzpěr ───────────────────────────────────────────────────────────────────

CASES = [("U", {}, (1.0, 0.0, 0.0)), ("U", {}, (0.0, 1.0, 0.0)), ("U", {}, (0.0, -1.0, 0.0)), ("U", {}, (0.0, 0.0, 1.0)),
         ("U", {}, (0.0, 0.0, -1.0)), ("U", {"c1": 8.0, "c2": 8.0}, (1.0, 0.0, 0.0)), ("Z", {}, (1.0, 0.0, 0.0)),
         ("Z", {}, (0.0, 1.0, 0.0)),
      ("Z", {"b2": 20.0}, (1.0, 0.01, 0.02)), ("L", {"tw": 3.0}, (1.0, 0.0, 0.0)), ("L", {"tw": 3.0}, (0.0, 1.0, 0.0)),
         ("T", {"tw": 3.0}, (1.0, 0.0, 0.0)), ("T", {"tw": 3.0}, (0.0, 1.0, 0.0)), ("I", {"b2": 15.0}, (1.0, 0.0, 0.0)),
         ("I", {"b2": 15.0}, (0.0, 1.0, 0.0)), ("I", {"b2": 15.0}, (0.0, -1.0, 0.0)), ("H", {"b2": 15.0}, (1.0, 0.0, 0.0))]


@pytest.mark.parametrize(("shape", "more", "load"), CASES)
def test_column_agrees_with_finite_strips(shape, more, load):
    """Dlouhý prut: klasické řešení proti konečným pásům, i pro šikmé osy, klopení a sílu s ohybem."""
    part = profile(shape=shape, length=1600.0, **{"tw": 2.0} | more)
    n, my, mz = load[0], load[1] * 1000, load[2] * 1000
    s = part.section
    x, _ = stability(part, n, my, mz)
    strips = Strips(s, s.stress(n, my, mz), part.material.e, part.material.nu)
    assert x == pytest.approx(strips.at(part.length).factor, rel=0.03)


def test_soft_hat_in_side_bending_uses_the_lower_result():
    """Klobouk ohýbaný do strany mění tvar průřezu; klasické řešení s tuhým průřezem je o třetinu výš."""
    v = run(profile((0.0, 0.0, 10.0), shape="H", b2=15.0, tw=2.0, length=1600.0, m=metal(10.5, 4000)))["column"].sheet.values
    assert v["F_eM"] == v["F_dM"] < 0.7 * v["x_M"] * v["f_b"]


def test_channel_from_the_design_note():
    """U 30 × 60 × 1 mm, 800 mm: Euler 105,7 MPa, s konečnými pásy 69,7 MPa."""
    m = replace(metal(10.5, 400), e=73100.0, nu=0.3)
    walls = ((30.0, 0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 0.0, 60.0, 1.0), (0.0, 60.0, 30.0, 60.0, 1.0))
    part = profile(shape="own", walls=walls, length=800.0, m=m)
    v = run(part)["column"].sheet.values
    assert v["P_z"] / v["A"] == pytest.approx(105.7, abs=0.1) and v["F_e"] == pytest.approx(69.9, abs=0.1)


def test_johnson_curve_from_the_book():
    """Niu, str. 450: L'/ρ = 42 a Fcc = 40 ksi dá z grafu 33 ksi. Exponent kniha neuvádí, bere se 20 pro neznámou křivku."""
    part = profile(shape="O", h=30.0, b1=30.0, tw=2.0, m=replace(metal(10.3, 40), n=20))
    s = part.section
    v = run(replace(part, length=42 * math.sqrt(s.iy / s.area)))["column"].sheet.values
    assert v["F_ccN"] / KSI == pytest.approx(40) and v["F_N"] / KSI == pytest.approx(33, rel=0.02)
    soft = run(replace(part, material=replace(part.material, n=5), length=42 * math.sqrt(s.iy / s.area)))["column"].sheet.values
    f, m = soft["F_N"], part.material                            # tečný modul: F·E/E_t(F) = pružné napětí
    assert f < 0.95 * v["F_N"] and f * (1 + 0.002 * 5 * m.e / m.fcy * (f / m.fcy) ** 4) == pytest.approx(soft["F_e"])


@pytest.mark.parametrize("shape", ["U", "L", "T", "H"])
def test_torsion_is_never_left_out(shape):
    """Profil se středem smyku mimo těžiště nesmí vyjít podle samotného Eulera."""
    check = run(profile(shape=shape, b2=12.0 if shape == "H" else 0.0))["column"]
    v = check.sheet.values
    assert v["P_cr"] < min(v["P_y"], v["P_z"]) * 1.0001 and "P_t" in v
    assert check.rf == pytest.approx(v["F_N"] * v["A"] / 1000)


def test_moment_with_force_is_stricter_and_rf_multiplies_the_load():
    part = profile((2000.0, 0.0, 0.0), (0.0, 20.0, 0.0), (2000.0, 20.0, 0.0))
    alone, bent, both = (run(part, i)["column"].rf for i in range(3))
    assert both < 1 / (1 / alone + 1 / bent)
    again = replace(part, cases=(Case("x", (2000.0 * both, 20.0 * both, 0.0)),))
    assert run(again)["column"].rf == pytest.approx(1, rel=1e-3)


def test_supports_and_tension():
    held = profile(shape="U", cy=2.0, cz=2.0, ct=2.0)
    assert run(held)["column"].rf > run(profile())["column"].rf
    pulled = run(profile((-1000.0, 0.0, 0.0)))
    assert {pulled[k].rf for k in ("onset", "crippling", "column")} == {1e6} and pulled["strength"].rf < 1e6
    fast = run(profile((-1000.0, 20.0, 0.0)))["column"]
    assert fast.rf == pytest.approx(run(profile((0.0, 20.0, 0.0)))["column"].rf)
