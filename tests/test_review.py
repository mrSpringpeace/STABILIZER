"""Nálezy z prověrky před verzí 1.0: každý test je zadání, které dřív vyšlo příznivěji, než mělo, nebo program shodilo."""
import itertools
import json
import math
from dataclasses import replace

import numpy as np
import pytest

from stabilizer.calc import panel as pn
from stabilizer.calc import tension as dt
from stabilizer.calc.lightened import legs, outside
from stabilizer.calc.result import BAD, BEYOND, OK, OPEN, worst_cases
from stabilizer.calc.solve import solve_part
from stabilizer.gui.drawing import moved_lines
from stabilizer.gui.input_panel import _put_flow, _with_shape, read_rows
from stabilizer.gui.session import Session
from stabilizer.gui.sheet_view import rows
from stabilizer.i18n import say
from stabilizer.io.stabfile import FileError, to_text
from stabilizer.model.material import find
from stabilizer.model.new import new_part
from stabilizer.model.project import Case, Plate, Profile, Project, Web
from tests.test_fuselage import SIDE
from tests.test_lightened import book, donut
from tests.test_panel import ZED

PLATE = Plate(name="P", material=find("2024-T3", 1.0), cases=(), onset="ultimate", a=120, b=120, t=3)


def run(part, loads=None, **rules):
    if loads is not None:
        part = replace(part, cases=(Case("S", loads),))
    assert not part.problems(), part.problems()
    case = solve_part(Project((part,), **rules), part).cases[0]
    return case.state, {c.key: c for c in case.checks}


# ── vkládání ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("head", ["N_x [N/mm]", "N_x", "Nx [kN/m]", "LC (1)"])
def test_unknown_first_column_is_not_taken_for_a_name(head):
    with pytest.raises(ValueError):
        read_rows(f"{head}\tNxy\n500\t5", SIDE.columns(), "S")


@pytest.mark.parametrize("head, name", [("Stav", "500"), ("", "500"), ("Load case", "500"), ("Manévr", "A")])
def test_case_names_are_still_read(head, name):
    assert read_rows(f"{head}\tNxy\n{name}\t5", SIDE.columns(), "S") == [Case(name, (0.0, 5.0, 0.0))]


# ── deska ───────────────────────────────────────────────────────────────────

def test_curvature_does_not_help_the_edge_stiffener():
    """Výztuha se zkroutí při GJ/Ip, zakřivení plechu na tom nic nezmění."""
    part = replace(PLATE, a=300, b=150, t=1, edges="SSEE", jx=15, ix=20000, radius=500)
    assert run(part, (25, 0, 0, 0))[1]["onset"].state == BEYOND
    stiff = run(replace(part, jx=150), (25, 0, 0, 0))[1]["onset"]
    most = part.material.e / 2 / (1 + part.material.nu) * 150 / 20000
    assert stiff.state == OK and stiff.sheet.values["F_c_el"] <= most * 1.0001


@pytest.mark.parametrize("loads, extra", [((400, 0, 0, 200), 2), ((400, 0, 0, 200), 1), ((0, 0, 400, 200), 0), ((500, 0, 0, 0), 2),
                                          ((0, 1500, 0, 200), 2)])
def test_another_compression_does_not_raise_plastic_buckling(loads, extra):
    alone = run(PLATE, loads)[1]["onset"]
    for size in (0.001, 1.0, 50.0):
        more = list(loads)
        more[extra] = size
        both = run(PLATE, tuple(more))[1]["onset"]
        assert both.state == BEYOND or both.rf <= alone.rf * 1.001


# ── panel ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("flow", [0.0, 0.001, -50.0])
def test_suction_alone_loads_the_rivets(flow):
    """100 kPa na 80 × 40 mm je 320 N na nýt s únosností 300 N."""
    state, found = run(replace(ZED, onset="ultimate", pitch=40, pull=300), (flow, 0, -100))
    assert state == BAD and found["suction"].rf == pytest.approx(300 / 320)
    assert "suction" not in run(ZED, (10, 0, 100))[1]
    assert run(replace(ZED, pull=0), (flow, 0, -100))[1]["suction"].state == OPEN


def test_stiffer_skin_takes_more_tension():
    """Ocelový potah a hliníková výztuha se protáhnou stejně; napětí v potahu 821 MPa při početním zatížení."""
    part = replace(ZED, onset="ultimate", b=40, material=find("7075-T6", 1.6), skin=find("4130 N", 1.6))
    check = run(part, (-2000, 0, 0))[1]["strength"]
    assert check.state == BAD and check.sheet.values["f_p"] == pytest.approx(821.2, rel=1e-3)
    assert check.sheet.values["RF_yp"] == pytest.approx(0.9445, rel=1e-3) and check.rf == pytest.approx(0.7976, rel=1e-3)


def test_whole_panel_gets_no_curvature_credit_beyond_the_limit():
    part = replace(SIDE, radius=1501, h=10, b1=10, tw=1, b=100, length=800, rib=0)
    assert run(part, (0, 15, 0))[1]["shear"].rf == pytest.approx(run(replace(part, radius=0), (0, 15, 0))[1]["shear"].rf)


def test_weak_rivets_limit_the_skin_to_its_buckling():
    """Požadavek na tah nýtů nezávisí na zatížení, RF proto není podíl sil, ale zatížení, do kterého vlny nevzniknou."""
    part = replace(SIDE, onset="percent", percent=30, pull=1350)
    for flow in (50, 65):
        check = run(part, (0, flow, 0), required=0.75)[1]["ties"]
        assert check.state == BAD and check.rf == pytest.approx(check.sheet.values["x_cr"])
    below = run(part, (0, 65 * 0.99 * check.rf, 0))[1]
    assert below["ties"].state == OK and below["ties"].rf == pytest.approx(1 / 0.99, rel=1e-6)


def test_compression_with_shear_follows_naca():
    """TN 2661, příklad 2: nominální tlak 3,87 ksi dá ve výztuze 10,55 ksi."""
    part = replace(SIDE, skin=replace(SIDE.skin, e=10.6e3 * dt.KSI), material=replace(SIDE.material, e=10.6e3 * dt.KSI))
    ratio = part.section.area / (part.b * part.t)
    part = replace(part, b=part.b * ratio / 0.465)
    flow = 3.87 * dt.KSI * (part.section.area + part.b * part.t) / part.b
    assert pn._axial(part, flow, 0.228, 5.95 * dt.KSI)(1.0) / dt.KSI == pytest.approx(10.55, rel=0.005)
    v = run(replace(SIDE, onset="percent", percent=30), (20, 60, 0))[1]["shear"].sheet.values
    assert v["R_C"] == pytest.approx(0.3431, rel=1e-3) and v["f_N"] == pytest.approx(31.76, rel=1e-3)
    assert v["T"] == pytest.approx(0.9029, rel=1e-3) and v["s_z"] == pytest.approx(33.96, rel=1e-3)


def test_tiny_shear_with_compression_does_not_crash():
    assert run(replace(SIDE, radius=0, onset="percent", percent=10), (70, 0.01, 0))[1]["shear"].rf == pytest.approx(1.952, rel=0.01)


def test_tempers_and_mixed_alloys_in_diagonal_tension():
    names = ("2024-T3", "2024-T3 Alclad", "2024-T351", "2024-T3511", "7075-T6 (Niu)", "7075-T651",
             "2024-T4", "2024-T42", "2024-T62", "7075-T62")
    assert [dt.family(replace(SIDE.skin, name=n)) for n in names] == ["2024"] * 4 + ["7075"] * 2 + [""] * 4
    assert run(replace(SIDE, skin=find("2024-T42", 1)), (0, 35, 0))[1]["shear"].state == BEYOND
    zinc, copper = find("7075-T6", 1.0), find("2024-T3", 1.0)
    assert dt.constant(zinc, zinc, False) == 32.5 and dt.constant(zinc, copper, False) == dt.constant(copper, zinc, False) == 26


# ── stojina ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("change", [{}, {"rivets": "countersunk"}, {"pitch": 55}])
def test_flanged_holes_always_load_the_stiffener_ends(change):
    assert run(book(q=100, joint=400, **change))[1]["rivets"].rf == pytest.approx(0.79956, rel=1e-4)


def test_end_bay_uses_its_own_cladding():
    part = book(hole="", end="bay", skin=find("2024-T3 Alclad", 2.159), material=find("2024-T3", 3.175), bay=90, bay_t=1.61, post=500,
                post_crush=220, post_out=50000)
    check = run(part, (140, 0))[1]["end"]
    assert check.state == BAD and check.sheet.values["lam"] == 0.9 and check.sheet.values["q_k"] < 142


def test_reserve_includes_the_checks_after_buckling():
    part = book(hole="", joint=1000)
    least = min(c.rf for c in run(part, (125, 0))[1].values() if c.rf)
    assert least == pytest.approx(1.64472, rel=1e-4)
    assert min(c.rf for c in run(part, (125 * least, 0))[1].values() if c.rf) == pytest.approx(1, rel=1e-4)


def test_missing_rivets_do_not_hide_a_failure():
    assert run(donut(hold=0), (300, 0))[1]["ring"].state == BAD and run(donut(hold=0), (200, 0))[1]["ring"].state == OPEN
    weak = book(hole="", joint=0.0, seam=100.0)
    assert run(weak, (150, 0))[1]["rivets"].state == BAD
    bare = replace(ZED, pull=0.0)
    assert run(bare, (100, 0, 0))[1]["wrinkling"].state == OPEN and run(bare, (2000, 0, 0))[1]["wrinkling"].state == BAD


# ── zadání ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("walls", [(), ((0, 0, 20, 0, 1), (50, 1, 50, 5, 1))])
@pytest.mark.parametrize("part", [SIDE, donut()])
def test_broken_section_is_reported(part, walls):
    assert replace(part, shape="own", walls=walls).problems()


@pytest.mark.parametrize("part, loads", [(SIDE, (20, 60, 0)), (SIDE, (70, 20, 0)), (replace(ZED, rib=300.0), (150, 30, -5)),
                                         (book(hole=""), (150, 2000)), (donut(), (90, 1000)), (book(), (120, 500))])
