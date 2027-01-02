"""Přetlak na zakřivené desce proti NACA TN 3783, NASA SP-8007 a příkladu z Bruhna."""
import json
import math
from dataclasses import replace

import pytest

from stabilizer.calc import curved
from stabilizer.calc.solve import solve_part
from stabilizer.gui.input_panel import Ambiguous, _put_flow, read_rows
from stabilizer.i18n import say
from stabilizer.io.stabfile import from_data, to_text
from stabilizer.model.material import find, library
from stabilizer.model.project import Case, Plate, Project

KSI, INCH = 6.894757293168, 25.4
SKIN = Plate(name="A", material=find("2024-T3", 1.0), a=400.0, b=150.0, t=1.0, radius=800.0, onset="ultimate", cases=())
BOOK = replace(SKIN, material=replace(SKIN.material, e=10700 * KSI, nu=0.3), a=15.75 * INCH, b=5.25 * INCH, t=0.04 * INCH,
               radius=20 * INCH, edges="CCCC")


def checks(part: Plate, *loads: float) -> dict:
    part = replace(part, cases=(Case("S", loads),))
    return {c.key: c for c in solve_part(Project((part,)), part).cases[0].checks}


def values(part: Plate, *loads: float) -> dict:
    return checks(part, *loads)["onset"].sheet.values


# TN 3783, obr. 35a: součinitel válce pod vnějším radiálním tlakem; pro velká Z roste jako 1,04·√Z
@pytest.mark.parametrize("z, k", [(0.01, 4.0), (100, 12), (1000, 34), (10000, 105)])
def test_cylinder_under_external_pressure(z, k):
    assert curved.outside(z)[0] == pytest.approx(k, rel=0.03)


def test_solved_example_of_bruhn():
    """Str. C9.8: r = 20 in, přepážky po 15,75 in, 5 psi; Rp = 2,06, kritická napětí se zvýší 1,75krát. Program je opatrnější."""
    v, calm = values(BOOK, 10, 0, 0, 10, 5 * KSI), values(BOOK, 10, 0, 0, 10, 0)
    assert v["k_y"] == pytest.approx(19, rel=0.02) and v["R_p"] == pytest.approx(2.06, rel=0.02)
    assert v["g_p"] == pytest.approx(13750 / 7850, rel=0.01)
    assert 1.5 < v["F_c_el"] / calm["F_c_el"] < 1.75 and 1.3 < v["F_s_el"] / calm["F_s_el"] < 1.75


# TN 3783, obr. 43 a 50: p − p_cr [psi] a napětí [ksi], nejníž ležící zkoušky; křivky rovnice procházejí 10 a 6,8 ksi při 5 psi
@pytest.mark.parametrize("at, low", [(10, ((1.22, 4.35), (1.75, 5.3), (2.75, 6.75), (3.7, 8.2), (5.1, 9.55), (6.75, 10.9), (7.65, 11.65))),
                                     (6.8, ((1.4, 3.45), (2.15, 4.25), (3.2, 4.7), (3.78, 5.4), (5.2, 6.1), (6.2, 6.8)))])
def test_lowest_tests_against_the_equation(at, low):
    for p, stress in low:
        assert stress > 0.85 * at * math.sqrt(p / 5)


@pytest.mark.parametrize("loads", [(20, 0, 0, 0), (0, 0, 0, 20), (20, 0, 0, 20), (10, 5, 0, 10)])
@pytest.mark.parametrize("size", [{}, {"a": 75.0}, {"a": 1500.0}, {"radius": 300.0}, {"edges": "CCCC"},
                                  {"edges": "SSEE", "jx": 400, "ix": 9000}])
def test_pressure_helps_gradually_and_within_limits(loads, size):
    part = replace(SKIN, **size)
    found = [checks(part, *loads, p)["onset"] for p in (0, 1e-6, 2, 10, 30, 80)]
    rf = [c.rf for c in found]
    assert rf[1] == pytest.approx(rf[0], rel=1e-3)
    assert all(b >= a * (1 - 1e-4) for a, b in zip(rf, rf[1:], strict=False))
    assert rf[-1] <= rf[0] * math.sqrt(1 + curved.PRESSED) * (1 + 1e-9)


