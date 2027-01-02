"""Okno: zadávání, díly, zatěžovací stavy, zpět a znovu, soubory, vzhled."""
from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QComboBox, QLabel

from stabilizer.gui import main_window
from stabilizer.gui.input_panel import FORMS, read_rows
from stabilizer.gui.main_window import EXAMPLE_DIR, EXAMPLES
from stabilizer.model.new import new_part
from stabilizer.model.project import KINDS, Case


def enter(field, text):
    field.setText(text)
    field.submit()


def choose(box, value):
    box.setCurrentIndex(box.findData(value))
    box.activated.emit(box.currentIndex())


@pytest.fixture
def warned(monkeypatch):
    shown = []
    monkeypatch.setattr(main_window.MainWindow, "_complain", lambda self, text, why: shown.append((text, why)))
    return shown


def test_field_changes_the_model_and_undo_returns_it(window):
    field = window.inputs.form.fields["a"]
    enter(field, "150,5")
    assert window.session.part.a == 150.5 and field.text() == "150.5"
    window.act_undo.trigger()
    assert window.session.part.a == 180 and field.text() == "180"
    window.act_redo.trigger()
    assert window.session.part.a == 150.5


@pytest.mark.parametrize("text", ["abc", "", "nan", "inf", "1..2"])
def test_wrong_number_stays_marked_and_blocks_saving(window, warned, tmp_path, text):
    field = window.inputs.form.fields["b"]
    enter(field, text)
    assert field.is_rejected and window.session.part.b == 120
    assert not window._save_to(tmp_path / "a.stab") and warned
    field.revert()
    assert window._save_to(tmp_path / "a.stab")


def test_impossible_input_shows_the_reason_instead_of_results(window):
    enter(window.inputs.form.fields["t"], "0")
    assert window.session.result is None and window.errors.isVisible() and "Tloušťka" in window.errors.text()
    assert window.results.badge.text() == "Bez výsledků" and not window.act_report.isEnabled()
    window.grab()
    enter(window.inputs.form.fields["t"], "1")
    assert not window.errors.isVisible() and window.session.result


def test_edges_and_onset(window):
    before = window.session.case_result.checks[0].rf
    choose(window.inputs.form.fields["edge2"], "C")
    assert window.session.part.edges == "SSCS" and window.session.case_result.checks[0].rf > before
    choose(window.inputs.common.fields["onset"], "")
    assert window.session.result.state == "open" and window.results.badge.property("state") == "open"
    assert "Zvolte" in window.results.notes.text()
    assert not window.inputs.common.fields["percent"].isVisible()
    choose(window.inputs.common.fields["onset"], "percent")
    assert window.inputs.common.fields["percent"].isVisible() and window.session.result.state == "ok"


def test_flow_and_stress_keep_the_load(window):
    window.session.change_part("", lambda p: replace(p, t=2.0))
    rf = window.session.case_result.checks[0].rf
    choose(window.inputs.common.fields["flow"], False)
    assert window.session.part.cases[0].loads[3] == 10 and "τ" in window.inputs.cases.horizontalHeaderItem(4).text()
    assert window.session.case_result.checks[0].rf == pytest.approx(rf)


@pytest.mark.parametrize("kind", list(KINDS))
def test_every_kind_can_be_added_drawn_and_reported(window, tmp_path, kind):
    window.inputs.parts.add(kind)
    assert window.session.at == 1 and window.session.part.KIND == kind and kind in FORMS
    assert window.session.result is not None and window.inputs.cases.columnCount() == len(window.session.part.columns()) + 1
    for tab in range(window.tabs.count()):
        window.tabs.setCurrentIndex(tab)
        assert not window.grab().isNull()
    for name, field in window.inputs.form.fields.items():
        assert field.isEnabled(), name
    assert window.write_report(tmp_path / "a.html") and window.write_excel(tmp_path / "a.xlsx")