def test_load_at_the_reserve_is_the_limit(part, loads):
    """RF je násobek zatížení: těsně pod ním díl vyhoví, těsně nad ním ne."""
    part = replace(part, onset="percent", percent=1)

    def least(x: float) -> float:
        return min(c.rf for c in run(part, tuple(x * v for v in loads))[1].values() if c.rf and c.track == "ultimate")
    rf = least(1.0)
    assert math.isfinite(rf) and least(0.99 * rf) > 1 > least(1.01 * rf)


# ── druhé kolo ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", ["N_x\tNxy\n500\t5\n#N/A\t6", "N_x\tNxy\n#N/A\t5", "Popis\tNxy\nA\t5\n2\t6", "N_x\tNxy\n\t5",
                                  "1\t0\t500\t", "1\t0\t500\t\t"])
def test_paste_with_unclear_columns_is_refused(text):
    with pytest.raises(ValueError):
        read_rows(text, SIDE.columns(), "S")


def test_empty_columns_after_a_full_row_do_not_matter():
    assert read_rows("1\t0\t500\t0\t\t", SIDE.columns(), "S") == [Case("1", (0.0, 500.0, 0.0))]


def test_unit_stays_when_the_load_cannot_be_converted():
    part = replace(PLATE, t=0, cases=(Case("S", (-300, 0, 0, 0)),))
    assert _put_flow(part, False) == part
    assert _put_flow(replace(part, t=0.5), False).cases[0].loads[0] == -600


@pytest.mark.parametrize("sides", [(100, 100), (100, 200), (200, 100), (400, 100)])
@pytest.mark.parametrize("t", [1, 2, 3.2])
def test_plate_does_not_depend_on_the_naming_of_axes(sides, t):
    a, b = sides
    for push, shear in ((200 * t, 100 * t), (100 * t, 150 * t)):
        one = run(replace(PLATE, a=a, b=b, t=t), (push, 0, 0, shear))[1]["onset"]
        two = run(replace(PLATE, a=b, b=a, t=t), (0, 0, push, shear))[1]["onset"]
        assert one.rf == pytest.approx(two.rf, rel=0.003)


def test_slot_does_not_depend_on_the_naming_of_axes():
    flat = Web(name="W", material=PLATE.material, cases=(), h=100, b=100, t=2, d=60, height=20, hole="slot", row=False, onset="ultimate")
    found = [run(p, (130,))[1]["onset"].rf for p in (flat, replace(flat, d=20, height=60))]
    assert found[0] == pytest.approx(found[1], rel=0.01) and found[0] < 1


def test_rivet_row_is_held_where_it_was_entered():
    """S 16 pásy na stěnu vychází vzpěr 1,2724 a boulení výztuhy 1,5875."""
    found = run(replace(ZED, h=50, offset=8.55, length=400, onset="ultimate", b=55, t=2), (555, 0, 0))[1]
    assert found["column"].rf == pytest.approx(1.2724, rel=0.003) and found["stringer"].rf == pytest.approx(1.5875, rel=0.003)


def test_lower_required_margin_does_not_hide_buckling():
    for required in (0.75, 1.0):
        assert run(replace(PLATE, onset="limit"), (600, 0, 0, 0), required=required)[1]["post"].state == OPEN


def test_cladding_counts_between_rivets():
    clad = replace(PLATE, a=100, b=35, t=1, material=find("2024-T3 Alclad", 1), rivets="universal", pitch=45)
    core = replace(clad, t=0.9, material=replace(clad.material, clad="", fcy=clad.material.core))
    assert run(clad, (100, 0, 0, 0))[1]["rivets"].rf == pytest.approx(run(core, (100, 0, 0, 0))[1]["rivets"].rf, rel=1e-6)


@pytest.mark.parametrize("t, ftu", [(0.039 * 25.4, 76), (1.0, 76), (0.04 * 25.4, 78), (0.125 * 25.4, 78), (3.2, 78)])
def test_sheet_gets_the_range_its_thickness_belongs_to(t, ftu):
    m = find("7075-T6", t)
    assert m.ftu == pytest.approx(ftu * dt.KSI, abs=0.1) and run(replace(PLATE, t=t, material=m), (1, 0, 0, 0))[0] == OK


@pytest.mark.parametrize("shear", [55, -55])
def test_curved_plate_keeps_the_sense_of_shear(shear):
    part = replace(PLATE, edges="SCSC", t=1)
    assert run(replace(part, radius=1800), (0, 0, 0, shear))[1]["onset"].rf == pytest.approx(
        run(part, (0, 0, 0, shear))[1]["onset"].rf, rel=1e-4)


def test_plasticity_may_change_the_weakest_wall():
    angle = Profile(name="L", material=PLATE.material, cases=(), shape="L", h=25, b1=40, tw=3, t1=2.5, length=100, onset="ultimate")
    found = run(angle, (10000, 100, 0))[1]["onset"]
    assert found.sheet.values["x_cr"] == pytest.approx(0.848, abs=0.001) and 0.8 < found.rf < 0.848       # RF snižuje růst průhybu


def test_missing_rivet_strength_does_not_hide_other_failures():
    part = book(hole="", end="bay", bay=200, bay_t=2.159, post=500, post_crush=220, post_out=50000)
    assert [run(replace(part, joint=j), (130, 0))[1]["end"].state for j in (part.joint, 0)] == [BAD, BAD]
    weak = book(hole="", pull=50)
    assert run(weak, (160, 0))[1]["rivets"].rf == pytest.approx(run(replace(weak, joint=0), (160, 0))[1]["rivets"].rf)


def test_panel_without_compression_can_be_printed():
    shear = run(SIDE, (0, 40, 0))[1]["shear"]
    assert shear.state == OK and rows(shear)


def test_saving_confirms_an_open_wall_cell(window):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from stabilizer.gui.input_panel import WallTable
    own = Profile(name="V", material=PLATE.material, cases=(Case("S", (1000, 0, 0)),), shape="own", h=1, b1=1, tw=1, length=100,
                  walls=((0, 0, 30, 0, 1), (30, 0, 30, 20, 1)))
    window.session.reset(Project((own,)))
    QApplication.processEvents()
    table = next(w for w in window.inputs.findChildren(WallTable) if w.isVisible()).table
    table.setFocus()
    table.setCurrentCell(0, 4)
    table.editItem(table.item(0, 4))
    QApplication.processEvents()
    editor = table.focusWidget()
    editor.selectAll()
    QTest.keyClicks(editor, "2")
    assert window.finish_editing() and window.session.part.walls[0][4] == 2
    table.editItem(table.item(0, 4))
    assert window.finish_editing() and Qt


# ── třetí kolo ──────────────────────────────────────────────────────────────

def test_soft_uprights_do_not_hide_flanges_and_rivets():
    found = run(book(hole="", h=8, b1=8, tw=1, seam=25), (45, 120000), required=0.75)[1]
    assert found["post"].state == BEYOND and found["rivets"].state == found["chord"].state == BAD
    straight = run(book(hole="", h=8, b1=8, tw=1, seam=25), (45, 0), required=0.75)[1]
    assert straight["general"].state == OK and straight["rivets"].state == BAD


def test_mirrored_stringer_gives_the_same_result():
    walls = ((-25, 0, -12, 0, 1.6), (-12, 0, -12, 28, .7), (-12, 28, 12, 28, 1.6), (12, 28, 12, 0, 2.4), (12, 0, 25, 0, 1.6))
    found = []
    for d in (1, -1):
        mirrored = tuple((d * a, b, d * c, e, t) for a, b, c, e, t in walls)
        part = replace(ZED, shape="own", offset=6, length=200, onset="ultimate", walls=mirrored)
        found.append({k: c.rf for k, c in run(part, (600, 0, 0))[1].items()})
    assert found[0] == pytest.approx(found[1]) and found[0]["wrinkling"] < 1


def test_panel_that_buckles_as_a_whole_has_no_diagonal_tension():
    """Přímý výpočet tlaku se smykem dává 0,94, interakční rovnice je přísnější."""
    part = replace(ZED, shape="T", t=2, length=625, b=65, onset="ultimate")
    found = [run(replace(part, rib=rib), (315, 195, 0))[1]["shear"].rf for rib in (0, 300)]
    assert found[0] == pytest.approx(found[1]) and 0.75 < found[0] < 0.941


def test_third_load_keeps_the_interaction_limit():
    part = replace(PLATE, a=100, b=100, t=2)
    both = run(part, (160, 0, 0, 160))[1]["onset"].rf
    assert both < 1
    for bend in (1, 20, 80):
        assert run(part, (160, bend, 0, 160))[1]["onset"].rf <= both * 1.0001


def test_shape_entered_by_walls_has_the_same_strength():
    part = replace(ZED, t=.5, tw=2.5, length=100, onset="percent", percent=10)
    hat = replace(part, shape="H", b1=24, b2=16, tw=1.6, c2=5)
    for p in (part, hat):
        assert run(p, (320, 0, 0))[1]["column"].rf == pytest.approx(run(_with_shape(p, "own"), (320, 0, 0))[1]["column"].rf)
    assert [p.tested for p in (part, hat, replace(part, shape="T"), replace(part, c1=6))] == ["Z", "H", "", ""]


def test_pressure_bending_counts_in_the_skin():
    """Vetknutí w·L²/12 = 81,7 N·m dává v potahu 50,4 MPa."""
    part = replace(ZED, onset="ultimate", b=40, tw=2.5, t=2.5, h=18, length=350, cs=4, cm=4, rib=500)
    strength = run(part, (0, 417, 200), safety=1)[1]["strength"]
    assert strength.state == BAD and abs(strength.sheet.values["f_o"]) == pytest.approx(50.39, rel=0.001)


def test_shear_that_narrows_the_skin_lowers_the_compression_strength():
    found = [run(SIDE, (40, shear, 0))[1]["shear"] for shear in (1e-6, 40)]
    assert found[0].rf == pytest.approx(run(SIDE, (40, 0, 0))[1]["column"].rf, rel=0.2)
    v = found[1].sheet.values
    assert v["R_c"] <= v["U_N"] <= v["U"]


