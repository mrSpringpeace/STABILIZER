import json

import pytest
from PySide6.QtWidgets import QMessageBox

from stabilizer.gui import materials
from stabilizer.gui.materials import MaterialDialog, MaterialEditor, own_materials, save_own
from stabilizer.gui.settings import materials_file
from stabilizer.model.material import library


def test_filter_and_choice(app):
    current = next(m for m in library() if  m.name.startswith("7075"))
    dialog = MaterialDialog(current)
    assert dialog.current()[0] == current
    dialog.search.setText("7050")
    assert dialog.shown and all("7050" in m.name for m, _ in dialog.shown)
    dialog.table.selectRow(0)
    dialog.accept()
    assert "7050" in dialog.chosen.name


def test_own_material_is_saved_and_offered(app, monkeypatch):
    dialog = MaterialDialog(None)
    dialog.table.selectRow(0)

    def fill(editor):
        editor.name.setText("Moje 7075")
        editor.fields["ftu"].setText("555,5")
        editor.accept()
        return bool(editor.result())
    monkeypatch.setattr(MaterialEditor, "exec", fill)
    dialog.copy_material()
    assert dialog.current()[1] and own_materials()[0].ftu == 555.5
    assert MaterialDialog(None).shown[0][0].name == "Moje 7075"
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    dialog.drop_material()
    assert own_materials() == []


@pytest.mark.parametrize(("field", "text"), [("ftu", "x"), ("ftu", "-5"), ("fty", "9000"), ("fty", "")])
def test_wrong_values_keep_the_editor_open(app, field, text):
    editor = MaterialEditor(library()[0])
    editor.fields[field].setText(text)
    editor.accept()
    assert not editor.result() and editor.material == library()[0]


def test_damaged_library_is_reported_and_kept(app, monkeypatch):
    shown = []
    monkeypatch.setattr(materials.QMessageBox, "warning", lambda *a: shown.append(a))
    save_own([library()[0]])
    path = materials_file()
    path.write_text(json.dumps([{"name": "x"}]), encoding="utf-8")
    dialog = MaterialDialog(None)
    dialog.table.selectRow(0)
    dialog._selection()
    assert shown and not dialog.copy.isEnabled() and json.loads(path.read_text(encoding="utf-8")) == [{"name": "x"}]


def test_core_strength_only_for_clad_sheet(app):
    editor = MaterialEditor(next(m for m in library() if m.name == "2024-T3"))
    assert not editor.fields["core"].isEnabled()
    editor.fields["fcy"].setText("300")
    editor.fields["fty"].setText("300")
    editor.accept()
    assert editor.material.core == 300                   # bez plátování je jádro celý plech


def test_search_never_moves_the_selection_to_another_material(app):
    current = next(m for m in library() if m.name == "7075-T6 Alclad")
    dialog = MaterialDialog(current)
    dialog.search.setText("4130")
    assert dialog.shown and dialog.current() is None and not dialog.use.isEnabled()
    dialog.search.setText("7075")
    dialog.select(current)
    dialog.search.setText("7075-T6 Alclad")
    assert dialog.current()[0] == current


def test_ampersand_in_a_name_is_shown(window):
    from dataclasses import replace

    from PySide6.QtWidgets import QPushButton
    window.session.change_part("m", lambda p: replace(p, material=replace(p.material, name="N&T", low=0.0, high=0.0)))
    assert "N&&T" in [b.text() for b in window.findChildren(QPushButton)]      # && = jeden znak & v popisku