def test_parts_list(window):
    parts = window.inputs.parts
    enter(window.inputs.form.fields["a"], "200")
    parts.copy()
    assert [p.name for p in window.session.project.parts] == ["Pole", "Pole 1"] and window.session.at == 1
    enter(window.inputs.form.fields["a"], "300")
    parts.table.selectRow(0)
    assert window.session.at == 0 and window.inputs.form.fields["a"].text() == "200"
    window.inputs.form.fields["a"].setText("3x")
    parts.table.selectRow(1)                     # odmítnutá hodnota nesmí přepnutím zmizet
    assert window.session.at == 0 and window.inputs.form.fields["a"].is_rejected
    window.inputs.form.fields["a"].revert()
    parts.remove()
    assert len(window.session.project.parts) == 1 and window.inputs.form.fields["a"].text() == "300"
    parts.remove()
    assert len(window.session.project.parts) == 1
    window.act_undo.trigger()
    assert len(window.session.project.parts) == 2


def test_pressure_column_appears_with_the_radius(window, monkeypatch):
    table, session = window.inputs.cases, window.session
    assert table.columnCount() == 5
    session.change_part("x", lambda p: replace(p, radius=900.0))
    assert table.columnCount() == 6 and "kPa" in table.horizontalHeaderItem(5).text()
    table.item(0, 5).setText("30")
    assert session.part.cases[0].loads == (0.0, 0.0, 0.0, 20.0, 30.0)
    session.change_part("x", lambda p: replace(p, radius=0.0))
    assert table.columnCount() == 6 and session.part.problems()          # zapomenutý přetlak musí zůstat vidět
    table.item(0, 5).setText("0")
    assert table.columnCount() == 5 and not session.part.problems()
    QApplication.clipboard().setText("A\t1\t0\t0\t4")
    assert table.paste() and session.part.cases == (Case("A", (1.0, 0.0, 0.0, 4.0, 0.0)),)


def test_rejected_load_survives_a_change_of_the_radius(window):
    table, radius = window.inputs.cases, window.inputs.form.fields["radius"]
    table.item(0, 1).setText("150,000x")
    for text in ("900", "0"):
        enter(radius, text)
        assert table.item(0, 1).text() == "150,000x" and table.is_rejected and not window.finish_editing()
    enter(radius, "900")
    table.item(0, 5).setText("3o")
    enter(radius, "0")                                       # odmítnutý přetlak musí zůstat vidět i u rovné desky
    assert table.columnCount() == 6 and table.item(0, 5).text() == "3o"
    table.item(0, 1).setText("150")
    assert table.is_rejected
    table.item(0, 5).setText("0")
    assert table.columnCount() == 5 and not table.is_rejected and window.session.part.cases[0].loads == (150.0, 0.0, 0.0, 20.0, 0.0)


def test_results_are_not_copied_while_a_value_is_rejected(window, warned):
    QApplication.clipboard().setText("dřív")
    window.inputs.cases.item(0, 1).setText("25O")
    assert window.results.badge.property("state") == "open" and "RF" not in window.results.badge.text()
    window.results.copy()
    assert warned and QApplication.clipboard().text() == "dřív"
    window.inputs.cases.item(0, 1).setText("25")
    assert "RF" in window.results.badge.text()
    window.results.copy()
    assert "RF" in QApplication.clipboard().text()
    enter(window.inputs.form.fields["a"], "1x")
    assert window.results.badge.property("state") == "open"
    window.inputs.form.fields["a"].revert()
    assert "RF" in window.results.badge.text()


def test_hidden_field_does_not_hold_a_rejected_value(window):
    choose(window.inputs.form.fields["rivets"], "countersunk")
    enter(window.inputs.form.fields["pitch"], "20x")
    assert window.inputs.is_rejected()
    choose(window.inputs.form.fields["rivets"], "")
    assert not window.inputs.is_rejected() and "RF" in window.results.badge.text()


def test_load_cases(window):
    table = window.inputs.cases
    window.act_add.trigger()
    assert table.rowCount() == 2 and window.session.case == 1
    table.item(1, 1).setText("5")
    assert window.session.part.cases[1].loads == (5.0, 0.0, 0.0, 20.0, 0.0)
    table.item(1, 1).setText("moc")
    assert window.session.part.cases[1].loads[0] == 5 and table.item(1, 1).text() == "moc" and not window.finish_editing()
    table.item(1, 1).setText("150,000")
    assert not window.finish_editing()                   # 150, nebo 150 tisíc?
    table.item(1, 1).setText("")
    assert window.finish_editing() and window.session.part.cases[1].loads[0] == 0
    window.results.cases.selectRow(0)
    assert window.session.case == 0
    window.session.select(case=1)
    window.act_remove.trigger()
    window.inputs.cases.remove_cases()
    assert len(window.session.part.cases) == 1           # poslední stav zůstane