def test_mesh_follows_the_shorter_side():
    """Síť s 24 × 18 prvky na stranu dává 0,956."""
    tall = Web(name="W", material=PLATE.material, cases=(), h=500, b=100, d=80, height=50, t=.8, hole="slot", row=False, onset="ultimate")
    for part in (tall, replace(tall, h=100, b=500, d=50, height=80)):
        assert run(part, (11.85,))[1]["onset"].rf == pytest.approx(0.956, rel=0.01)


@pytest.mark.parametrize("edges", ["CCCC", "SSSS", "CSCS"])
def test_nearly_flat_plate_is_not_stronger_than_a_flat_one(edges):
    part = replace(PLATE, a=100, b=100, t=1, edges=edges)
    flat, above, below = (run(replace(part, radius=r), (49, 0, 0, 49))[1]["onset"].rf for r in (0, 1501, 1499))
    assert above == pytest.approx(flat) and flat <= below < 1.08 * flat


def test_thin_skin_from_thick_stock_is_announced():
    m = find("7075-T6", 1.6)
    part = replace(ZED, material=m, skin=m, t=1)
    assert len(part.notes()) == 1 and not replace(part, skin=find("7075-T6", 1)).notes()


def test_tension_with_a_hinge_over_the_rib():
    assert run(replace(ZED, cs=1, onset="ultimate"), (-100, 0, 10))[1]["bending"].state == OK


def test_negligible_compression_does_not_crash():
    part = Profile(name="I", material=PLATE.material, cases=(), shape="I", h=42, b1=20, tw=2, length=500, onset="ultimate")
    assert run(part, (-15990, 213.3, 0))[1]["crippling"].state == OK


GIRDERS = [book(hole="", end="bay", bay=200, bay_t=2.159, post=500, post_crush=220, post_out=50000), book(), book(hole="", pull=50),
           book(hole="", seam=150), book(joint=400, rivets="countersunk"), book(hole="", double=True, cut=2000)]
PANELS = [replace(ZED, onset="ultimate", b=40, tw=3, t=3, rib=300, pull=5000), replace(ZED, onset="ultimate", rib=300, pull=200), SIDE]


@pytest.mark.parametrize("part, loads, blank", [
    *((p, x, k) for p in GIRDERS for x in ((20, 0), (90, 40000), (130, 0), (200, 84500))
      for k in ("seam", "joint", "pull", "crush", "modulus")),
    *((p, x, k) for p in PANELS for x in ((100, 20, 0), (-1300, 360, 0), (60, 60, 0)) for k in ("rib", "pull"))])
def test_missing_input_never_improves_the_verdict(part, loads, blank):
    """Co nevyhoví s úplným zadáním, nesmí bez jednoho údaje vyhovět."""
    if run(part, loads)[0] != OK:
        assert run(replace(part, **{blank: 0}), loads)[0] != OK


# čtvrté kolo

@pytest.mark.parametrize("text", ["1,000.00", "1.000,00", "1 000", "1'000", "#N/A"])
def test_odd_numbers_are_not_taken_for_case_names(text):
    with pytest.raises(ValueError):
        read_rows(f"N_x\tNxy\n{text}\t5", SIDE.columns(), "S")


def test_change_of_thickness_does_not_support_a_flange():
    found = []
    for t in (1, .999999, .99):
        w = ((0, 0, 0, 60, 1), (0, 0, 10, 0, 1), (10, 0, 40, 0, t), (0, 60, 10, 60, 1), (10, 60, 40, 60, t))
        part = Profile(name="P", material=PLATE.material, cases=(), shape="own", walls=w, h=0, b1=0, tw=0, length=200, onset="ultimate")
        checks = run(part, (15000, 0, 0))[1]
        found.append([checks[k].rf for k in ("crippling", "column")])
    assert found[1] == pytest.approx(found[0], rel=1e-3) and found[2] == pytest.approx(found[0], rel=0.03)
    assert found[2][0] <= found[0][0]


def test_hinge_over_the_rib_does_not_hide_torn_skin():
    part = replace(ZED, cs=1, cm=1, onset="ultimate", b=40, material=find("7075-T6", 1.6), skin=find("6061-T6", 1.6), length=350)
    plain = run(part, (-1250, 0, 0))[1]["strength"].rf
    assert plain < 1 and min(c.rf for c in run(part, (-1250, 0, 150))[1].values() if c.rf is not None) <= plain * 1.0001


def test_unequal_feet_give_the_same_result_mirrored():
    found = []
    for s in (1, -1):
        w = ((0, 0, 0, 28, 1.6), (0, 0, -12 * s, 0, 1.5), (0, 0, 12 * s, 0, 2.4))
        found.append(run(book(hole="", shape="own", walls=w, t=1.5, pitch=18, onset="ultimate"), (35 * s, 0))[1]["onset"].rf)
    assert found[0] == pytest.approx(found[1]) and found[0] < 1


def test_clad_stringer_yields_in_its_core():
    part = replace(ZED, material=find("2024-T3 Alclad", 1.5), tw=1.5, b=40, length=100, t=2.5, onset="ultimate")
    v = run(part, (1120, 0, 0))[1]["stringer"].sheet.values
    assert v["F_c"] == pytest.approx(219.88, rel=1e-3) and v["F_c"] < v["F_cyj"] * v["lam_v"]


def test_interaction_rule_holds_in_plasticity_with_a_third_load():
    """R_c + R_s² = 1,034 při zadaném zatížení."""
    assert run(replace(PLATE, a=100, b=100, t=2.4), (310, 60, 0, 155))[1]["onset"].rf == pytest.approx(0.9723, rel=1e-3)


def test_long_rectangular_holes_are_resolved():
    """Síť 24 × 18 dává 0,980 a dál klesá."""
    part = Web(name="W", material=PLATE.material, cases=(), hole="rect", h=200, b=200, d=160, height=40, radius=2, t=1, row=True,
               onset="ultimate")
    assert run(part, (2.75,))[1]["onset"].rf == pytest.approx(0.98, rel=0.006)


def test_skin_reserve_repeats_at_the_multiplied_load():
    part, load = replace(ZED, onset="ultimate", h=18, b=40, tw=2.5, t=2.5, length=400, rib=300, cm=1, cs=4), (116, 290, -116)
    rf = run(part, load)[1]["skin"].rf
    assert rf == pytest.approx(1.1978, rel=1e-3)
    assert run(part, tuple(rf * v for v in load))[1]["skin"].rf == pytest.approx(1, rel=1e-3)


def test_failed_joint_stays_visible_above_buckling():
    part = book(joint=400, rivets="countersunk")
    assert run(part, (40, 0))[1]["rivets"].state == BAD
    state, checks = run(part, (50, 0))
    assert state == BAD and checks["rivets"].rf == pytest.approx(0.28005, rel=1e-3) and checks["post"].state == BEYOND


def test_traces_of_shear_with_pressure_do_not_crash():
    part = replace(ZED, onset="ultimate", rib=500)
    found = [run(part, (300, shear, 10))[1]["onset"].rf for shear in (0, 1e-5, 1e-4, 1e-3)]
    assert found == pytest.approx([found[0]] * 4, rel=1e-4)


# páté kolo

@pytest.mark.parametrize("walls", [((0, 0, 20, 2, 2), (20, 2, 40, 0, 2)), ((0, 0, 40, 0, 2),), ((0, 0, 20, 0, 2), (20, 0, 40, 0, 1.5))])
def test_nearly_flat_sections_are_refused(walls):
    part = Profile(name="V", material=PLATE.material, cases=(), shape="own", walls=walls, h=0, b1=0, tw=0, length=100, onset="ultimate")
    assert any("15°" in str(n) for n in part.problems())
    bent = replace(part, walls=((0, 0, 20, 7, 2), (20, 7, 40, 0, 2)))
    for loads in ((500, 0, 0), (500, 1, 1), (-500, 1, 0)):
        assert run(bent, loads)[1]


def test_soft_stiffener_beside_flanged_holes_fails_also_outside_the_method():
    """Niu, rov. 13.3.3: I_s = 1908 mm⁴, potřeba je 2256 mm⁴."""
    part = book(h=15, b=150, d=100, material=find("7075-T6", 3.175), skin=find("7075-T6", 2.159), chord=find("7075-T6", 4),
                onset="ultimate")
    for other in (part, replace(part, rivets="countersunk"), replace(part, pitch=40)):
        state, checks = run(other, (75, 0))
        assert state == BAD and checks["stiffness"].rf == pytest.approx(0.8456, rel=1e-3)


def test_clad_sheet_between_rivets_buckles_at_the_core_stress():
    clad = find("2024-T3 Alclad", 1)
    part = replace(new_part("girder", "G", "S"), material=clad, tw=1, onset="percent", percent=20, end="inner", crush=200, modulus=1200,
                   pull=4500, joint=8000, seam=200, b=180, pitch=45, rivets="brazier")
    found = run(part, (116, 0))[1]["rivets"]
    v = found.sheet.values
    assert found.rf == pytest.approx(0.961, rel=2e-3) and v["F_rn"] == pytest.approx(0.9 * v["F_r"])


@pytest.mark.parametrize("loads", [(60, 0, 0, 0), (60, 0, 0, 40), (0, 0, 0, 80), (30, 30, 20, 20)])
def test_clad_plate_buckles_like_its_core(loads):
    clad = find("2024-T3 Alclad", 1)
    core = replace(clad, name="core", clad="", fcy=clad.core, core=0.0)
    part = replace(PLATE, a=100, b=60, t=1, material=clad)
    assert run(part, loads)[1]["onset"].rf == pytest.approx(run(replace(part, t=0.9, material=core), loads)[1]["onset"].rf)


# páté kolo dokončené

def _new(kind, **kw):
    return replace(new_part(kind, "P", "S"), onset="ultimate", **kw)