@pytest.mark.parametrize("ratio", [0.5, 1.0, 3.0])
@pytest.mark.parametrize("z", [10, 100])
def test_combined_load_stays_below_the_perfect_shell(ratio, z):
    """Pro tlak, smyk a přetlak najednou zkoušky nejsou; měřítkem je řešení dokonalé skořepiny."""
    part = replace(SKIN, a=ratio * 100.0, b=100.0, radius=100 ** 2 * math.sqrt(1 - SKIN.material.nu ** 2) / z)
    for air in (5.0, 30.0):
        for push, shear in ((10, 30), (20, 20), (30, 10)):
            v = values(part, push, 0, 0, shear, air)
            perfect = curved.buckling(ratio, float(z), float(push), float(shear), pull=v.get("q_p", 0.0)).factor * v["F_E"]
            assert v["x_cr"] <= perfect * 1.001


def test_hoop_tension_lowers_the_plastic_stress():
    thick = replace(SKIN, t=3.0, radius=1500.0, b=200.0, material=find("2024-T3", 3.0))
    v = values(thick, 300, 0, 0, 0, 400)
    f, h = 100 * v["x_cr"], v["s_p"]
    same = math.sqrt(f * f + f * h + h * h)
    eta = (1 + 0.002 * v["E"] * v["n"] / v["F_cy"] * (same / v["F_cy"]) ** (v["n"] - 1)) ** -0.5
    assert f == pytest.approx(eta * v["F_c_el"], rel=1e-6) and eta < 0.95


def test_hoop_tension_counts_also_when_the_plate_is_taken_as_flat():
    """Málo zakřivená tlustá deska vychází lépe jako rovná; i tam tah po obvodu ubírá plastickou rezervu, a to plynule."""
    thick = replace(SKIN, t=3.0, radius=3000.0, b=100.0, material=find("2024-T3", 3.0))
    rf = [checks(thick, 300, 0, 0, 0, p)["onset"].rf for p in (0, 1, 100, 200)]
    assert rf[1] == pytest.approx(rf[0], rel=0.01) and rf[1] > rf[2] > rf[3]


def test_pressure_alone():
    found = checks(SKIN, 0, 0, 0, 0, 50)
    assert found["onset"].rf > 1e5 and found["strength"].rf == pytest.approx(
        1.5 * min(SKIN.material.fcy, SKIN.material.fty) / 40)


def test_strength_counts_hoop_tension_but_not_its_help():
    hoop = 100 / 1000 * SKIN.radius / SKIN.t
    assert checks(SKIN, 50, 0, 0, 0, 100)["strength"].rf == pytest.approx(checks(SKIN, 50, 0, -hoop, 0)["strength"].rf)
    assert checks(SKIN, 0, 0, 0, 0, 100)["strength"].rf == pytest.approx(checks(SKIN, 0, 0, -hoop, 0)["strength"].rf)
    assert checks(SKIN, -200, 0, 0, 0, 100)["strength"].rf == pytest.approx(checks(SKIN, -200, 0, 0, 0)["strength"].rf)


def test_where_the_pressure_is_not_counted():
    for part, loads in ((replace(SKIN, radius=2000.0), (10, 0, 0, 5)), (SKIN, (10, 0, 5, 5))):
        with_it, without = (checks(part, *loads, p)["onset"].rf for p in (30, 0))
        assert with_it <= without and with_it == pytest.approx(without, rel=1e-6)      # tah po obvodu materiál nepatrně namáhá
    assert replace(SKIN, cases=(Case("S", (10, 0, 0, 0, -5)),)).problems()
    assert replace(SKIN, radius=0.0, cases=(Case("S", (10, 0, 0, 0, 5)),)).problems()
    assert not replace(SKIN, cases=(Case("S", (10, 0, 0, 0, 5)),)).problems()


def test_column_and_units():
    case = (Case("S", (10, 0, 0, 5, 30.0)),)
    part = replace(SKIN, t=2.0, cases=case)
    assert part.columns()[-1] == ("p", "kPa") and replace(part, flow=False).columns()[-1] == ("p", "kPa")
    assert len(replace(part, radius=0.0, cases=(Case("S", (10, 0, 0, 5, 0.0)),)).columns()) == 4
    assert _put_flow(part, False).cases[0].loads == (5, 0, 0, 2.5, 30)