COLUMNS = [("Nx", "N/mm"), ("Ny", "N/mm"), ("Nxy", "N/mm")]


@pytest.mark.parametrize(("text", "cases"), [
    ("A\t1\t2\t3\nB\t4\t5\t6\n", [Case("A", (1, 2, 3)), Case("B", (4, 5, 6))]),
    ("1\t2\t3", [Case("Stav 1", (1, 2, 3))]),
    ("Stav\tNxy [N/mm]\tNx\nA\t3\t1 500,5\n", [Case("A", (1500.5, 0, 3))]),
    ("Nx\n7\n8", [Case("Stav 1", (7, 0, 0)), Case("Stav 2", (8, 0, 0))])])
def test_paste_from_excel(text, cases):
    assert read_rows(text, COLUMNS, "Stav") == cases


@pytest.mark.parametrize("text", ["", "A\t1\t2", "A\t1\t2\tx", "A\t150,000\t0\t0", "A\tNx [kN/mm]\nB\t1", "A\tNx\tQ\nB\t1\t2",
                                  "A\tNx\tNx\nB\t1\t2", "A\t1\t2\t3\t4", "A\t#N/A\t0\t0", "A\t1\t2\t\nB\t1\t2\t3"])
def test_unclear_paste_is_refused(text):
    with pytest.raises(ValueError):
        read_rows(text, COLUMNS, "Stav")


def test_paste_replaces_cases(window):
    QApplication.clipboard().setText("A\t1\t0\t0\t3\nB\t0\t0\t0\t5")
    assert window.inputs.cases.paste() and [c.name for c in window.session.part.cases] == ["A", "B"]


def test_sheet_follows_the_chosen_check(window):
    window.session.select(key="strength")
    assert "Pevnost nevybouleného" in window.sheet.toPlainText()
    window.session.select(key="onset")
    text = window.sheet.toPlainText()
    assert "Pružné boulení" in text and "MIL-HDBK-5J" in text


def test_copied_table(window):
    lines = window.results.table_text().splitlines()
    assert len(lines) == 1 + len(window.session.case_result.checks) and all(line.count("\t") == 4 for line in lines)


@pytest.mark.parametrize("name", list(EXAMPLES))
def test_examples_open_and_pass(window, name):
    assert window.open_example(EXAMPLE_DIR / name)
    assert None not in window.session.results and window.session.path is None and not window.session.history.is_dirty
    for i in range(len(window.session.project.parts)):
        window.session.select(part=i)
        window.grab()


def test_save_open_and_title(window, tmp_path):
    path = tmp_path / "křídlo.stab"
    enter(window.inputs.form.fields["a"], "200")
    before = window.session.project
    assert window.isWindowModified() and window._save_to(path) and not window.isWindowModified()
    assert window.windowTitle().startswith("křídlo.stab")
    window.new()
    assert window.session.project != before
    window.session.history.mark_saved()
    assert window.open_path(path) and window.session.project == before


def test_damaged_file_leaves_the_present_project(window, warned, tmp_path):
    path = tmp_path / "x.stab"
    path.write_text("{}")
    before = window.session.project
    assert not window.open_path(path) and window.session.project == before and "STABILIZER" in warned[0][1]


@pytest.mark.parametrize(("key", "value"), [("theme", "dark"), ("theme", "light"), ("language", "en")])
def test_look_changes_without_losing_the_input(window, app, key, value):
    enter(window.inputs.form.fields["a"], "200")
    window.set_look(key, value)
    app.processEvents()
    assert window.inputs.form.fields["a"].text() == "200" and not window.grab().isNull()
    if key == "language":
        assert window.tabs.tabText(1) == "Calculation sheet"
        assert not [w.text() for w in window.findChildren(QLabel) if any(c in "ěřůďťň" for c in w.text())]


