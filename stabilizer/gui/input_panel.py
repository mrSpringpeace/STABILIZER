"""Zadání: seznam dílů, rozměry vybraného dílu, zatěžovací stavy a pravidla posouzení."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..i18n import say, tr
from ..labels import EDGES, MARKS, ONSETS, rf_text, state_text
from ..model.material import Material
from ..model.new import free_name, new_part
from ..model.project import KINDS, Case, Part
from .fields import ChoiceBox, CommitField, force_from, number_from, number_text
from .materials import MaterialDialog
from .session import Session

Options = Callable[[Part], list[tuple[str, object]]]


class Section(QWidget):
    """Sbalitelná část panelu s mřížkou popisek [jednotka] – pole."""

    def __init__(self, title: str, open_: bool = True):
        super().__init__()
        self.head = QToolButton(objectName="collapsibleHeader", text=title, checkable=True, checked=open_)
        self.head.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.head.setSizePolicy(self.head.sizePolicy().Policy.Expanding, self.head.sizePolicy().Policy.Fixed)
        self.body = QWidget()
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(6, 6, 6, 8)
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(5)
        self.grid.setColumnStretch(1, 1)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self.head)
        box.addWidget(self.body)
        self.head.toggled.connect(self._toggle)
        self._toggle(open_)

    def _toggle(self, on: bool) -> None:
        self.head.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.body.setVisible(on)

    def add(self, label: str, widget: QWidget, unit: str = "", tip: str = "") -> list[QWidget]:
        """Přidá řádek a vrátí jeho prvky, aby se dal skrýt."""
        row = self.grid.rowCount()
        text = QLabel(f"{label} [{unit}]" if unit else label)
        text.setToolTip(tip)
        if tip:
            widget.setToolTip(tip)
        self.grid.addWidget(text, row, 0)
        self.grid.addWidget(widget, row, 1)
        return [text, widget]

    def add_wide(self, widget: QWidget) -> list[QWidget]:
        self.grid.addWidget(widget, self.grid.rowCount(), 0, 1, 2)
        return [widget]


class Form:
    """Pole navázaná na vlastnost dílu (nebo celého zadání). ``refresh`` je naplní, změna projde přes ``Session``."""

    def __init__(self, session: Session, whole: bool = False):
        self.session, self.whole = session, whole
        self.updates: list[Callable[[object], None]] = []
        self.fields: dict[str, QWidget] = {}

    @property
    def target(self) -> object:
        return self.session.project if self.whole else self.session.part

    def change(self, label: str, **values: object) -> None:
        run = self.session.change if self.whole else self.session.change_part
        run(label, lambda x: replace(x, **values))  # type: ignore[type-var]

    def refresh(self) -> None:
        for update in self.updates:
            update(self.target)

    def text(self, label: str, name: str) -> CommitField:
        field = CommitField(lambda text: self.change(label, **{name: text}))
        self.updates.append(lambda x: field.show_text(getattr(x, name)))
        self.fields[name] = field
        return field

    def number(self, label: str, name: str, empty: float | None = None) -> CommitField:
        """Číselné pole; ``empty`` je hodnota, která se ukazuje a zadává jako prázdná."""
        def commit(text: str) -> str | None:
            if not text and empty is not None:
                value = empty
            else:
                try:
                    value = number_from(text)
                except ValueError:
                    return tr("Zadejte číslo.")
            self.change(label, **{name: value})
            return None

        field = CommitField(commit)
        self.updates.append(lambda x: field.show_text(
            "" if empty is not None and getattr(x, name) == empty else number_text(getattr(x, name))))
        self.fields[name] = field
        return field

    def choice(self, label: str, name: str, options: Options, put: Callable[[object, object], object] | None = None,
               get: Callable[[object], object] | None = None, key: str = "") -> QComboBox:
        """Výběr; ``put`` umí změnit i něco jiného než jednu vlastnost."""
        box = ChoiceBox()
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        box.setMinimumContentsLength(8)

        def commit(_i: int) -> None:
            run = self.session.change if self.whole else self.session.change_part
            run(label, lambda x: put(x, box.currentData()) if put else replace(x, **{name: box.currentData()}))  # type: ignore
        box.activated.connect(commit)

        def update(x: object) -> None:
            wanted = options(x)  # type: ignore[arg-type]
            if [(box.itemText(i), box.itemData(i)) for i in range(box.count())] != wanted:
                box.clear()
                for text, value in wanted:
                    box.addItem(text, value)
            box.setCurrentIndex([value for _, value in wanted].index(get(x) if get else getattr(x, name)))
        self.updates.append(update)
        self.fields[key or name] = box
        return box

    def flag(self, text: str, name: str) -> QCheckBox:
        box = QCheckBox(text)
        box.clicked.connect(lambda on: self.change(text, **{name: on}))
        self.updates.append(lambda x: box.setChecked(bool(getattr(x, name))))
        self.fields[name] = box
        return box

    def material(self, label: str, name: str = "material") -> QPushButton:
        button = QPushButton()
        button.setStyleSheet("text-align: left;")
        button.setMinimumWidth(80)                   # dlouhý název se ořízne, místo aby roztáhl panel přes okraj

        def pick() -> None:
            dialog = MaterialDialog(getattr(self.target, name), button.window())
            if dialog.exec() and dialog.chosen:
                self.change(label, **{name: dialog.chosen})

        def update(x: object) -> None:
            material: Material = getattr(x, name)
            button.setText(material.title.replace("&", "&&"))
            button.setToolTip(f"{material.title}\n{material.source}")
        button.clicked.connect(lambda _=False: pick())
        self.updates.append(update)
        self.fields[name] = button
        return button

    def shown(self, widgets: list[QWidget], when: Callable[[object], bool]) -> None:
        """Řádek viditelný jen někdy."""
        self.updates.append(lambda x: [w.setVisible(when(x)) for w in widgets])


# ── rozměry podle druhu dílu ────────────────────────────────────────────────

def edge_options(free: bool = True) -> Options:
    return lambda _x: [(tr(EDGES[k]), k) for k in ("S", "C", "F") if free or k != "F"]


def plate_sections(form: Form) -> list[Section]:
    size = Section(tr("Rozměry a materiál"))
    size.add(tr("Délka a (směr x)"), form.number(tr("délka"), "a"), "mm")
    size.add(tr("Šířka b (směr y)"), form.number(tr("šířka"), "b"), "mm", tr("Mezi řadami nýtů nebo mezi podporami."))
    size.add(tr("Tloušťka t"), form.number(tr("tloušťka"), "t"), "mm")
    size.add(tr("Materiál"), form.material(tr("materiál")))
    edges = Section(tr("Okraje"))
    for i, name in enumerate((tr("Levý (x = 0)"), tr("Pravý (x = a)"), tr("Dolní (y = 0)"), tr("Horní (y = b)"))):
        edges.add(name, form.choice(tr("okraje"), "edges", edge_options(), get=lambda x, i=i: x.edges[i], key=f"edge{i}",
                                    put=lambda x, v, i=i: replace(x, edges=x.edges[:i] + v + x.edges[i + 1:])),
                  tip=tr("Vetknutí volte, jen když okraj opravdu drží natočení. Plech přinýtovaný k tenké výztuze je blíž kloubu."))
    return [size, edges]


FORMS: dict[str, Callable[[Form], list[Section]]] = {"plate": plate_sections}


# ── tabulky ─────────────────────────────────────────────────────────────────

def plain_table(columns: int) -> QTableWidget:
    table = QTableWidget(0, columns)
    table.verticalHeader().hide()
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    return table


class PartList(QWidget):
    """Díly se stavem a nejmenším RF; pod nimi tlačítka pro přidání, kopii a smazání."""

    def __init__(self, session: Session, colors: dict, ready: Callable[[], bool]):
        super().__init__()
        self.session, self.colors, self.ready = session, colors, ready
        self._filling = False
        self.table = plain_table(3)
        self.table.setHorizontalHeaderLabels(["", tr("Díl"), "RF"])
        self.table.verticalHeader().setDefaultSectionSize(24)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._select)
        add = QPushButton(tr("Přidat díl"))
        if len(KINDS) > 1:
            menu = QMenu(add)
            for kind, cls in KINDS.items():
                menu.addAction(say(cls.TITLE), lambda kind=kind: self.add(kind))
            add.setMenu(menu)
        else:
            add.clicked.connect(lambda _=False: self.add(next(iter(KINDS))))
        self.copy_button, self.drop_button = QPushButton(tr("Kopie")), QPushButton(tr("Smazat díl"))
        self.copy_button.clicked.connect(lambda _=False: self.copy())
        self.drop_button.clicked.connect(lambda _=False: self.remove())
        row = QHBoxLayout()
        for button in (add, self.copy_button, self.drop_button):
            row.addWidget(button)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 4)
        box.addWidget(self.table)
        box.addLayout(row)

    def refresh(self) -> None:
        self._filling = True
        parts = self.session.project.parts
        self.table.setRowCount(len(parts))
        colors = {"ok": "ok_fg", "bad": "danger_fg", "beyond": "attn_fg", "open": "attn_fg"}
        for row, part in enumerate(parts):
            result = self.session.results[row] if self.session.results else None
            state = result.state if result else "open"
            rf = result.governing[1].rf if result and result.governing else None
            for column, text in enumerate((MARKS[state], part.name, rf_text(rf))):
                item = QTableWidgetItem(text)
                item.setToolTip(state_text(state) if result else tr("Zadání dílu má chybu."))
                if column != 1:
                    item.setForeground(QBrush(QColor(self.colors[colors[state] if result else "danger_fg"])))
                if column == 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, column, item)
        self.table.setFixedHeight(min(max(len(parts), 2), 8) * 24 + 34)
        self.drop_button.setEnabled(len(parts) > 1)
        self._filling = False
        self.show_part()

    def show_part(self) -> None:
        self._filling = True
        self.table.selectRow(self.session.at)
        self._filling = False

    def _select(self) -> None:
        row = self.table.currentRow()
        if self._filling or row < 0:
            return
        if row != self.session.at and not self.ready():      # odmítnutá hodnota by přepnutím zmizela
            self.show_part()
            return
        self.session.select(part=row)

    def _put(self, label: str, part: Part) -> None:
        if self.ready():
            at = len(self.session.project.parts)
            self.session.change(label, lambda p: replace(p, parts=(*p.parts, part)))
            self.session.select(part=at)

    def _names(self) -> set[str]:
        return {p.name for p in self.session.project.parts}

    def add(self, kind: str) -> None:
        self._put(tr("Nový díl"), new_part(kind, free_name(say(KINDS[kind].TITLE), self._names()), f"{tr('Stav')} 1"))

    def copy(self) -> None:
        part = self.session.part
        self._put(tr("Kopie dílu"), replace(part, name=free_name(re.sub(r" \d+$", "", part.name), self._names())))

    def remove(self) -> None:
        at, parts = self.session.at, self.session.project.parts
        if len(parts) > 1:
            self.session.change(tr("Smazání dílu"), lambda p: replace(p, parts=p.parts[:at] + p.parts[at + 1:]))
            self.session.replaced.emit()
            self.session.picked.emit()


def _is_number(text: str) -> bool:
    try:
        number_from(text)
        return True
    except ValueError:
        return False


def read_rows(text: str, columns: list[tuple[str, str]], word: str) -> list[Case]:
    """Stavy ze schránky: sloupec s názvem je nepovinný, záhlaví může sloupce přeházet nebo některé vynechat."""
    rows = [[c.strip() for c in line.split("\t")] for line in text.splitlines()]
    rows = [r for r in rows if any(r)]
    if not rows:
        raise ValueError("")
    width = max(max(i for i, c in enumerate(r) if c) for r in rows) + 1
    rows = [(r + [""] * width)[:width] for r in rows]
    symbols = [s for s, _ in columns]
    head = rows[0]
    if len(rows) > 1 and any(not _is_number(c) for c in head[1:]) or len(rows) > 1 and width == 1 and not _is_number(head[0]):
        order: list[int | None] = []
        for i, cell in enumerate(head):
            found = re.fullmatch(r"([^\s\[(]+)\s*(?:[\[(](.*?)[\])])?", cell)
            at = symbols.index(found[1]) if found and found[1] in symbols else None
            if at is None and i or at is not None and (at in order or found[2] not in (None, columns[at][1])):  # type: ignore[index]
                raise ValueError("\t".join(head))        # neznámý sloupec nebo jiná jednotka by se tiše spletly
            order.append(at)
        rows = rows[1:]
    elif width == len(columns) + 1:
        order = [None, *range(len(columns))]
    elif width == len(columns) and all(_is_number(c) for r in rows for c in r):
        order = list(range(width))
    else:
        raise ValueError("\t".join(head))
    out = []
    for n, cells in enumerate(rows, 1):
        loads, name = [0.0] * len(columns), f"{word} {n}"
        for cell, at in zip(cells, order, strict=True):
            if at is None:
                name = cell or name
            else:
                try:
                    loads[at] = force_from(cell)
                except ValueError:
                    raise ValueError("\t".join(cells)) from None
        out.append(Case(name, tuple(loads)))
    return out


class CaseTable(QTableWidget):
    """Zatěžovací stavy dílu. Řádky jde vložit z Excelu přes Ctrl+V."""

    def __init__(self, session: Session):
        super().__init__(0, 1)
        self.session = session
        self._filling = False
        self._bad: dict[tuple[int, int], str] = {}       # odmítnuté texty, zůstávají v buňkách k opravě
        self.verticalHeader().hide()
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setMinimumHeight(130)
        self.cellChanged.connect(self._edited)
        self.itemSelectionChanged.connect(self._selected)

    def refresh(self) -> None:
        self._filling = True
        part = self.session.part
        columns = part.columns()
        if len(part.cases) != self.rowCount() or len(columns) + 1 != self.columnCount():
            self._bad.clear()
        self.setColumnCount(len(columns) + 1)
        self.setHorizontalHeaderLabels([tr("Stav"), *(f"{s}\n[{u}]" for s, u in columns)])
        for i, load in enumerate(part.LOADS, 1):
            self.horizontalHeaderItem(i).setToolTip(say(load.text))
        self.setRowCount(len(part.cases))
        for row, case in enumerate(part.cases):
            for column, text in enumerate((case.name, *map(number_text, case.loads))):
                item = self.item(row, column)
                if item is None:
                    item = QTableWidgetItem()
                    if column:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.setItem(row, column, item)
                wrong = self._bad.get((row, column))
                item.setText(text if wrong is None else wrong)
                item.setBackground(QBrush() if wrong is None else QColor(192, 57, 43, 90))
                item.setToolTip("" if wrong is None else tr("Zadejte číslo bez oddělovače tisíců. Esc změnu zruší."))
        self._filling = False
        self.show_case()

    def show_case(self) -> None:
        rows = {i.row() for i in self.selectedIndexes()}
        if self.session.case not in rows and self.rowCount():
            self._filling = True
            self.selectRow(self.session.case)
            self._filling = False

    def _selected(self) -> None:
        if not self._filling and self.currentRow() >= 0:
            self.session.select(case=self.currentRow())

    def _edited(self, row: int, column: int) -> None:
        if self._filling:
            return
        text = self.item(row, column).text().strip()
        cases = list(self.session.part.cases)
        try:
            if column:
                loads = list(cases[row].loads)
                loads[column - 1] = force_from(text or "0")
                cases[row] = replace(cases[row], loads=tuple(loads))
            else:
                cases[row] = replace(cases[row], name=text)
        except ValueError:
            self._bad[row, column] = text
            self.refresh()
            return
        self._bad.pop((row, column), None)
        self.session.change_part(tr("Zatížení"), lambda p: replace(p, cases=tuple(cases)))
        self.refresh()                               # i když se hodnota nezměnila, zmizí označení chyby

    @property
    def is_rejected(self) -> bool:
        return bool(self._bad)

    def revert(self) -> None:
        self._bad.clear()
        self.refresh()

    def show_rejected(self) -> bool:
        """Odmítnutou hodnotu je potřeba nejdřív opravit nebo zrušit."""
        if self._bad:
            self.setCurrentCell(*min(self._bad))
        return bool(self._bad)

    def add_case(self) -> None:
        if self.show_rejected():
            return
        cases = self.session.part.cases
        name = free_name(tr("Stav"), {c.name for c in cases})
        new = (*cases, replace(cases[self.session.case], name=name))
        self.session.change_part(tr("Nový stav"), lambda p: replace(p, cases=new))
        self.session.select(case=len(new) - 1)

    def remove_cases(self) -> None:
        gone = {i.row() for i in self.selectedIndexes()} or {self.session.case}
        left = tuple(c for i, c in enumerate(self.session.part.cases) if i not in gone)
        if left:                                 # aspoň jeden stav zůstane
            self._bad = {(r - sum(g < r for g in gone), c): text for (r, c), text in self._bad.items() if r not in gone}
            self._filling = True
            self.setRowCount(len(left))
            self._filling = False
            self.session.change_part(tr("Smazání stavu"), lambda p: replace(p, cases=left))

    def paste(self) -> bool:
        """Vloží se všechny řádky, nebo žádný."""
        try:
            found = tuple(read_rows(QApplication.clipboard().text(), self.session.part.columns(), tr("Stav")))
        except ValueError as e:
            if str(e):
                self.complain(tr("Řádek „{row}“ nejde přečíst, nic se nevložilo.", row=str(e).replace("\t", "  ")))
            return False
        self._bad.clear()
        self.session.change_part(tr("Vložení stavů"), lambda p: replace(p, cases=found))
        self.refresh()
        return True

    def complain(self, text: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, "STABILIZER", text, parent=self.window())
        names = ", ".join(f"{s} [{u}]" for s, u in self.session.part.columns())
        box.setInformativeText(tr("Sloupce jsou název stavu a zatížení {names}. Čísla pište bez oddělovače tisíců.", names=names))
        box.exec()

    def keyPressEvent(self, e) -> None:
        if e.matches(QKeySequence.StandardKey.Paste) and self.paste():
            return
        if e.key() == Qt.Key.Key_Escape and self._bad:
            self.revert()
            return
        if e.key() == Qt.Key.Key_Delete:
            self.remove_cases()
            return
        super().keyPressEvent(e)


class InputPanel(QScrollArea):
    def __init__(self, session: Session, colors: dict):
        super().__init__()
        self.session = session
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(360)
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(6, 4, 6, 8)
        box.setSpacing(2)
        self.setWidget(inner)

        self.whole = whole = Form(session, whole=True)
        title = whole.text(tr("Název"), "title")
        title.setPlaceholderText(tr("Název posouzení"))
        box.addWidget(title)
        parts = Section(tr("Díly"))
        self.parts = PartList(session, colors, self.finish_editing)
        parts.add_wide(self.parts)
        box.addWidget(parts)

        self.common = Form(session)
        self.name = self.common.text(tr("název dílu"), "name")
        box.addWidget(self.name)
        self.place = QVBoxLayout()                   # části podle druhu dílu
        box.addLayout(self.place)
        self.kind, self.form, self.sections = "", Form(session), list[Section]()

        loads = Section(tr("Zatížení"))
        loads.add(tr("Zadaná zatížení jsou"), whole.choice(tr("druh zatížení"), "ultimate", lambda _p: [
            (tr("početní (ultimate)"), True), (tr("provozní (limit)"), False)]), tip=tr("Platí pro všechny díly."))
        flow = loads.add(tr("Zadává se"), self.common.choice(tr("způsob zadání"), "flow", lambda _p: [
            (tr("tok v N/mm"), True), (tr("napětí v MPa"), False)], put=_put_flow, get=lambda x: getattr(x, "flow", True)))
        self.common.shown(flow, lambda x: hasattr(x, "flow"))
        self.cases = CaseTable(session)
        loads.add_wide(self.cases)
        buttons = QWidget()
        row = QHBoxLayout(buttons)
        row.setContentsMargins(0, 0, 0, 0)
        for text, run in ((tr("Přidat stav"), self.cases.add_case), (tr("Smazat stav"), self.cases.remove_cases)):
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, run=run: run())
            row.addWidget(button)
        loads.add_wide(buttons)
        box.addWidget(loads)

        onset = Section(tr("Kdy se díl smí boulit"))
        onset.add(tr("Nesmí se boulit do"), self.common.choice(tr("mez boulení"), "onset", lambda _x: [
            (tr(v), k) for k, v in ONSETS.items()]), tip=tr(
                "Program žádnou mez sám nevolí. Dokud ji nezvolíte, je počátek boulení neposouzený."))
        self.common.shown(onset.add(tr("Podíl provozního zatížení"), self.common.number(tr("podíl zatížení"), "percent"), "%"),
                          lambda x: x.onset == "percent")
        reason = self.common.text(tr("důvod"), "reason")
        reason.setPlaceholderText(tr("například hladkost povrchu, únava, tuhost"))
        onset.add(tr("Důvod"), reason)
        box.addWidget(onset)

        rules = Section(tr("Posouzení"))
        for text, label, name in ((tr("Početní / provozní zatížení"), tr("součinitel bezpečnosti"), "safety"),
                                  (tr("Požadované RF"), tr("požadované RF"), "required")):
            rules.add(text, whole.number(label, name), tip=tr("Platí pro všechny díly."))
        box.addWidget(rules)
        box.addStretch(1)
        session.replaced.connect(self._revert)
        session.changed.connect(self.refresh)
        session.picked.connect(self._picked)
        self.refresh()

    def _sections(self) -> None:
        """Část s rozměry se vymění jen s jiným druhem dílu."""
        kind = self.session.part.KIND
        if kind == self.kind:
            return
        for section in self.sections:
            for field in section.findChildren(CommitField):
                field.retire()
            self.place.removeWidget(section)
            section.hide()
            section.deleteLater()
        self.kind, self.form = kind, Form(self.session)
        self.sections = FORMS[kind](self.form)
        for section in self.sections:
            self.place.addWidget(section)

    def refresh(self) -> None:
        self._sections()
        for form in (self.whole, self.common, self.form):
            form.refresh()
        self.parts.refresh()
        self.cases.refresh()

    def _picked(self) -> None:
        self._sections()
        self.common.refresh()
        self.form.refresh()
        self.parts.show_part()
        if self.cases.rowCount() != len(self.session.part.cases) or self.cases.item(0, 0) is None:
            self.cases.refresh()
        self.cases.show_case()

    def _revert(self) -> None:
        for field in self.findChildren(CommitField):
            if not field.is_retired:
                field.revert()
        self.cases.revert()

    def finish_editing(self) -> bool:
        """Potvrdí rozepsané hodnoty; False, když některá není číslo."""
        fields = [f for f in self.findChildren(CommitField) if not f.is_retired]
        for field in fields:
            field.submit()
        editor = self.cases.focusWidget()
        if editor is not None and editor is not self.cases:
            self.cases.setFocus()
        return not (self.cases.is_rejected or any(f.is_rejected for f in fields))


def _put_flow(part, flow: object):
    """Přepnutí mezi tokem a napětím přepočte zadaná čísla, zatížení dílu se nezmění."""
    if flow == part.flow or part.t <= 0:
        return replace(part, flow=flow)
    k = part.t if flow else 1 / part.t
    cases = tuple(replace(c, loads=tuple(float(f"{v * k:.10g}") for v in c.loads)) for c in part.cases)
    return replace(part, flow=flow, cases=cases)