def test_file_of_version_nine_has_no_pressure():
    data = json.loads(to_text(Project((replace(SKIN, cases=(Case("S", (1.0, 0.0, 0.0, 2.0, 0.0)),)),))))
    data["version"] = 9
    data["parts"][0]["cases"][0]["loads"].pop()
    assert from_data(data).parts[0].cases[0].loads == (1.0, 0.0, 0.0, 2.0, 0.0)


# ── nálezy nezávislé kontroly ───────────────────────────────────────────────

HARD = SKIN


def test_edge_stiffener_is_not_loaded_beyond_its_twisting():
    """Výztuha se zkroutí při GJ/Ip, i když přetlak plech podepře výš."""
    part = replace(HARD, a=400.0, b=400.0, edges="SSEE", jx=10.0, ix=15000.0)
    v = values(part, 20, 0, 0, 0, 50)
    assert v["F_c_el"] == pytest.approx(v["G_v"] * 10 / 15000, rel=1e-3) and checks(part, 20, 0, 0, 0, 50)["onset"].rf < 1


@pytest.mark.parametrize("ratio, z, pull", [(0.3, 30, 0), (1, 3, 8), (1, 300, 8), (3, 30, 50), (6, 1367, 57)])
def test_compression_finds_the_lowest_wave(ratio, z, pull):
    k = curved.pressed(ratio, z, pull)[0]
    every = min(((m / ratio) ** 2 + q * q) ** 2 / (m / ratio) ** 2 + pull * q * q / (m / ratio) ** 2
                + 12 * z * z / math.pi ** 4 * (m / ratio) ** 2 / ((m / ratio) ** 2 + q * q) ** 2
                for m in range(1, 1500) for q in range(1, 60))
    assert k == pytest.approx(every, rel=1e-9)


def test_tension_across_lowers_the_plastic_stress():
    part = replace(HARD, a=200.0, b=60.0)
    with_air = [checks(part, 100, 0, y, 0, 160)["onset"].rf for y in (0, -60, -100)]
    assert with_air == pytest.approx([1.113, 0.847, 0.713], abs=2e-3)
    near = replace(part, b=40.0)
    assert checks(near, 100, 0, -100, 0, 0)["onset"].rf < 0.95 * checks(near, 100, 0, 0, 0, 0)["onset"].rf


def test_rivets_feel_the_hoop_tension():
    part = replace(HARD, a=200.0, b=40.0, rivets="countersunk", pitch=25.0)
    rf = [checks(part, 100, 0, 0, 0, p)["rivets"].rf for p in (0, 1e-6, 200)]
    assert rf[1] == pytest.approx(rf[0], rel=1e-5) and rf[2] == pytest.approx(0.877, abs=2e-3)


def test_first_of_several_solutions_counts():
    """Tlak napříč zprvu ruší tah po obvodu. Platí nejmenší násobek, při kterém se materiál poddá, ne ten za ním."""
    assert checks(replace(HARD, a=32.0, b=32.0), 20, 0, 100, 0, 450)["onset"].rf == pytest.approx(0.1234, abs=1e-3)


def test_two_solutions_close_together_are_not_missed():
    """Rovnice je splněná jen mezi násobky 0,3644 a 0,3663 a pak až od 1,82."""
    part = replace(HARD, a=32.0, b=32.0, radius=1140.31, cases=(Case("S", (0, 0, 120, 0, 300)),))
    found = {c.key: c for c in solve_part(Project((part,)), part).cases[0].checks}
    assert found["onset"].rf == pytest.approx(0.36444, abs=1e-4) and found["onset"].state == "bad" and "post" in found
    part = replace(HARD, a=30.0, b=30.0, radius=1000.0, rivets="countersunk", pitch=15.0)
    assert checks(part, 1.5, 0, 267, 0, 669)["rivets"].rf == pytest.approx(0.21602, abs=1e-4)
    part = replace(HARD, a=54.5989798, b=54.5989798, radius=1000.0)            # tři řešení mezi 0,99955 a 1,00030
    assert checks(part, 0, 0, 55.34, 0, 295.138324107)["onset"].rf == pytest.approx(0.999555, abs=1e-6)
    part = replace(HARD, a=40.0, b=25.0, radius=1000.0, rivets="countersunk", pitch=36.873893825)
    found = checks(part, 28.807440611, 0, 72.018601527, 7.2018601527, 297.21964764)["rivets"]
    assert found.rf == pytest.approx(0.999682, abs=1e-6) and found.state == "bad"