@pytest.mark.parametrize("value", ["(100)", "\u2212100", "\u2212100 N/mm", "1.5E\u22123", "5 %", "100 N / mm", "10 N/mm²", "10 N/mm2",
                                   "3 daN", "2 lb/in", "4 kN·m", "0.8 bar", "0.8bar", "3 dyn"])
def test_negative_numbers_in_any_notation_are_not_case_names(value):
    with pytest.raises(ValueError):
        read_rows(f"N_xy\tNx\n{value}\t5", PLATE.columns(), "S")
    assert read_rows("Let\tNx\n2g\t5", PLATE.columns(), "S")[0].name == "2g"


def test_thickness_step_does_not_hide_buckling_of_an_angle():
    found = []
    for t in (1.6, 1.5):
        part = _new("profile", shape="own", walls=((0, 0, 0, 25, 1.6), (0, 0, 12, 0, 1.6), (12, 0, 50, 0, t)), length=250)
        check = run(part, (3800, 0, 0))[1]["onset"]
        assert check.state == BAD
        found.append(check.rf)
        lines = moved_lines(part.section, check.picture)
        assert sum(float(np.abs(shift).max()) > 1e-6 for _, shift in lines) == (1 if t == 1.6 else 2)
    assert found == pytest.approx([0.9636, 0.8201], rel=1e-3)


def test_shallow_bends_do_not_depend_on_the_order_of_walls():
    walls = ((0, 4, 20, 0, 1.6), (20, 0, 40, 0, 1.6), (40, 0, 60, 4, 1.6))
    for order in itertools.permutations(walls):
        assert any("15°" in str(n) for n in _new("profile", shape="own", walls=order, length=150).problems())
    found = []
    for order in itertools.permutations((*walls, (60, 4, 60, 30, 1.6))):
        turned = tuple(w if n % 2 else (*w[2:4], *w[:2], w[4]) for n, w in enumerate(order))
        checks = run(_new("profile", shape="own", walls=turned, length=150), (3200, 0, 32))[1]
        found.append(tuple(round(checks[k].rf, 6) for k in ("onset", "crippling", "column")))
    assert len(set(found)) == 1


@pytest.mark.parametrize("loads", [(-15000, 100, 0), (-15000, -100, 0), (-5000, 0, 60)])
def test_mostly_pulled_angle_is_computed(loads):
    checks = run(_new("profile", shape="L"), loads)[1]
    assert checks["column"].rf and checks["onset"].rf
    if loads[1] == 100:
        assert checks["onset"].state == OK
        assert checks["column"].rf == pytest.approx(0.5523, rel=1e-3)


def test_pressure_alone_needs_the_wrinkling_limit_too():
    part = _new("panel", shape="H", b1=20, b=80, h=20, length=450, t=1.2, d=3, offset=13, cm=1, cs=1, pull=1500)
    assert run(replace(part, pitch=42), (0, 0, 135))[1]["bending"].state == BAD
    state, checks = run(replace(part, pitch=45), (0, 0, 135))
    assert state == BEYOND and checks["bending"].state == BEYOND
    assert run(replace(part, pitch=45), (0, 0, 200))[1]["bending"].state == BAD                # co nevyhoví i bez ní, nevyhovuje


def test_stiffener_beside_flanged_holes_needs_the_area_also_below_buckling():
    part = _new("girder", hole="flanged", d=70, h=16, b1=13, tw=1.5, seam=200, joint=5000, crush=200, modulus=1200, pull=3000, end="inner")
    state, checks = run(part, (10, 0))
    assert state == BEYOND and checks["stiffness"].state == BEYOND
    assert run(replace(part, h=18, b1=16), (10, 0))[1]["stiffness"].state == OK


def test_known_part_of_a_bending_reserve_counts_in_shear():
    part = _new("panel", shape="H", b1=20, b=80, h=20, length=450, t=1.2, d=3, offset=13, cm=1, cs=1, pitch=60, pull=1500)
    state, checks = run(part, (0, 80, 100))
    assert checks["bending"].state == BEYOND and checks["shear"].rf == pytest.approx(0.9866, rel=1e-3) and state == BAD
    checks = run(replace(part, pitch=45), (0, 55, 135))[1]                          # horní odhad vyhovění nedokazuje
    assert checks["bending"].state == checks["shear"].state == BEYOND


@pytest.mark.parametrize("shape", ["U", "Z", "L", "H", "O"])
def test_clad_column_is_as_stiff_as_its_core(shape):
    clad = find("2024-T3 Alclad", 1.2)
    part = _new("profile", shape=shape, tw=1.2, length=1200, material=clad)
    thin = replace(clad, clad="", core=0.0)
    if shape == "O":                                                                # jádro trubky má střednice na stejném místě
        core = replace(part, tw=1.08, h=part.h - 0.12, b1=part.b1 - 0.12, material=thin)
    else:
        core = replace(part, shape="own", walls=tuple((*w[:4], 0.9 * w[4]) for w in part.outline), material=thin)
    for loads, name in (((300, 0, 0), "P_cr"), ((0, 50, 0), "x_M")):
        one, two = (run(p, loads)[1]["column"].sheet.values.get(name, 0.0) for p in (part, core))
        assert one == pytest.approx(two, rel=1e-6)


def test_clad_stringer_is_as_stiff_as_its_core():
    clad = find("2024-T3 Alclad", 1.2)
    for shape, length, flow in (("Z", 400, 45), ("H", 1000, 173)):
        part = _new("panel", shape=shape, length=length, material=clad, pull=3000)
        thin = tuple((*w[:4], 0.9 * w[4]) for w in part.outline)
        core = replace(part, shape="own", walls=thin, material=replace(clad, clad="", core=0.0))
        one, two = (run(p, (flow, 0, 0))[1] for p in (part, core))
        assert one["onset"].rf == pytest.approx(two["onset"].rf, rel=1e-3)
        if shape == "H":                                                            # dlouhý panel, rozhoduje pružný vzpěr
            assert one["column"].state == BAD and one["column"].rf == pytest.approx(two["column"].rf, rel=0.02)


def test_restraint_of_the_strong_axis_does_not_help_the_weak_one():
    part = _new("profile", shape="U", tw=1.5, length=1000, material=find("2024-T3 Alclad", 1.5))
    for cy in (1, 2, 4):
        assert run(replace(part, cy=cy), (6000, 0, 0))[1]["column"].rf == pytest.approx(0.9552, rel=1e-3)


def test_distortion_is_found_also_with_mixed_end_restraints():
    """Uložení pro ohyb k ose y se I profilu, který vybočí do strany, netýká."""
    part = _new("profile", shape="I", h=80, b1=15, b2=15, tw=1, length=200)
    one, two = (run(replace(part, cy=cy), (1000, 0, 0))[1]["column"] for cy in (1, 4))
    assert two.sheet.values["F_d"] < 0.9 * two.sheet.values["P_cr"] / part.section.area
    assert two.rf == pytest.approx(one.rf, rel=0.02)


def test_more_restraint_never_hides_a_distortion_wave():
    part = replace(_new("profile", shape="U", h=60, b1=25, b2=25, c1=8, c2=8, tw=1, length=400), onset="limit")
    found = [run(replace(part, cy=cy), (16000, 0, 0))[1]["column"].rf for cy in (1, 1.5, 2, 3, 4)]
    assert found == pytest.approx([found[0]] * 5, rel=2e-3) and found[0] < 1


def test_thinner_half_of_a_web_does_not_stiffen_the_column():
    part = _new("profile", shape="I", h=80, b1=15, b2=15, tw=1, length=230, cz=2)
    found = []
    for t in (1, 0.99999, 0.9):
        walls = ((0, 0.5, 0, 40, 1), (0, 40, 0, 79.5, t), *part.outline[1:])
        found.append(run(replace(part, shape="own", walls=walls), (9000, 0, 0))[1]["column"].rf)
    assert found[1] == pytest.approx(found[0], rel=0.01) and found[2] < found[0]


def test_free_ends_with_any_mix_of_restraints_are_computed():
    for shape in "UZLH":
        for cy, cz, ct in itertools.product((0.5, 1, 4), repeat=3):
            part = _new("profile", shape=shape, h=40, b1=20, b2=20, tw=1, length=300, cy=cy, cz=cz, ct=ct)
            assert run(part, (500, 5, 0))[1]["column"].rf > 0


# ── šesté kolo ──────────────────────────────────────────────────────────────

def test_thinner_part_of_a_stringer_web_does_not_help_against_wrinkling():
    found = []
    for t in (1.6, 1.5):
        walls = ((0, 0, 24, 0, 1.6), (0, 0, 0, 10, 1.6), (0, 10, 0, 30, t), (0, 30, 18, 30, 1.6))
        part = _new("panel", pull=2500, shape="own", walls=walls, b=70, t=2, offset=17, length=200)
        found.append(run(part, (715, 0, 0))[1]["wrinkling"])
    assert found[1].sheet.values["b_w"] == 30 and found[1].rf == pytest.approx(0.8953, rel=1e-3)
    assert found[1].rf < found[0].rf


@pytest.mark.parametrize("air", [50, -50])
def test_pressure_alone_needs_rivets_that_hold_the_skin(air):
    part, loads = _new("panel", pull=0), (0, 0, air)
    assert run(part, loads)[1]["bending"].state == OPEN
    found = [run(replace(part, pull=pull), loads)[1]["bending"].rf for pull in (20, 60, 200, 600, 2000)]
    assert found == sorted(found) and found[0] < 0.5 and found[-1] > 1.5


def test_net_section_at_a_hole_does_not_yield_at_limit_load():
    part = _new("web", hole="rect", t=2.5, d=65, height=50, radius=5, row=False)
    v = run(part, (92,))[1]["strength"].sheet.values
    edge = 6 * v["V_1"] * v["a_1y"] / (part.t * v["v_1y"] ** 2) * v["j_l"]
    assert v["RF_1y"] <= v["F_y"] / edge < 1 and v["RF_1u"] > 1


