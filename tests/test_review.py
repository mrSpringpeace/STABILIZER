"""Nálezy z prověrky před verzí 1.0: každý test je zadání, které dřív vyšlo příznivěji, než mělo, nebo program shodilo."""
import math
from dataclasses import replace

import pytest

from stabilizer.calc import panel as pn
from stabilizer.calc import tension as dt
from stabilizer.calc.result import BAD, BEYOND, OK, OPEN
from stabilizer.calc.solve import solve_part
from stabilizer.gui.input_panel import _put_flow, read_rows
from stabilizer.gui.sheet_view import rows
from stabilizer.model.material import find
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
    assert run(replace(SIDE, radius=0, onset="percent", percent=10), (70, 0.01, 0))[1]["shear"].rf == pytest.approx(1.69, rel=0.01)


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
    """S 16 a 32 pásy na stěnu vychází vzpěr 0,966."""
    found = run(replace(ZED, h=50, offset=8.55, length=400, onset="ultimate", b=55, t=2), (555, 0, 0))[1]
    assert found["column"].rf == pytest.approx(0.966, rel=0.01) and found["stringer"].state == BAD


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
    assert run(angle, (10000, 100, 0))[1]["onset"].rf == pytest.approx(0.848, abs=0.001)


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