def test_tiny_reduction_is_kept():
    found = checks(replace(HARD, a=42.0, b=42.0, radius=1600.0), 151.32209, 0, 0, 0, 0.01)
    assert found["onset"].rf < 1 and found["onset"].state == "bad" and "post" in found


def test_stress_far_above_yield_does_not_overflow():
    metal = next(m for m in library() if m.name.startswith("6061-T6511"))
    part = replace(HARD, material=metal, a=45.0, b=40.0, radius=1000.0, rivets="countersunk", pitch=20.0)
    assert checks(part, 0.0001, 0, 0, 80, 40)["rivets"].rf == pytest.approx(3.0329976, abs=1e-6)     # řešení na 40 číslic


def test_misspelled_heading_is_not_a_case_name():
    for head, first in (("N_x", "300 N/mm (limit)"), ("N_x", "3E+ 02"), ("N_x", "A"), ("Síla", "300 N/mm (limit)"), ("Síla", "3E+ 02")):
        with pytest.raises(ValueError):
            read_rows(f"{head}\tNb\tNy\tNxy\tp\n{first}\t0\t0\t0\t1", SKIN.columns(), "S")
    assert read_rows("Let\tNb\n2g pull-up\t5", SKIN.columns(), "S")[0].name == "2g pull-up"


def test_strength_has_no_step_at_zero_shear():
    part = replace(HARD, material=find("2024-T81", 1.0), a=40.0, b=25.0, radius=1000.0, edges="CCCC")
    for loads in ((40, 0, 0, 0, 450), (40, 0, -450, 0, 0), (-200, 0, 150, 0, 0), (100, 50, 0, 0, 0), (0, 0, 0, 0, 450)):
        plain, sheared = (checks(part, *loads[:3], s, loads[4])["strength"].rf for s in (0, 1e-6))
        assert plain == pytest.approx(sheared, rel=1e-6)
    assert checks(part, 40, 0, 0, 0, 450)["strength"].state == "bad"


def test_rounding_does_not_decide_the_verdict():
    part = replace(SKIN, radius=1250.0)
    for load, ultimate in ((215.12, False), (322.68, True)):
        one = replace(part, cases=(Case("S", (0, 0, 0, 0, load)),))
        assert {c.key: c.state for c in solve_part(Project((one,), ultimate=ultimate), one).cases[0].checks}["strength"] == "ok"
    edge = checks(replace(HARD, a=43.0, b=43.0, radius=1000.0), 151.48608450071427, 0, 0, 0, 15)
    assert edge["onset"].state == "ok" and "post" not in edge


def test_rivets_feel_every_stress():
    part = replace(HARD, a=25.0, b=25.0, rivets="countersunk", pitch=25.0)
    assert checks(part, 103, 0, 240, 0, 12.5)["rivets"].rf == pytest.approx(0.9727, abs=1e-3)
    assert checks(replace(part, a=50.0), 100, 0, 0, 60, 150)["rivets"].rf == pytest.approx(0.931, abs=2e-3)