def test_weak_stiffener_rivets_fail_whatever_the_joint():
    part = replace(_new("girder", hole="flanged", d=65, seam=200, crush=200, modulus=1200, pull=1500, end="inner"), onset="limit")
    found = [run(replace(part, joint=joint), (22, 0))[1]["rivets"] for joint in (0, 500, 5000)]
    assert {c.state for c in found} == {BAD} and len({round(c.rf, 6) for c in found}) == 1


@pytest.mark.parametrize("shape", ["Z", "L", "U"])
@pytest.mark.parametrize("loads", [(0, 20, -20), (0, 20, 20), (1500, 0, 0), (1000, 10, -5)])
def test_mixed_restraint_lies_between_the_looser_and_the_stiffer(shape, loads):
    part = _new("profile", shape=shape, length=1500, h=30, b1=15, tw=1.2)
    for low, high in ((0.25, 1), (0.25, 1.5), (1, 2), (1, 4)):
        found = [run(replace(part, cy=y, cz=z), loads)[1]["column"].rf for y, z in ((low, low), (low, high), (high, low), (high, high))]
        assert found[0] * 0.999 <= min(found[1:3]) and max(found[1:3]) <= found[3] * 1.001, (low, high, found)


def test_detailed_sheet_shows_the_failing_case():
    part = _new("girder", crush=200, cases=(Case("A", (0, 1000)), Case("B", (0, 12000))))
    result = solve_part(Project((part,)), part)
    assert [(i, c.state) for i, c in worst_cases(result) if c.key == "chord"] == [(1, BAD)]


def test_trace_of_shear_in_a_tensioned_panel_does_not_crash():
    part = _new("panel", b=105.191, c=1.3449, cs=2.9208, d=2.7208, pitch=20, rib=0)
    state, checks = run(part, (-31.892, 0.00031892, 0))
    assert state == OK and checks["shear"].rf > 1000


def test_worse_rivet_row_governs_bending():
    """V tlaku rozhodují nýty levé paty, v ohybu zvlnění u širší pravé."""
    walls = ((-14, 0, 0, 0, 1.6), (0, 0, 0, 25, .9), (0, 25, 22, 25, 1.6), (22, 25, 22, 0, .9), (22, 0, 54, 0, 1.6))
    part = _new("panel", shape="own", walls=walls, b=120, t=1.6, length=600, pull=2000)
    state, checks = run(part, (0, 0, -100))
    mirrored = replace(part, walls=tuple((-y1, z1, -y2, z2, t) for y1, z1, y2, z2, t in walls))
    assert state == BAD and checks["bending"].rf == pytest.approx(0.9166, rel=1e-3)
    assert run(mirrored, (0, 0, -100))[1]["bending"].rf == pytest.approx(checks["bending"].rf, rel=1e-6)


def _foot(*cuts, last=1.6, **changed):
    """Výztuha Z s patou 32 mm rozdělenou v bodech ``cuts``; poslední kus může být tenčí."""
    ends = [0, *cuts, 32]
    foot = [(a, 0, b, 0, last if b == 32 else 1.6) for a, b in itertools.pairwise(ends)]
    return _new("panel", shape="own", walls=(*foot, (0, 0, 0, 30, 1.4), (0, 30, 18, 30, 1.6)), b=70, t=2, length=200, pull=2500, **changed)


@pytest.mark.parametrize("offset", [0, 8, 25])
def test_dividing_the_foot_does_not_move_the_rivets(offset):
    whole = _foot(offset=offset)
    for cuts in ((20,), (10, 16), (5, 24)):
        part = _foot(*cuts, offset=offset)
        assert (part.rows[0].y, part.rows[0].width, *part.feet) == pytest.approx((whole.rows[0].y, 32, *whole.feet))
        found = run(part, (400, 10, 5))[1]
        for key, check in run(whole, (400, 10, 5))[1].items():
            assert found[key].state == check.state and (found[key].rf or 0) == pytest.approx(check.rf or 0, rel=5e-3), (cuts, key)


def test_thinner_tip_of_the_foot_does_not_help():
    assert run(_foot(20, last=1.5), (660, 0, 0))[1]["wrinkling"].rf <= run(_foot(), (660, 0, 0))[1]["wrinkling"].rf


def test_yield_at_a_hole_is_checked_in_its_own_section():
    part = _new("web", hole="round", d=22, t=3, b=70, h=60, edge="C")
    state, checks = run(part, (331,))
    v, a = checks["strength"].sheet.values, np.linspace(0, 11, 2001)
    wide = 30 - np.sqrt(121 - a ** 2)
    worst = (v["V_2"] * v["j_l"] / 3 * np.hypot(6 * a / wide ** 2, math.sqrt(3) / wide)).max()
    assert state == BAD and v["RF_2y"] == pytest.approx(v["F_y"] / worst, rel=1e-4)


def test_stringer_stress_is_even_with_floating_frames():
    """NACA TN 2661, kap. 10.8."""
    part = replace(SIDE, onset="percent", percent=40, reason="test")
    fixed, floating = (run(replace(part, floating=f), (0, 90, 0))[1]["shear"].sheet.values["m"] for f in (False, True))
    assert fixed > 1 and floating == 1


def test_ring_thicker_than_the_stock_of_the_web():
    part = _new("girder", hole="ring", d=60, ring=24, ring_t=4, hold=18000, seam=200, crush=200, modulus=1200, pull=3000, joint=5000,
                end="inner")
    ring = run(part, (15, 0))[1]["ring"]
    assert ring.state == OK and ring.sheet.values["F_su"] == part.skin.fsu
    weaker = replace(part, skin=find("2024-T351", 6.35), ring_t=14)      # 262 proti 255,1 MPa; graf takový prstenec nezná
    assert run(weaker, (15, 0))[1]["ring"].state == BEYOND
    own = replace(part, skin=replace(part.skin, name="2024-T3 kopie"))
    state, checks = run(own, (15, 0))
    assert state != OK and checks["ring"].state == BEYOND and "3.25" in say(checks["ring"].reason).replace(",", ".")


@pytest.mark.parametrize("part, loads, key", [
    (_new("plate", a=120, b=35, t=1.6, rivets="universal", pitch=40, material=find("7075-T6", 1.6)), (610, 0, 0, 0), "rivets"),
    (_new("plate", a=120, b=35, t=1.6, material=find("7075-T6", 1.6)), (350, 0, 0, 300), "onset"),
    (_new("plate", a=120, b=35, t=1.6, material=find("7075-T6", 1.6)), (350, 0, 0, 0), "onset"),
    (_new("panel", skin=find("7075-T6", 3.2), t=3.2, b=70, pull=3000), (400, 0, 0), "onset"),
    (_new("web", hole="round", d=22, t=3, b=70, h=60, edge="C", material=find("7075-T6", 3)), (331,), "onset")])
def test_sheet_shows_what_an_estimated_exponent_does(part, loads, key):
    """List ukáže přesně to, co vyjde po zadání jiného exponentu."""
    check = run(part, loads)[1][key]
    text = say(check.sheet.steps[-1].text)
    for by in (1 / 1.5, 1.5):
        guessed = {k: m for k in ("material", "skin") if (m := getattr(part, k, None)) and not m.n_source}
        changed = {k: replace(m, n=m.n * by, n_source="test") for k, m in guessed.items()}
        assert f"{math.floor(run(replace(part, **changed), loads)[1][key].rf * 1000) / 1000:.3f}" in text


@pytest.mark.parametrize("radius, pieces", [(1, 1), (3, 1), (3, 2), (3, 3), (5, 4)])
@pytest.mark.parametrize("offset", [0, 12])
def test_rounded_corner_of_the_foot_is_not_the_web(radius, pieces, offset):
    """Zaoblení z krátkých stěn: výška stojiny i poloha nýtů se měří jako u ostrého rohu."""
    turn = [(radius * (1 - math.cos(a)), radius * (1 - math.sin(a))) for a in np.linspace(0, math.pi / 2, pieces + 1)]
    walls = ((0, 30, 0, radius, 1.6), *((*a, *b, 1.6) for a, b in itertools.pairwise(turn)), (radius, 0, 32, 0, 1.6), (0, 30, 18, 30, 1.6))
    sharp = ((0, 30, 0, 0, 1.6), (0, 0, 32, 0, 1.6), (0, 30, 18, 30, 1.6))
    a, b = (run(_new("panel", shape="own", walls=w, b=70, t=2, length=200, pull=2500, offset=offset), (600, 0, 0))[1]["wrinkling"]
            for w in (walls, sharp))
    assert [a.sheet.values[k] for k in ("b_w", "b_o", "t_w")] == pytest.approx([b.sheet.values[k] for k in ("b_w", "b_o", "t_w")])
    assert a.rf == pytest.approx(b.rf, rel=0.03)


def test_thinner_foot_beyond_the_rivets_does_not_help():
    """Mezi stojinou a nýty se pata nemění, tenčí je jen její volný konec."""
    found = []
    for t in (2, 1.6, 1.2):
        walls = ((0, 0, 14, 0, 2), (14, 0, 20, 0, t), (0, 0, 0, 30, .9), (0, 30, -18, 30, 1.6))
        part = _new("panel", shape="own", walls=walls, t=2, b=70, length=200, offset=10, pull=2500)
        found.append(run(part, (460, 0, 0))[1]["wrinkling"])
    assert {c.sheet.values["t_a"] for c in found} == {2} and found[0].rf > found[1].rf > found[2].rf


def test_foot_between_two_webs_does_not_depend_on_the_order():
    feet = (((0, 0, 16, 0, 1.6), (16, 0, 32, 0, 1.5)), ((32, 0, 16, 0, 1.5), (16, 0, 0, 0, 1.6)))
    bent = _new("panel", shape="own", b=130, t=1.6, length=200, pull=2500, walls=(
        (0, 30, 0, 3, 1.6), (0, 3, 3, 0, 1.6), (3, 0, 18, 0, 1.6), (18, 0, 18, 30, 1.6)))
    turned = replace(bent, walls=tuple((-a, b, -c, d, t) for a, b, c, d, t in bent.walls))
    a, b = (run(p, (200, 0, 20))[1]["bending"].rf for p in (bent, turned))
    assert bent.rows[0].width == 18 and a == pytest.approx(b)
    for offset in (0, 10, 24):
        a, b = (run(_new("panel", shape="own", walls=(*foot, (0, 0, 0, 25, .9), (32, 0, 32, 25, 1.6)), t=2, b=70, length=200, pull=2500,
                         offset=offset), (350, 0, 0))[1]["wrinkling"] for foot in feet)
        assert a.rf == pytest.approx(b.rf) and (offset or a.sheet.values["t_w"] == .9)


