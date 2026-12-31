"""Knihovna materiálů: výběr, vlastní materiály a jejich úprava."""
from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import asdict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..labels import FORMS
from ..model.material import FORMS as FORM_KEYS
from ..model.material import Material, library, material_from
from .fields import ChoiceBox, mark_invalid, number_from, number_text
from .settings import materials_file


class DamagedLibrary(ValueError):
    pass


def own_materials() -> list[Material]:
    """Vlastní materiály. Poškozený soubor se nesmí tiše přepsat, proto se chyba pouští dál."""
    path = materials_file()
    if not path.exists():
        return []
    try:
        return [material_from(m) for m in json.loads(path.read_text(encoding="utf-8"))]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise DamagedLibrary(str(path)) from e


def save_own(materials: list[Material]) -> None:
    path = materials_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps([asdict(m) for m in materials], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(draft, path)


CLAD_NAMES = {"": "bez plátování", "1230": "1230 (slitiny 2024)", "7072": "7072 (slitiny 7075)", "6053": "6003/6053 (slitiny 2014)"}


def source_texts() -> list[str]:
    return [*CLAD_NAMES.values(), *MaterialDialog.HEAD]


class MaterialEditor(QDialog):
    """Hodnoty vlastního materiálu."""

    def __init__(self, material: Material, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Vlastní materiál"))
        self.material = material
        self.name, self.source = QLineEdit(material.name), QLineEdit(material.source)
        self.n_source = QLineEdit(material.n_source)
        self.form, self.clad = ChoiceBox(), ChoiceBox()
        for key in FORM_KEYS:
            self.form.addItem(tr(FORMS[key]), key)
        for key, text in CLAD_NAMES.items():
            self.clad.addItem(tr(text), key)
        self.form.setCurrentIndex(self.form.findData(material.form))
        self.clad.setCurrentIndex(self.clad.findData(material.clad))
        form = QFormLayout()
        form.addRow(tr("Název"), self.name)
        form.addRow(tr("Polotovar"), self.form)
        form.addRow(tr("Plátování"), self.clad)
        self.fields: dict[str, QLineEdit] = {}
        for key, label in (("low", tr("Tloušťka od [mm]")), ("high", tr("Tloušťka do [mm]")), ("e", "E [MPa]"), ("nu", "ν"),
                           ("ftu", "Ftu [MPa]"), ("fty", "Fty [MPa]"), ("fcy", "Fcy [MPa]"), ("fsu", "Fsu [MPa]"),
                           ("core", tr("Fcy jádra [MPa]")), ("n", "n")):
            value = getattr(material, key)
            self.fields[key] = field = QLineEdit(number_text(value) if value or key not in ("low", "high") else "")
            form.addRow(label, field)
        form.addRow(tr("Zdroj hodnot"), self.source)
        form.addRow(tr("Zdroj exponentu n"), self.n_source)
        self.fields["core"].setToolTip(tr("Mez kluzu samotného jádra plátovaného plechu. Boulení ji bere spolu s redukcí tloušťky."))
        self.fields["n"].setToolTip(tr("Exponent křivky napětí a přetvoření v tlaku. Když není znám, použijte 20."))
        self.clad.currentIndexChanged.connect(self._clad)
        buttons = QDialogButtonBox()
        ok = buttons.addButton(tr("Uložit"), QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setDefault(True)
        buttons.addButton(tr("Zrušit"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.error = QLabel(objectName="errors")
        self.error.hide()
        box = QVBoxLayout(self)
        box.addLayout(form)
        box.addWidget(self.error)
        box.addWidget(buttons)
        self._clad()

    def _clad(self) -> None:
        self.fields["core"].setEnabled(bool(self.clad.currentData()))

    def accept(self) -> None:
        good = bool(self.name.text().strip())
        mark_invalid(self.name, None if good else tr("Zadejte název."))
        numbers: dict[str, float] = {}
        for key, field in self.fields.items():
            if key == "core" and not self.clad.currentData():
                continue
            text = field.text().strip()
            try:
                value = number_from(text or ("0" if key in ("low", "high") else ""))
                if not (value > 0 or value == 0 and key in ("low", "high")):
                    raise ValueError(text)
                numbers[key] = value
                mark_invalid(field, None)
            except ValueError:
                mark_invalid(field, tr("Zadejte kladné číslo."))
                good = False
        if not good:
            return
        numbers.setdefault("core", numbers["fcy"])
        try:
            self.material = material_from(dict(numbers, name=self.name.text().strip(), form=self.form.currentData(),
                                               clad=self.clad.currentData(), source=self.source.text().strip(),
                                               n_source=self.n_source.text().strip()))
        except ValueError:
            self.error.setText(tr("Hodnoty si odporují: Fty nesmí být větší než Ftu, ν musí být pod 0,5 a n aspoň 1."))
            self.error.show()
            return
        super().accept()


class MaterialDialog(QDialog):
    """Tabulka materiálů s filtrem. Vybraný materiál je v ``chosen``."""
    HEAD = ("Materiál", "Polotovar", "Tloušťka", "E", "Ftu", "Fty", "Fcy", "Fcy jádra", "Fsu", "n", "Zdroj")

    def __init__(self, current: Material | None, parent: QWidget | None = None,
                 browse: bool = False):
        super().__init__(parent)
        self.setWindowTitle(tr("Materiály"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1080, 620)
        self.chosen: Material | None = None
        self.damaged = False
        try:
            self.own = own_materials()
        except DamagedLibrary as e:
            self.own, self.damaged = [], True
            QMessageBox.warning(parent, "STABILIZER",
                                tr("Soubor s vlastními materiály {path} je poškozený. Program ho nezmění.", path=str(e)))
        self.base = library()
        self.shown: list[tuple[Material, bool]] = []
        self.search = QLineEdit(placeholderText=tr("Hledat, například 7075 nebo plech"), clearButtonEnabled=True)
        self.search.textChanged.connect(self.fill)
        self.form = ChoiceBox()
        self.form.addItem(tr("všechny polotovary"), "")
        for key in FORM_KEYS:
            self.form.addItem(tr(FORMS[key]), key)
        self.browse = browse                         # jen prohlížení a úpravy vlastních
        self.form.currentIndexChanged.connect(self.fill)
        self.table = QTableWidget(0, len(self.HEAD))
        self.table.setHorizontalHeaderLabels([tr(h) for h in self.HEAD])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._selection)
        self.table.itemDoubleClicked.connect(lambda _i: self.accept())
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.form)
        self.copy = QPushButton(tr("Upravit kopii…"))
        self.edit = QPushButton(tr("Upravit…"))
        self.drop = QPushButton(tr("Smazat"))
        self.use = QPushButton(tr("Použít"), objectName="primary")
        self.use.setDefault(True)
        self.use.setVisible(not browse)
        cancel = QPushButton(tr("Zavřít") if browse else tr("Zrušit"))
        for button, run in ((self.copy, self.copy_material), (self.edit, self.edit_material), (self.drop, self.drop_material),
                            (self.use, self.accept), (cancel, self.reject)):
            button.clicked.connect(lambda _=False, run=run: run())
        bottom = QHBoxLayout()
        for w in (self.copy, self.edit, self.drop):
            bottom.addWidget(w)
        bottom.addStretch(1)
        bottom.addWidget(cancel)
        bottom.addWidget(self.use)
        note = QLabel(tr("Hodnoty v MPa. MIL-HDBK-5J je zrušená příručka, pro průkaz použijte platné hodnoty."), objectName="hint")
        note.setWordWrap(True)
        box = QVBoxLayout(self)
        box.addLayout(top)
        box.addWidget(self.table, 1)
        box.addWidget(note)
        box.addLayout(bottom)
        self.fill()
        self.select(current)

    def fill(self) -> None:
        words = self.search.text().lower().split()
        form = self.form.currentData()
        now = self.current()
        self.shown = []
        for material, own in [*((m, True) for m in self.own), *((m, False) for m in self.base)]:
            text = f"{material.name} {material.span} {tr(FORMS[material.form])} {material.source}".lower()
            if (not form or material.form == form) and all(w in text for w in words):
                self.shown.append((material, own))
        self.table.setRowCount(len(self.shown))
        for row, (m, own) in enumerate(self.shown):
            cells = [m.name + (" *" if own else ""), tr(FORMS[m.form]), m.span,
                     *(f"{v:.0f}" for v in (m.e, m.ftu, m.fty, m.fcy)), f"{m.core:.0f}" if m.clad else "–",
                     f"{m.fsu:.0f}", f"{m.n:g}" + ("" if m.n_source else " ?"), m.source]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if 3 <= column <= 9:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if column == 9:
                    item.setToolTip(m.n_source or tr("Křivka není k dispozici, hodnota je odhad."))
                if own and column == 0:
                    item.setToolTip(tr("Vlastní materiál"))
                self.table.setItem(row, column, item)
        self.table.clearSelection()                  # jinak by zůstal označený řádek, na kterém je teď jiný materiál
        self.select(now[0] if now else None)
        self._selection()

    def current(self) -> tuple[Material, bool] | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return self.shown[rows[0].row()] if rows and rows[0].row() < len(self.shown) else None

    def select(self, material: Material | None) -> None:
        for row, (m, _own) in enumerate(self.shown):
            if m == material:
                self.table.selectRow(row)
                self.table.scrollToItem(self.table.item(row, 0), QAbstractItemView.ScrollHint.PositionAtCenter)
                return

    def _selection(self) -> None:
        now = self.current()
        self.use.setEnabled(now is not None)
        self.copy.setEnabled(now is not None and not self.damaged)
        for button in (self.edit, self.drop):
            button.setEnabled(now is not None and now[1])

    def copy_material(self) -> None:
        now = self.current()
        if now:
            self._edit(now[0], lambda new: self.own.append(new))

    def edit_material(self) -> None:
        now = self.current()
        if now and now[1]:
            at = self.own.index(now[0])
            self._edit(now[0], lambda new: self.own.__setitem__(at, new))

    def _edit(self, material: Material, store: Callable[[Material], object]) -> None:
        editor = MaterialEditor(material, self)
        if editor.exec():
            before = list(self.own)
            store(editor.material)
            if self._save(before):
                self.search.clear()
                self.form.setCurrentIndex(0)
                self.fill()
                self.select(editor.material)

    def drop_material(self) -> None:
        now = self.current()
        if now and now[1] and QMessageBox.question(
                self, "STABILIZER", tr("Smazat vlastní materiál {name}?", name=now[0].name)) == QMessageBox.StandardButton.Yes:
            before = list(self.own)
            self.own.remove(now[0])
            if self._save(before):
                self.fill()

    def _save(self, before: list[Material]) -> bool:
        try:
            save_own(self.own)
            return True
        except OSError as e:
            self.own = before
            QMessageBox.warning(self, "STABILIZER", tr("Vlastní materiály nejde uložit: {why}", why=str(e)))
            return False

    def accept(self) -> None:
        now = self.current()
        if now and not self.browse:
            self.chosen = now[0]
            super().accept()