def test_picture_shows_the_governing_wave():
    picture = checks(replace(HARD, a=9000.0, b=1500.0, radius=500.0), 29, 0, 0, 0, 50)["onset"].picture
    along = picture.w[picture.w.shape[0] // 2]
    assert (along[1:-2] * along[2:-1] < 0).sum() == 136


def test_hoop_tension_that_cancels_the_load():
    assert checks(HARD, 0, 0, 40, 0, 50)["strength"].rf == pytest.approx(checks(HARD, 0, 0, 40, 0, 0)["strength"].rf)


def test_gain_has_no_step_at_the_start_of_the_curve():
    assert curved.relief(0.0) == 0 and curved.relief(0.015 - 1e-9) == pytest.approx(curved.relief(0.015), rel=1e-5)
    part = replace(HARD, a=400.0, b=400.0)
    assert checks(part, 15, 0, 0, 0, 1.697)["onset"].rf == pytest.approx(checks(part, 15, 0, 0, 0, 1.696)["onset"].rf, rel=2e-3)


def test_flat_plate_solves_the_equation_with_hoop_tension():
    part = replace(HARD, a=200.0, b=40.0, radius=1600.0)
    v, m = values(part, 100, 0, 0, 0, 80), part.material
    f, h = 100 * v["x_cr"], 128.0
    same = math.sqrt(f * f + f * h + h * h)
    assert f == pytest.approx(v["F_c_el"] * (1 + 0.002 * m.e * m.n / m.fcy * (same / m.fcy) ** (m.n - 1)) ** -0.5, rel=1e-4)


def test_high_pressure_can_govern_buckling():
    rf = [checks(replace(HARD, a=200.0, b=40.0), 100, 0, 0, 0, p)["onset"].rf for p in (0, 80, 250)]
    assert rf[1] > rf[0] > 1 > rf[2]


def test_pressure_stays_in_the_sheets():
    found = checks(HARD, -200, 0, 0, 0, 100)
    assert found["onset"].sheet.values["p"] == 100 and "100 kPa" in " ".join(
        say(s.text) for s in found["strength"].sheet.steps if s.kind == "note")
    flat = values(replace(HARD, a=200.0, b=40.0, radius=1600.0), 100, 0, 0, 0, 80)
    assert flat["R"] == 1600 and flat["s_p"] == pytest.approx(128)


@pytest.mark.parametrize("onset", ["limit", "ultimate", "percent"])
@pytest.mark.parametrize("part, loads", [
    (SKIN, (20, 0, 0, 20, 30)), (SKIN, (20, 0, 0, 0, 1)), (replace(SKIN, radius=1600.0, a=200.0, b=40.0), (60, 0, 0, 0, 60)),
    (replace(SKIN, a=200.0, b=40.0, rivets="countersunk", pitch=25.0), (60, 0, 0, 0, 200))])
def test_limit_and_ultimate_entry_agree(part, loads, onset):
    """Tentýž stav zadaný provozně a početně musí dát stejné RF, i když přetlak v boulení s násobkem neroste."""
    def found(times, ultimate):
        one = replace(part, onset=onset, percent=80.0, cases=(Case("S", tuple(times * v for v in loads)),))
        return {c.key: -1.0 if c.rf is None else c.rf for c in solve_part(Project((one,), ultimate=ultimate), one).cases[0].checks}
    limit, ultimate = found(1.0, False), found(1.5, True)
    assert limit.keys() == ultimate.keys() and limit == pytest.approx(ultimate, rel=1e-6)


def test_strength_after_buckling_is_judged_with_ultimate_pressure():
    """Do provozního zatížení se deska nevyboulí; při početním ji vyšší přetlak změkčí víc, a to se musí poznat."""
    part = replace(SKIN, a=200.0, b=40.0, onset="limit", cases=(Case("S", (90, 0, 0, 0, 375)),))
    found = {c.key: c for c in solve_part(Project((part,)), part).cases[0].checks}
    assert found["onset"].state == "ok" and found["post"].state == "open"


def test_five_numbers_without_a_header_are_ambiguous():
    for part in (SKIN, replace(SKIN, radius=0.0)):
        with pytest.raises(Ambiguous):
            read_rows("300\t0\t0\t0\t1", part.columns(), "S")
    for first in ("#N/A\t0\t0\t0\t1", "\t0\t0\t0\t1", "A\t0\t0\t0\t1"):
        with pytest.raises(Ambiguous):
            read_rows(f"300\t0\t0\t0\t1\n{first}", replace(SKIN, radius=0.0).columns(), "S")
    for first in ("300 N/mm (limit)", "300x", "30O", "NaN", "-300 N", "N/A"):
        with pytest.raises(Ambiguous):
            read_rows(f"{first}\t0\t0\t0\t1", replace(SKIN, radius=0.0).columns(), "S")
    with pytest.raises(Ambiguous):
        read_rows("300 N/mm\t0\t0\t0\t1", replace(SKIN, radius=0.0).columns(), "S")
    flat = replace(SKIN, radius=0.0).columns()
    assert read_rows("Stav\tNx\tNb\tNy\tNxy\n300\t0\t0\t0\t1", flat, "S") == [Case("300", (0, 0, 0, 1))]
    assert read_rows("A\t300\t0\t0\t1", flat, "S") == [Case("A", (300, 0, 0, 1))]
    assert read_rows("Nx\tNb\tNy\tNxy\tp\n1\t0\t0\t0\t300", SKIN.columns(), "S")[0].loads == (1, 0, 0, 0, 300)
    assert read_rows("1\t1\t0\t0\t0\t300", SKIN.columns(), "S") == [Case("1", (1, 0, 0, 0, 300))]