def test_lip_of_the_foot_is_not_the_web():
    walls = ((0, 0, -15, 0, 1.6), (-15, 0, -32, 0, 1.5), (0, 0, 1, .27, .9), (1, .27, 1.73, 1, .9), (1.73, 1, 2, 2, .9), (2, 2, 2, 30, .9),
             (2, 30, 20, 30, 1.6), (-32, 0, -32, 7, 1.5))
    v = run(_new("panel", shape="own", walls=walls, t=2, b=70, length=200, pull=2500), (400, 0, 0))[1]["wrinkling"].sheet.values
    assert (v["b_w"], v["t_w"], v["b_o"]) == pytest.approx((30, .9, 17))


@pytest.mark.parametrize("loads, key", [((160, 0, 0), "wrinkling"), ((100, 0, -40), "wrinkling"), ((0, 0, 80), "bending"),
                                        ((0, 0, -80), "bending")])
def test_asked_rivet_strength_is_enough_and_needed(loads, key):
    walls = ((-32, 0, 0, 0, 1.6), (0, 0, 0, 25, .9), (0, 25, 22, 25, 1.6), (22, 25, 22, 0, .9), (22, 0, 36, 0, 1.6))
    for side in (1, -1):
        part = _new("panel", shape="own", walls=tuple((side * a, b, side * c, d, t) for a, b, c, d, t in walls), b=120, t=1.6, length=600)
        for required in (1.0, 1.03):
            check = run(part, loads, required=required)[1][key]
            need = check.reason[1]["p"]
            assert check.state == OPEN
            assert run(replace(part, pull=need), loads, required=required)[1][key].state == OK
            assert run(replace(part, pull=need - 2), loads, required=required)[1][key].state == BAD


def test_note_on_the_exponent_says_what_is_missing():
    check = run(_new("panel", skin=find("7075-T6", 2), b=70, t=2, pull=3000, tw=1.6, length=300), (0, 470, 0))[1]["shear"]
    a, b = check.sheet.steps[-1].text[1]["a"], check.sheet.steps[-1].text[1]["b"]
    assert a == ("zůstane neposouzená", {}) and b[1]["x"] == "1.023"


def test_damaged_file_without_parts_keeps_the_open_project(app, tmp_path):
    session = Session(Project((_new("plate"),)))
    data = json.loads(to_text(session.project))
    for broken in ({**data, "parts": []}, {**data, "parts": [{**data["parts"][0], "cases": []}]}):
        path = tmp_path / "a.stab"
        path.write_text(json.dumps(broken), encoding="utf-8")
        with pytest.raises(FileError):
            session.open(path)
        assert session.part.KIND == "plate" and session.case_result


@pytest.mark.parametrize("web", [
    ((0, 0, 0, 12), (0, 12, 3, 15), (3, 15, 3, 32)), ((0, 0, 0, 12), (0, 12, 5, 15), (5, 15, 5, 32)),
    ((0, 0, 0, 12), (0, 12, 2, 16), (2, 16, 2, 32)), ((0, 0, 0, 25), (0, 25, 3, 28), (3, 28, 3, 32)),
    tuple((0, z, 0, z + 4) for z in range(0, 32, 4))])
def test_joggled_web_is_measured_whole(web):
    """Prolomení stojinu nepodepře a nýty se měří od její části u paty."""
    end = web[-1][2]
    part = _new("panel", shape="own", walls=((0, 0, 20, 0, 1.6), *((*w, 1.2) for w in web), (end, 32, end - 18, 32, 1.6)), b=140, t=1.6,
                length=300, pull=3000)
    v = run(part, (150, 0, 0))[1]["wrinkling"].sheet.values
    assert (v["b_w"], v["b_o"], v["t_w"]) == pytest.approx((32, 10, 1.2))


def test_sloped_wall_between_foot_and_web_counts_as_web():
    walls = ((0, 0, 20, 0, 1.6), (0, 0, -10, 6, 1.6), (-10, 6, -10, 30, 1.2), (-10, 30, -25, 30, 1.6))
    v = run(_new("panel", shape="own", walls=walls, b=140, t=1.6, length=300, pull=3000), (150, 0, 0))[1]["wrinkling"].sheet.values
    assert (v["b_w"], v["b_o"], v["t_w"]) == pytest.approx((24 + math.hypot(10, 6), 10, 1.2))


def test_inclined_web_of_two_thicknesses_is_one_web():
    """Klobouk se stojinou pod 40°: rozhoduje celá délka a tenčí kus."""
    walls = ((-25, 0, 0, 0, 1.6), (0, 0, 12, 10, 1.6), (12, 10, 30, 25, .9), (30, 25, 48, 25, 1.6), (48, 25, 66, 10, .9),
             (66, 10, 78, 0, 1.6), (78, 0, 103, 0, 1.6))
    state, checks = run(_new("panel", shape="own", walls=walls, b=140, t=2.5, length=200, pull=2500), (435, 0, 0))
    v = checks["wrinkling"].sheet.values
    assert state == BAD and (v["b_w"], v["t_w"], v["b_o"]) == pytest.approx((math.hypot(30, 25), .9, 12.5))


def test_long_lip_near_the_rivets_does_not_replace_the_web():
    part = _new("panel", shape="Z", h=22, b1=15, b2=24, c2=12, tw=.9, t1=1.6, t2=1.6, t=2, b=80, length=200, pull=2500, offset=14)
    state, checks = run(part, (400, 0, 0))
    v = checks["wrinkling"].sheet.values
    assert state == BAD and (v["b_w"], v["t_w"], v["b_o"]) == pytest.approx((20.4, .9, 14))


def test_empty_rivet_distance_is_the_middle_between_rounded_webs():
    walls = ((0, 3, 3, 0, 1.6), (3, 0, 29, 0, 1.6), (29, 0, 32, 3, 1.6), (0, 3, 0, 24, .9), (32, 3, 32, 24, 1.6))
    part = _new("panel", shape="own", walls=walls, b=70, t=2, length=200, pull=2500)
    assert part.rows[0].y == pytest.approx(replace(part, offset=16).rows[0].y)


def test_web_that_returns_after_a_joggle_is_measured_whole():
    walls = ((0, 0, 24, 0, 1.6), (0, 0, 0, 10, .9), (0, 10, 3, 12, .9), (3, 12, 3, 18, .9), (3, 18, 0, 20, .9), (0, 20, 0, 30, .9),
             (0, 30, -16, 30, 1.6))
    state, checks = run(_new("panel", shape="own", walls=walls, b=70, t=2, length=200, pull=2500), (445, 0, 0))
    assert state == BAD and checks["wrinkling"].sheet.values["b_w"] == pytest.approx(30)


@pytest.mark.parametrize("shape", ["L", "Z", "U"])
def test_slenderness_limit_takes_outside_dimensions(shape):
    """Lemované otvory: výška i pata výztuhy se měří přes vnější líce, jak jsou zadané."""
    part = book(shape=shape, h=39, b1=25.4)
    assert legs(part) == pytest.approx((25.4, 39)) and run(part)[0] == BEYOND and run(replace(part, h=37))[0] != BEYOND


def test_asked_rivet_strength_warns_about_shear():
    part = _new("panel", b=80, t=1.6, length=400, tw=1.6, rib=200)
    for key, loads in (("bending", (100, 120, -30)), ("shear", (100, 120, -30)), ("bending", (100, 0, -30))):
        text = say(run(part, loads, required=1.1)[1][key].reason)
        assert "416" in text and ("se smykem může být potřeba víc" in text) == bool(loads[1])
    assert run(replace(part, pull=416), (100, 0, -30), required=1.1)[0] == OK


@pytest.mark.parametrize(("walls", "options", "flow", "want"), [
    # plochý klobouk s lemy: stojina končí u vrcholu, nepokračuje přes něj až k protějšímu lemu
    (((-20, 0, 0, 0, 1.6), (0, 0, 32, 14, 1.2), (32, 14, 54, 14, 1.6), (54, 14, 86, 0, 1.2), (86, 0, 106, 0, 1.6), (-20, 0, -20, 6, 1.6),
      (106, 0, 106, 6, 1.6)), {"b": 140, "t": 2.4, "pitch": 40, "pull": 550}, 380, (math.hypot(32, 14), 1.2, 10)),
    # široké prolomení, za kterým stojina pokračuje
    (((0, 0, -24, 0, 1.6), (0, 0, 0, 13, .9), (0, 13, 8, 16, .9), (8, 16, 8, 32, .9), (8, 32, 26, 32, 1.6)), {}, 410, (32, .9, 12)),
    # šikmý přechod od paty ze dvou tlouštěk
    (((0, 0, -24, 0, 1.6), (0, 0, 5, 2, 1.6), (5, 2, 15, 6, .9), (15, 6, 15, 30, 1.2), (15, 30, 33, 30, 1.6)), {"offset": 13}, 410,
     (24 + math.hypot(15, 6), .9, 13))])
def test_web_of_own_section_is_found_whole(walls, options, flow, want):
    part = _new("panel", shape="own", walls=walls, **{"b": 80, "t": 2, "length": 200, "pull": 2500, **options})
    state, checks = run(part, (flow, 0, 0))
    v = checks["wrinkling"].sheet.values
    assert state == BAD and (v["b_w"], v["t_w"], v["b_o"]) == pytest.approx(want)