def test_wheel_does_not_change_a_choice(window):
    box = window.inputs.findChildren(QComboBox)[0]
    before = box.currentIndex()
    event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(box, event)
    assert box.currentIndex() == before


def test_new_parts_are_valid():
    for kind in KINDS:
        assert new_part(kind, "a", "b").problems() == []


def test_own_section_starts_from_the_chosen_one_and_takes_a_paste(window, monkeypatch):
    from stabilizer.gui import input_panel
    told = []
    monkeypatch.setattr(input_panel.QMessageBox, "warning", lambda *a: told.append(a[2]))
    window.inputs.parts.add("profile")
    form = window.inputs.form
    area = window.session.part.section.area
    choose(form.fields["shape"], "own")
    table = form.walls.table
    assert table.rowCount() == 3 and window.session.part.section.area == pytest.approx(area) and form.fields["h"].isHidden()
    table.item(0, 4).setText("2,5")
    assert window.session.part.walls[0][4] == 2.5
    table.item(0, 4).setText("x")
    assert told and window.session.part.walls[0][4] == 2.5 and table.item(0, 4).text() == "2.5"
    QApplication.clipboard().setText("0\t0\t0\t30\t2\n0\t30\t20\t30\t2")
    assert form.walls.paste() and len(window.session.part.walls) == 2 and window.session.result
    QApplication.clipboard().setText("0\t0\t0\t30")
    assert not form.walls.paste() and len(window.session.part.walls) == 2
    choose(form.fields["shape"], "L")
    assert window.session.part.walls == () and not form.fields["h"].isHidden()


def test_unused_dimensions_are_hidden(window):
    window.inputs.parts.add("profile")
    fields = window.inputs.form.fields
    choose(fields["shape"], "L")
    assert [n for n in ("h", "b1", "b2", "c1", "c2", "tw", "t1", "t2") if not fields[n].isHidden()] == ["h", "b1", "tw", "t1"]


@pytest.mark.parametrize("name", list(EXAMPLES))
def test_sheet_never_needs_sideways_scrolling(window, name):
    window.open_example(EXAMPLE_DIR / name)
    window.tabs.setCurrentIndex(1)
    for i, part in enumerate(window.session.results):
        window.session.select(part=i)
        for check in part.cases[0].checks:
            window.session.select(key=check.key)
            QApplication.processEvents()
            assert window.sheet.horizontalScrollBar().maximum() == 0, (i, check.key)


def test_end_of_the_girder_shows_only_its_fields(window):
    """Každá volba konce stojiny ukáže jen svoje údaje a výsledek se podle nich přepočítá."""
    window.inputs.parts.add("girder")
    fields = window.inputs.form.fields
    seen = {}
    for end in ("inner", "post", "bay", ""):
        choose(fields["end"], end)
        assert window.session.part.end == end and fields["end"].currentText()
        names = ("bay", "bay_t", "bay_h", "post", "post_out", "post_in", "post_w", "post_crush")
        seen[end] = {n for n in names if not fields[n].isHidden()}
        window.grab()
    assert seen["inner"] == seen[""] == set()
    assert seen["post"] == {"post", "post_out", "post_in", "post_w", "post_crush"}
    assert seen["bay"] == {"bay", "bay_t", "bay_h", "post", "post_out", "post_crush"}
    enter(fields["pitch"], "20")
    assert window.session.part.pitch == 20 and fields["pitch"].text() == "20"


def test_edge_stiffener_shows_its_fields(window):
    fields = window.inputs.form.fields

    def shown():
        return {n for n in ("jx", "ix", "jy", "iy", "shared") if not fields[n].isHidden()}
    assert shown() == set()
    choose(fields["edge2"], "E")
    assert shown() == {"jx", "ix", "shared"} and not window.act_excel.isEnabled()      # bez J se deska nespočítá
    enter(fields["jx"], "100")
    assert window.session.result is not None and window.act_excel.isEnabled()
    choose(fields["edge0"], "E")
    assert shown() == {"jx", "ix", "jy", "iy", "shared"}
    window.grab()


def test_locked_workbook_is_reported(window, warned, tmp_path):
    (tmp_path / "a.xlsx").mkdir()
    assert not window.write_excel(tmp_path / "a.xlsx") and warned