@pytest.mark.parametrize("shape", ["Z", "U"])
def test_lip_as_high_as_the_web_is_still_a_lip(shape):
    part = _new("panel", shape=shape, h=26, b1=15, b2=24, c2=23, tw=.9, t1=1.4, t2=1.6, t=2, b=80, length=200, pull=2500, offset=14)
    state, checks = run(part, (450, 0, 0))
    v = checks["wrinkling"].sheet.values
    assert state == BAD and (v["b_w"], v["t_w"], v["b_o"]) == pytest.approx((24.5, .9, 14))


@pytest.mark.parametrize(("sizes", "name", "slim"), [
    ({"shape": "L", "h": 36, "b1": 28.5, "tw": 2.4, "t1": 3.2}, "h/t", "15"),
    ({"shape": "Z", "h": 35, "b1": 20, "b2": 30, "tw": 3.175}, "b2/t", "9")])
def test_slenderness_takes_the_thickness_and_name_of_its_own_wall(sizes, name, slim):
    trouble = outside(book(**sizes))
    assert trouble and f"{name} = {slim}" in say(trouble)


def test_shear_stays_open_when_wrinkling_lacks_the_rivet_strength():
    part = _new("panel", b=80, t=1.6, length=400, tw=1.6, rib=200)
    assert run(part, (100, 120, 0), required=1.1)[1]["shear"].state == OPEN
    assert [run(replace(part, pull=p), (100, 120, 0), required=1.1)[1]["shear"].state for p in (239, 250)] == [BAD, OK]


_HAT = ((28, 0, 52, 0, 1.6), (52, 0, 64.7, 6.35, 1.6), (64.7, 6.35, 90.1, 19.05, .9), (90.1, 19.05, 110.1, 19.05, 1.6),
        (110.1, 19.05, 135.5, 6.35, .9), (135.5, 6.35, 148.2, 0, 1.6), (148.2, 0, 172.2, 0, 1.6))
_SIDE = ((0, 0, 1, .09, 1.2), (1, .09, 2, .36, 1.2), (2, .36, 32, 14, 1.2))


@pytest.mark.parametrize(("walls", "options", "flow", "want"), [
    # sklon přesně 1 : 2 ze dvou tlouštěk; rozhodovalo zaokrouhlení souřadnic
    *((tuple((a - d, b, c - d, e, t) for a, b, c, e, t in _HAT), {"b": 160, "t": 2.4}, 360, (math.hypot(38.1, 19.05), .9, 12))
      for d in (0, .1, 28, 100)),
    # prolomení stejně dlouhé jako zbytek stojiny nad ním
    (((-24, 0, 0, 0, 1.6), (0, 0, 0, 25, 1.2), (0, 25, 6.4, 25, 1.2), (6.4, 25, 6.4, 31.4, .9), (6.4, 31.4, 24.4, 31.4, 1.6)), {}, 420,
     (31.4, .9, 12)),
    # šikmý přechod ze dvou kusů, z nichž každý sám je krátký
    (((-24, 0, 0, 0, 1.6), (0, 0, -5, 5, 1.2), (-5, 5, -10, 10, .9), (-10, 10, -10, 32, .9), (-10, 32, -28, 32, 1.6)), {}, 430,
     (22 + math.hypot(10, 10), .9, 12)),
    # plochý klobouk se zaoblenou patou
    (((-20, 0, 0, 0, 1.6), *_SIDE, (32, 14, 54, 14, 1.6), *((86 - a, b, 86 - c, d, t) for a, b, c, d, t in _SIDE), (86, 0, 106, 0, 1.6)),
     {"b": 140, "t": 2.4, "pitch": 40, "offset": 12}, 460, (14 * math.hypot(30, 13.64) / 13.64, 1.2, 12))])
def test_web_does_not_depend_on_rounding_or_pieces(walls, options, flow, want):
    part = _new("panel", shape="own", walls=walls, **{"b": 80, "t": 2, "length": 200, "pull": 2500, **options})
    state, checks = run(part, (flow, 0, 0))
    v = checks["wrinkling"].sheet.values
    assert state == BAD and (v["b_w"], v["t_w"], v["b_o"]) == pytest.approx(want)


@pytest.mark.parametrize("web", [
    ((0, 0, 0, 32),), ((0, 0, 0, 14), (0, 14, 3, 17), (3, 17, 3, 32)), ((0, 0, 0, 14), (0, 14, 4, 16), (4, 16, 4, 32)),
    ((0, 0, 0, 14), (0, 14, 4, 14), (4, 14, 4, 32))])
def test_joggled_z_keeps_the_limit_from_short_panel_tests(web):
    """Prolomení mírnější než 45° ubralo omezení podle zkoušek krátkých panelů a RF vzpěru vyskočilo o desetinu."""
    end = web[-1][2]
    part = _new("panel", shape="own", walls=((0, 0, -22, 0, 1.6), *((*w, 1.2) for w in web), (end, 32, end + 20, 32, 1.6)), b=160, t=1.6,
                length=250, pull=2000)
    for p in (part, replace(part, walls=part.walls[::-1])):
        check = run(p, (250, 0, 0))[1]["column"]
        assert "P_g" in check.sheet.values and check.rf == pytest.approx(.979, abs=.003)


def test_bend_of_exactly_fifteen_degrees_does_not_depend_on_position():
    a, b = math.cos(math.radians(75)) * 20, math.sin(math.radians(75)) * 20
    walls = ((0, 0, -22, 0, 1.6), (0, 0, 0, 12, 1.2), (0, 12, a, 12 + b, 1.2), (a, 12 + b, a + 18, 12 + b, 1.6))
    found = {round(run(_new("panel", shape="own", walls=tuple((y + d, z, y2 + d, z2, t) for y, z, y2, z2, t in walls), b=160, t=1.6,
                            length=250, pull=2000), (250, 0, 0))[1]["column"].rf, 6) for d in (0, 1.37, -29.351, 11.637, 62.84)}
    assert len(found) == 1


def _chain(points, thick, **options):
    walls = tuple((*a, *b, t) for a, b, t in zip(points[:-1], points[1:], thick, strict=True))
    return _new("panel", shape="own", walls=walls, **options)


_SLOPED = [(-22, 0), (0, 0), (22, 10), (31, 11.2), (37.6, 14.2)]


@pytest.mark.parametrize(("points", "thick", "options", "flow", "want"), [
    (_SLOPED + [(95.2 - y, z) for y, z in _SLOPED[::-1]], [1.6, 1.2, .9, .9, .9, .9, .9, 1.2, 1.6], {"b": 155, "t": 2.4, "offset": 12}, 360,
     (14.2 * math.hypot(22, 10) / 10, .9)),
    ([(-24, 0), (0, 0), (0, 24), (7, 26), (7, 32), (25, 32)], [1.6, 1.2, 1.2, .9, 1.6], {"b": 80, "t": 2}, 420, (32, .9))])
def test_short_web_above_a_joggle_still_belongs_to_the_web(points, thick, options, flow, want):
    state, checks = run(_chain(points, thick, length=200, pull=2500, **options), (flow, 0, 0))
    v = checks["wrinkling"].sheet.values
    assert state == BAD and (v["b_w"], v["t_w"]) == pytest.approx(want)


@pytest.mark.parametrize(("points", "thick", "options", "flow", "rf"), [
    ([(-18, 0), (0, 0), (24, 20), (44, 20), (68, 0), (86, 0)], [1] * 5, {"b": 180, "t": 2.5, "length": 250, "offset": 8}, 510, .9495),
    ([(-22, 0), (0, 0), (0, 10), (5, 13), (5, 19), (0, 22), (0, 32), (20, 32)], [1.6, *[1.2] * 5, 1.6],
     {"b": 90, "t": 2.4, "length": 200, "offset": 9}, 640, .9459)])
def test_hat_with_flat_sides_and_z_joggled_twice_keep_the_limit_from_tests(points, thick, options, flow, rf):
    part = _chain(points, thick, pull=2000, pitch=24, **options)
    for p in (part, replace(part, walls=part.walls[::-1])):
        state, checks = run(p, (flow, 0, 0))
        assert state == BAD and "P_g" in checks["column"].sheet.values and checks["column"].rf == pytest.approx(rf, abs=1e-4)


@pytest.mark.parametrize(("points", "limited"), [
    ([(-22, 0), (0, 0), (0, 30), (20, 30)], True), ([(22, 0), (0, 0), (0, 30), (20, 30)], True), ([(-22, 0), (0, 0), (0, 30)], False),
    ([(-22, 0), (0, 0), (0, 30), (20, 30), (20, 23)], False), ([(-22, 7), (-22, 0), (0, 0), (0, 30), (20, 30)], False),
    ([(0, 30), (0, 0), (24, 0), (24, 30)], False), ([(-20, 0), (0, 0), (5, 30), (25, 30), (30, 0), (50, 0)], True),
    ([(-20, 6), (-20, 0), (0, 0), (5, 30), (25, 30), (30, 0), (50, 0), (50, 6)], False)])
def test_limit_from_short_panel_tests_is_only_for_plain_z_u_and_hat(points, limited):
    part = _chain(points, [1.6] * (len(points) - 1), b=150, t=1.6, length=250, pull=2500)
    assert ("P_g" in run(part, (200, 0, 0))[1]["column"].sheet.values) == limited


def test_foot_reaches_to_a_rounded_lip():
    """Poloměr u krátkého lemu patu nezkrátí, prázdná vzdálenost nýtů je dál střed mezi stojinou a lemem."""
    points = [(24, 7), (24, 4), (22.83, 1.17), (20, 0), (0, 0), (0, 30), (-18, 30)]
    row, = _chain(points, [1.6, 1.6, 1.6, 1.6, 1.2, 1.6], b=150, t=1.6, length=250, pull=2500).rows
    assert (row.width, abs(row.y - row.stem.root)) == pytest.approx((24, 12))


@pytest.mark.parametrize("side", [1, -1])
def test_rivets_are_measured_from_the_web_at_the_foot(side):
    """Prolomení nízko nad patou měření vzdálenosti nýtů neposune na horní část stojiny."""
    points = [(-24, 0), (0, 0), (0, 6), (7 * side, 7), (7 * side, 34), (7 * side + 18, 34)]
    row, = _chain(points, [1.6, 1.2, 1.2, 1.2, 1.6], b=80, t=2, length=200, pull=2500).rows
    assert (row.width, abs(row.y - row.stem.root), row.stem.height) == pytest.approx((24, 12, 34))


def test_joggle_may_fall_slightly():
    part = _chain([(-24, 0), (0, 0), (0, 20), (6, 19.5), (6, 32), (24, 32)], [1.6, 1.2, 1.2, .9, 1.6], b=80, t=2, length=200, pull=2000,
                  pitch=32)
    state, checks = run(part, (460, 0, 0))
    v = checks["wrinkling"].sheet.values
    assert state == BAD and (v["b_w"], v["t_w"]) == pytest.approx((32, .9)) and checks["column"].rf == pytest.approx(.964, abs=1e-3)


@pytest.mark.parametrize(("points", "thick", "width"), [
    ([(24, 9), (24, 4), (22.83, 1.17), (20, 0), (0, 0), (0, 20)], [1.6, 1.6, 1.6, 1.6, .9], 24),
    ([(20, 12), (23.464, 6), (23.939, 3.305), (22.571, .936), (20, 0), (0, 0), (0, 30), (-18, 30)], [*[1.6] * 5, .9, 1.6], 26.928)])
def test_foot_ends_where_the_straight_part_of_the_lip_meets_it(points, thick, width):
    """Lem u výztuhy bez horní pásnice a lem skloněný dovnitř."""
    part = _chain(points, thick, b=80, t=2, length=200, pull=2000, pitch=32)
    assert part.rows[0].width == pytest.approx(width, abs=1e-3)
    assert run(part, (330, 0, 0))[1]["wrinkling"].rf == pytest.approx(run(replace(part, offset=width / 2), (330, 0, 0))[1]["wrinkling"].rf)


@pytest.mark.parametrize(("points", "thick", "options", "flow", "rf"), [
    ([(-22, 0), (0, 0), (0, 35), (-8, 36)], [1.6, 1.2, 1.6], {"b": 110, "t": 2.8, "length": 160, "offset": 9}, 610, .9528),
    ([(-18, 0), (0, 0), (24, 20), (44, 27), (68, 0), (86, 0)], [1] * 5, {"b": 180, "t": 2.5, "length": 250, "offset": 8}, 510, .9511)])
def test_sloped_flange_or_crown_keeps_the_limit_from_tests(points, thick, options, flow, rf):
    state, checks = run(_chain(points, thick, pull=2000, pitch=24, **options), (flow, 0, 0))
    assert state == BAD and "P_g" in checks["column"].sheet.values and checks["column"].rf == pytest.approx(rf, abs=1e-4)


@pytest.mark.parametrize("tip", [(24, 26), (26, 27), (22, 24), (26, 37)])
def test_flange_with_an_inclined_lip_is_not_the_tested_z(tip):
    part = _chain([(-22, 0), (0, 0), (0, 32), (18, 32), tip], [1.6, 1.2, 1.6, 1.6], b=90, t=2.4, length=200, pull=2000, pitch=24, offset=9)
    assert "P_g" not in run(part, (620, 0, 0))[1]["column"].sheet.values


def test_own_stringer_section_says_what_was_found():
    points = [(-22, 0), (0, 0), (0, 32), (20, 32)]
    part = _chain(points, [1.6, 1.2, 1.6], b=90, t=2, length=200, offset=9)
    found, shape = solve_part(Project((part,)), part).notes
    assert all(x in say(found) for x in ("32.0 mm", "1.2 mm", "22.0 mm", "9.0 mm")) and "Z nebo U" in say(shape)
    hat = _chain([(-20, 0), (0, 0), (5, 30), (25, 30), (30, 0), (50, 0)], [1.6, 1.2, 1.6, 1.2, 1.6], b=150, t=2, length=200)
    assert len(hat.notes()) == 2 and "klobouk ze" in say(hat.notes()[1])
    uneven = _chain([(0, 30), (0, 0), (24, 0), (24, 28)], [1.2, 1.6, .9], b=90, t=2, length=200)         # obě stojiny, každá zvlášť
    assert ["30.0" in say(n) for n in uneven.notes()] == [True, False, False] and "nebere" in say(uneven.notes()[2])
    assert not _new("panel", shape="Z").notes()


def test_own_stiffener_of_a_web_says_what_was_found():
    part = book(shape="L", h=30, b1=25)
    own = replace(part, shape="own", walls=part.outline)
    assert len(own.notes()) == len(part.notes()) + 1 and "porovnejte s výkresem" in say(own.notes()[-1])


def test_edited_alloy_warns_where_strengths_go_by_its_name():
    panel = replace(SIDE, cases=(Case("S", (0.0, 100.0, 0.0)),))
    weak = replace(panel.skin, ftu=0.7 * panel.skin.ftu, fsu=0.7 * panel.skin.fsu)
    for part, warned in ((panel, False), (replace(panel, skin=weak), True), (_new("web", material=weak), True),
                         (_new("web", material=weak, hole="round"), False), (_new("plate", material=weak), False)):
        assert any("se vybírají jen podle názvu" in str(n) for n in part.notes()) == warned


def test_stricter_interaction_equation_is_mentioned():
    """Deska z posudku: přímý výpočet 1,05, interakční rovnice 0,95."""
    check = run(_new("plate", a=120, b=100, t=2.4), (342, 0, 0, 136.8))[1]["onset"]
    assert check.rf == pytest.approx(1.052, abs=0.001) and check.sheet.values["x_i"] == pytest.approx(0.954, abs=0.001)
    assert any("Interakční rovnice z příručky vychází přísnější" in str(s.text) for s in check.sheet.steps)
    alone = run(_new("plate", a=120, b=100, t=2.4), (342, 0, 0, 0))[1]["onset"]
    assert not any("Interakční rovnice z příručky" in str(s.text) for s in alone.sheet.steps)


BENT = replace(_new("girder", seam=200, crush=200, modulus=1200, pull=5000, cut=5000, joint=5000, end="inner"), onset="limit")
SOFT = replace(BENT, h=4, b1=6, tw=0.8, b=100)


@pytest.mark.parametrize("flow", [0, 0.01, 1])
def test_bending_waves_cross_soft_uprights(flow):
    """Poddajné výztuhy vlny od ohybu nezastaví, ani když stojina nenese žádný smyk."""
    state, found = run(SOFT, (flow, 5000))
    assert state == BEYOND and set(found) == {"onset", "post"}
    wide = run(replace(SOFT, b=160, onset="ultimate"), (1, 4600))[1]["onset"]
    assert wide.state == BAD and wide.sheet.values["k_b"] == pytest.approx(23.881, abs=0.001)


@pytest.mark.parametrize("flow", [0, 0.001, 5])
def test_weak_rivets_end_where_bending_buckles_the_web(flow):
    for safety, required in ((1, 1), (1.5, 1), (1, 1.2)):
        found = run(replace(BENT, pull=50), (flow, 5000), safety=safety, required=required)[1]
        assert found["rivets"].state == BAD
        assert found["rivets"].rf == pytest.approx(found["rivets"].sheet.values["x_b"]) and found["rivets"].rf < 0.92


def test_general_failure_under_bending_is_a_load_factor():
    part = replace(SOFT, onset="percent", percent=50)
    rf = run(part, (20, 5000))[1]["general"].rf
    assert rf == pytest.approx(19.2195 / 20, rel=1e-4)
    assert "general" not in run(part, (20 * rf * 0.999, 5000 * rf * 0.999))[1]
    assert run(part, (20 * rf * 1.001, 5000 * rf * 1.001))[1]["general"].state == BAD


@pytest.mark.parametrize("flow", [0, 0.1])
def test_small_upright_at_a_hole_does_not_depend_on_shear(flow):
    part = replace(BENT, hole="flanged", d=70, h=16, b1=13, tw=1.5)
    assert run(part, (flow, 1000))[1]["stiffness"].state == BEYOND


RINGED = replace(BENT, hole="ring", d=50, ring=20, ring_t=1, hold=5000)


@pytest.mark.parametrize("part", [BENT, replace(BENT, pull=50), replace(BENT, pull=0), replace(BENT, rivets="countersunk"), SOFT, RINGED,
                                  replace(RINGED, ring=15), replace(RINGED, hold=0), replace(BENT, hole="flanged", d=65),
                                  replace(BENT, hole="flanged", d=65, pull=50), replace(BENT, hole="flanged", d=65, pull=0)])
@pytest.mark.parametrize("moment", [1500, 3800, 4600, 9000])
def test_bending_alone_is_the_limit_of_small_shear(part, moment):
    """Nulový smyk nesmí vyjít líp než nepatrný."""
    (alone, a), (little, b) = (run(part, (flow, moment)) for flow in (0, 1e-4))
    assert alone == little
    if alone == OK:
        assert min(c.rf for c in a.values()) == pytest.approx(min(c.rf for c in b.values()), rel=1e-3)


def test_waves_across_uprights_are_not_drawn_as_a_bay():
    assert run(replace(SOFT, b=80), (0, 5000))[1]["onset"].picture is None
    assert run(BENT, (5, 1000))[1]["onset"].picture is not None


@pytest.mark.parametrize("flow", [0, 1])
@pytest.mark.parametrize("change", [{"pitch": 33}, {"rivets": "countersunk"}])
def test_flanged_hole_needs_strong_rivets_also_without_diagonal_tension(flow, change):
    part = replace(BENT, hole="flanged", d=65, **change)
    assert run(part, (flow, 1500))[0] == OK
    assert run(replace(part, pull=50), (flow, 1500))[0] == BEYOND
    assert run(replace(part, pull=0), (flow, 1500))[0] == OPEN


@pytest.mark.parametrize("moment", [4000, 4600])
def test_bending_alone_does_not_ask_for_rivets_it_does_not_load(moment):
    state, found = run(replace(BENT, seam=0, joint=0), (0, moment))
    assert state == OK and min(c.rf for c in found.values()) == pytest.approx(min(c.rf for c in run(BENT, (0, moment))[1].values()))
