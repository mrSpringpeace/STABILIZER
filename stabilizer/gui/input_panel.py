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
from ..labels import EDGES, HOLES, MARKS, ONSETS, RIVETS, SECTIONS, rf_text, state_text
from ..model.material import Material
from ..model.new import free_name, new_part
from ..model.project import ENDS, KINDS, OPENINGS, Case, Girder, Panel, Part, Profile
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
        field.marked.connect(self.session.marked)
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
        field.marked.connect(self.session.marked)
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
        def update(x: object) -> None:
            visible = when(x)
            for w in widgets:
                w.setVisible(visible)
                if not visible and isinstance(w, CommitField) and w.is_rejected:
                    w.revert()                       # skryté pole nejde opravit a zadání na něm už nezávisí
        self.updates.append(update)


# ── rozměry podle druhu dílu ────────────────────────────────────────────────

def edge_options(free: bool = True) -> Options:
    return lambda _x: [(tr(EDGES[k]), k) for k in ("S", "E", "C", "F") if free or k != "F"]


def plate_sections(form: Form) -> list[Section]:
    size = Section(tr("Rozměry a materiál"))
    size.add(tr("Délka a (směr x)"), form.number(tr("délka"), "a"), "mm")
    size.add(tr("Šířka b (směr y)"), form.number(tr("šířka"), "b"), "mm", tr("Mezi řadami nýtů nebo mezi podporami."))
    size.add(tr("Tloušťka t"), form.number(tr("tloušťka"), "t"), "mm")
    size.add(tr("Poloměr zakřivení R"), form.number(tr("poloměr zakřivení"), "radius", 0.0), "mm",
             tr("Prázdné pole je rovná deska. Zakřivená je podél šířky b, která se měří po oblouku; směr x je rovný."))
    size.add(tr("Materiál"), form.material(tr("materiál")))
    edges = Section(tr("Okraje"))
    for i, name in enumerate((tr("Levý (x = 0)"), tr("Pravý (x = a)"), tr("Dolní (y = 0)"), tr("Horní (y = b)"))):
        edges.add(name, form.choice(tr("okraje"), "edges", edge_options(), get=lambda x, i=i: x.edges[i], key=f"edge{i}",
                                    put=lambda x, v, i=i: replace(x, edges=x.edges[:i] + v + x.edges[i + 1:])),
                  tip=tr("Vetknutí volte, jen když okraj opravdu drží natočení. Plech přinýtovaný k tenké výztuze je blíž kloubu.") + " " +
                  tr("Výztuha drží okraj rovný a natočení mu brání jen svou tuhostí v kroucení."))
    twist = tr("Moment tuhosti výztuhy v kroucení. Najdete ho ve výpočtovém listu dílu Profil se stejným průřezem.")
    polar = tr("Polární moment průřezu výztuhy k čáře styku s plechem, Ip = Iy + Iz + A·e², kde e je vzdálenost těžiště od této čáry. "
               "Potřebný jen u tlačené výztuhy.")
    for name, x, y, sides in ((tr("Výztuhy ve směru x"), "jx", "ix", slice(2, 4)), (tr("Výztuhy ve směru y"), "jy", "iy", slice(0, 2))):
        for label, key, tip in (("J", x, twist), ("Ip", y, polar)):
            form.shown(edges.add(f"{name}: {label}", form.number(tr("výztuha v okraji"), key, 0.0), "mm⁴", tip),
                       lambda part, sides=sides: "E" in part.edges[sides])
    shared = form.flag(tr("Za výztuhou pokračuje další pole"), "shared")
    shared.setToolTip(tr("Sousední pole se boulí na opačnou stranu a kroutí tutéž výztuhu, na každé z obou "
                         "proto připadá polovina její tuhosti."))
    form.shown(edges.add_wide(shared), lambda part: "E" in part.edges)
    edges.add(tr("Nýty v okrajích"), form.choice(tr("nýty"), "rivets", lambda _x: [(tr(v), k) for k, v in RIVETS.items()],
                                                 put=lambda x, v: replace(x, rivets=v, pitch=x.pitch or 20.0)),
              tip=tr("Řady nýtů v dolním a horním okraji. Program zkontroluje, že se plech nevyboulí mezi nýty."))
    form.shown(edges.add(tr("Rozteč nýtů"), form.number(tr("rozteč nýtů"), "pitch"), "mm"), lambda x: bool(x.rivets))
    return [size, edges]


class WallTable(QWidget):
    """Stěny vlastního průřezu: souřadnice konců ve střednicích a tloušťka. Jde vložit z Excelu."""

    def __init__(self, form: Form):
        super().__init__()
        self.form, self._filling, self._bad = form, False, False
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["y1", "z1", "y2", "z2", "t"])
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(170)
        self.table.itemChanged.connect(self._edited)
        add, drop, paste = QPushButton(tr("Přidat stěnu")), QPushButton(tr("Smazat stěnu")), QPushButton(tr("Vložit"))
        paste.setToolTip(tr("Pět sloupců ze schránky: y1, z1, y2, z2, t v mm."))
        add.clicked.connect(lambda _=False: self._add())
        drop.clicked.connect(lambda _=False: self._drop())
        paste.clicked.connect(lambda _=False: self.paste())
        row = QHBoxLayout()
        for button in (add, drop, paste):
            row.addWidget(button)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.table)
        box.addLayout(row)

    def show_walls(self, part: Part) -> None:
        self._filling = True
        self.table.setRowCount(len(part.walls))
        for r, wall in enumerate(part.walls):
            for c, value in enumerate(wall):
                item = QTableWidgetItem(number_text(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r, c, item)
        self._filling = False

    def _put(self, walls: tuple) -> None:
        self.form.change(tr("stěny průřezu"), walls=walls)

    def _edited(self, item: QTableWidgetItem) -> None:
        if self._filling:
            return
        walls = [list(w) for w in self.form.target.walls]
        try:
            walls[item.row()][item.column()] = number_from(item.text())
        except ValueError:
            self._bad = True
            self.show_walls(self.form.target)        # neplatné číslo se vrátí na poslední platné
            QMessageBox.warning(self.window(), "STABILIZER", tr("Zadejte číslo."))
            return
        self._put(tuple(map(tuple, walls)))

    def finish(self) -> bool:
        """Potvrdí rozepsanou buňku; False, když v ní není číslo."""
        self._bad = False
        editor = self.table.focusWidget()
        if editor is not None and editor is not self.table:
            self.table.setFocus()
        return not self._bad

    def _add(self) -> None:
        walls = self.form.target.walls
        last = walls[-1] if walls else (0.0, 0.0, 0.0, 0.0, 1.0)
        self._put((*walls, (last[2], last[3], last[2] + 20.0, last[3], last[4])))

    def _drop(self) -> None:
        walls, at = self.form.target.walls, self.table.currentRow()
        if len(walls) > 1:
            at = at if at >= 0 else len(walls) - 1
            self._put(walls[:at] + walls[at + 1:])

    def paste(self) -> bool:
        try:
            rows = [[number_from(c) for c in line.split("\t")] for line in QApplication.clipboard().text().splitlines() if line.strip()]
            if not rows or any(len(r) != 5 for r in rows):
                raise ValueError
        except ValueError:
            QMessageBox.warning(self.window(), "STABILIZER", tr("Ve schránce nejsou řádky s pěti čísly: y1, z1, y2, z2, t."))
            return False
        self._put(tuple(map(tuple, rows)))
        return True


def _with_shape(part: Part, shape: str) -> Part:
    """Vlastní průřez začne ze stěn toho, který byl vybraný."""
    walls = tuple(tuple(round(v, 6) for v in w) for w in part.outline) if shape == "own" and part.shape != "own" else part.walls
    return replace(part, shape=shape, walls=walls if shape == "own" else ())


def shape_section(form: Form, title: str, shapes: tuple[str, ...]) -> Section:
    size = Section(title)
    size.add(tr("Tvar"), form.choice(tr("tvar průřezu"), "shape", lambda _x: [(tr(SECTIONS[k]), k) for k in shapes], put=_with_shape))
    same = tr("Prázdné pole znamená stejně jako předchozí.")

    def row(label: str, what: str, name: str, shapes: str, empty: float | None = None, tip: str = "") -> None:
        form.shown(size.add(label, form.number(what, name, empty), "mm", tip), lambda x: x.shape in shapes)
    row(tr("Výška h"), tr("výška"), "h", "UZLTIHO", tip=tr("Vnější rozměr, jak je na výkrese."))
    row(tr("Šířka b1"), tr("šířka"), "b1", "UZLTIHO", tip=tr("Horní pásnice i s tloušťkou stojiny; u L, T a trubky jediná šířka."))
    row(tr("Šířka b2"), tr("šířka"), "b2", "UZIH", 0.0, tr("Dolní pásnice i s tloušťkou stojiny, u klobouku každá z obou.") + " " + same)
    row(tr("Lem c1"), tr("lem"), "c1", "UZH", 0.0, tr("Vnější výška lemu horní pásnice, u klobouku obou. Prázdné pole je bez lemu."))
    row(tr("Lem c2"), tr("lem"), "c2", "UZ", 0.0, tr("Vnější výška lemu dolní pásnice. Prázdné pole je bez lemu."))
    row(tr("Tloušťka stojiny tw"), tr("tloušťka"), "tw", "UZLTIHO")
    row(tr("Tloušťka t1"), tr("tloušťka"), "t1", "UZLTIHO", 0.0, tr("Horní nebo jediná pásnice.") + " " + same)
    row(tr("Tloušťka t2"), tr("tloušťka"), "t2", "UZIH", 0.0, tr("Dolní pásnice.") + " " + same)
    table = WallTable(form)
    form.updates.append(lambda x: table.show_walls(x))
    form.shown(size.add_wide(table), lambda x: x.shape == "own")
    form.walls = table
    size.add(tr("Materiál"), form.material(tr("materiál")))
    return size


def profile_sections(form: Form) -> list[Section]:
    size = shape_section(form, tr("Průřez a materiál"), Profile.ALLOWED)
    held = Section(tr("Délka a uložení"))
    held.add(tr("Délka L"), form.number(tr("délka"), "length"), "mm", tr("Mezi podporami, které brání posunu i natočení průřezu."))
    tip = tr("Vzpěrná délka je L/√c. Kloub má c = 1, vetknutí na obou koncích c = 4. Skutečné vetknutí bývá mnohem měkčí.")
    held.add(tr("c pro ohyb k ose y"), form.number(tr("uložení"), "cy"), tip=tip)
    held.add(tr("c pro ohyb k ose z"), form.number(tr("uložení"), "cz"), tip=tip)
    held.add(tr("c pro zkrut"), form.number(tr("uložení"), "ct"), tip=tip)
    held.add(tr("Prohnutí"), form.number(tr("prohnutí"), "bow", 0.0), "mm",
             tr("Největší odchylka osy od přímky, změřená nebo dovolená. U prutu s volným koncem je to vychýlení konce. "
                "Běžné lisované profily mají do 1/1000 délky. Prázdné pole je rovný prut."))
    return [size, held]


def _with_hole(part: Part, hole: str) -> Part:
    """Nový tvar převezme rozměry předchozího, aby bylo zadání hned úplné."""
    height = part.height or part.d
    return replace(part, hole=hole, height=height if hole in ("slot", "rect") else 0.0,
                   radius=part.radius or round(min(part.d, height) / 5, 1) if hole == "rect" else 0.0)


def web_sections(form: Form) -> list[Section]:
    size = Section(tr("Stojina a materiál"))
    size.add(tr("Výška h"), form.number(tr("výška"), "h"), "mm", tr("Mezi řadami nýtů, u ohýbaných pásnic mezi jejich těžišti."))
    size.add(tr("Tloušťka t"), form.number(tr("tloušťka"), "t"), "mm")
    size.add(tr("Materiál"), form.material(tr("materiál")))
    holes = Section(tr("Otvory"))
    holes.add(tr("Tvar"), form.choice(tr("tvar otvoru"), "hole", lambda _x: [(tr(v), k) for k, v in HOLES.items()],
                                      put=_with_hole))
    layout = form.choice(tr("uspořádání otvorů"), "row", lambda _x: [(tr("řada s roztečí b"), True), (tr("jeden v poli délky b"), False)])
    form.shown(holes.add(tr("Uspořádání"), layout, tip=tr("Pole s jedním otvorem má výztuhy po obou stranách.")), lambda x: not x.formed)
    holes.add(tr("Rozteč nebo délka b"), form.number(tr("rozteč"), "b"), "mm")
    holes.add(tr("Průměr nebo šířka D"), form.number(tr("průměr"), "d"), "mm", tr("Světlý rozměr otvoru ve směru délky stojiny."))
    form.shown(holes.add(tr("Výška otvoru Dy"), form.number(tr("výška otvoru"), "height"), "mm"), lambda x: x.hole in ("slot", "rect"))
    form.shown(holes.add(tr("Zaoblení rohů r"), form.number(tr("zaoblení"), "radius"), "mm"), lambda x: x.hole == "rect")
    form.shown(holes.add(tr("Okraje stojiny"), form.choice(tr("okraje"), "edge", lambda _x: [(tr(EDGES[k]), k) for k in "SC"])),
               lambda x: not x.formed)
    return [size, holes]


def panel_sections(form: Form) -> list[Section]:
    skin = Section(tr("Potah a rozteč"))
    skin.add(tr("Tloušťka potahu t"), form.number(tr("tloušťka"), "t"), "mm")
    skin.add(tr("Materiál potahu"), form.material(tr("materiál potahu"), "skin"))
    skin.add(tr("Rozteč výztuh b"), form.number(tr("rozteč výztuh"), "b"), "mm")
    skin.add(tr("Délka L"), form.number(tr("délka"), "length"), "mm", tr("Mezi žebry nebo přepážkami, které panel podpírají."))
    skin.add(tr("Uložení c"), form.number(tr("uložení"), "c"),
             tip=tr("Vzpěrná délka je L/√c. Kloub má c = 1. Pro běžný panel křídla přes žebra uvádí Niu c = 1,5."))
    skin.add(tr("Uložení cm"), form.number(tr("uložení uprostřed"), "cm"),
             tip=tr("Pro moment od tlaku na potah uprostřed mezi žebry. 1 je kloub, 4 vetknutí, Niu doporučuje 2."))
    skin.add(tr("Uložení cs"), form.number(tr("uložení nad žebrem"), "cs"),
             tip=tr("Pro moment od tlaku na potah nad žebrem. 1 je kloub, 4 vetknutí, Niu doporučuje 3,5."))
    skin.add(tr("Poloměr zakřivení R"), form.number(tr("poloměr zakřivení"), "radius", 0.0), "mm",
             tr("Zakřivení potahu trupu, výztuhy jsou uvnitř a běží podél osy válce. Prázdné pole je rovný potah."))
    skin.add(tr("Plocha žebra"), form.number(tr("plocha žebra"), "rib", 0.0), "mm²",
             tr("U rovného potahu průřez pásnice žebra, u zakřiveného celé přepážky. Potřebuje ji výpočet diagonálního tahu, "
                "když se potah smykem vyboulí."))
    form.shown(skin.add(tr("Přepážky"), form.choice(tr("přepážky"), "floating", lambda _x: [
        (tr("přinýtované k potahu"), False), (tr("plovoucí, jen na výztuhách"), True)]),
        tip=tr("Plovoucí přepážka potah nepodpírá a výztuhy ji ohýbají.")), lambda x: x.radius > 0)
    form.shown(skin.add(tr("Setrvačnost přepážky"), form.number(tr("poloměr setrvačnosti přepážky"), "hoop", 0.0), "mm",
                        tr("Poloměr setrvačnosti přepážky s potahem šířky L. Rozhoduje, jestli ve smyku neztratí stabilitu celý trup.")),
               lambda x: x.radius > 0)
    stringer = shape_section(form, tr("Výztuha"), Panel.ALLOWED)
    rivets = rivet_section(form, tr("Nýty"))
    rivets.add(tr("Průměr nýtu d"), form.number(tr("průměr"), "d"), "mm")
    rivets.add(tr("Únosnost v tahu"), form.number(tr("únosnost nýtu"), "pull", 0.0), "N",
               tr("Jednoho nýtu včetně protažení hlavy potahem. Bez ní program neposoudí zvlnění potahu."))
    return [skin, stringer, rivets]


def rivet_section(form: Form, title: str) -> Section:
    rivets = Section(title)
    rivets.add(tr("Hlava"), form.choice(tr("nýty"), "rivets", lambda _x: [(tr(v), k) for k, v in RIVETS.items() if k]))
    rivets.add(tr("Rozteč nýtů"), form.number(tr("rozteč nýtů"), "pitch"), "mm")
    rivets.add(tr("Vzdálenost od stojiny"), form.number(tr("vzdálenost nýtů"), "offset", 0.0), "mm",
               tr("Od střednice stojiny k řadě nýtů. Prázdné pole je střed paty."))
    return rivets


def girder_sections(form: Form) -> list[Section]:
    web = Section(tr("Stojina"))
    web.add(tr("Tloušťka t"), form.number(tr("tloušťka"), "t"), "mm")
    web.add(tr("Materiál stojiny"), form.material(tr("materiál stojiny"), "skin"))
    web.add(tr("Výška he"), form.number(tr("výška"), "depth"), "mm",
            tr("Mezi těžišti pásnic. Smykový tok q je posouvající síla dělená he."))
    web.add(tr("Výška pole hc"), form.number(tr("výška pole"), "clear"), "mm",
            tr("Světlá výška mezi pásnicemi. Když je pásnice jen z jedné strany stojiny, měří se mezi řadami nýtů."))
    web.add(tr("Výška mezi nýty hR"), form.number(tr("výška mezi nýty"), "gauge", 0.0), "mm",
            tr("Mezi řadami nýtů stojiny v horní a dolní pásnici. Prázdné pole znamená stejně jako he."))
    posts = Section(tr("Rozmístění výztuh"))
    posts.add(tr("Výztuhy"), form.choice(tr("strany výztuh"), "double", lambda _x: [
        (tr("z jedné strany"), False), (tr("z obou stran"), True)]), tip=tr("Z obou stran znamená dvojici stejných výztuh proti sobě."))
    posts.add(tr("Rozteč výztuh b"), form.number(tr("rozteč výztuh"), "b"), "mm")
    posts.add(tr("Délka hU"), form.number(tr("délka"), "length"), "mm", tr("Mezi nýty, které výztuhu drží v horní a dolní pásnici."))
    holes = Section(tr("Otvory mezi výztuhami"))
    holes.add(tr("Otvor"), form.choice(tr("otvor"), "hole", lambda _x: [(say(v), k) for k, v in OPENINGS.items()]),
              tip=tr("Jeden uprostřed každého pole. Otvor bez lemu a bez prstence metoda nepokrývá."))
    form.shown(holes.add(tr("Průměr D"), form.number(tr("průměr otvoru"), "d", 0.0), "mm", tr("Světlý průměr otvoru.")),
               lambda x: bool(x.hole))
    for label, what, name, unit, tip in (
            (tr("Šířka prstence W"), tr("šířka prstence"), "ring", "mm", tr("Od okraje otvoru k vnějšímu okraji prstence.")),
            (tr("Tloušťka prstence tr"), tr("tloušťka prstence"), "ring_t", "mm",
             tr("Prstenec je přinýtovaný z jedné strany a je ze stejného materiálu jako stojina.")),
            (tr("Nýty prstence"), tr("únosnost nýtů prstence"), "hold", "N",
             tr("Únosnost všech nýtů na jedné straně otvoru, mezi dvěma rovnoběžnými tečnami otvoru."))):
        form.shown(holes.add(label, form.number(what, name, 0.0), unit, tip), lambda x: x.hole == "ring")
    upright = shape_section(form, tr("Průřez výztuhy"), Girder.ALLOWED)
    caps = Section(tr("Pásnice"))
    caps.add(tr("Plocha AF"), form.number(tr("plocha pásnice"), "cap"), "mm²", tr("Menší z obou pásnic."))
    caps.add(tr("Tuhost IT + IC"), form.number(tr("tuhost pásnic"), "stiff"), "mm⁴",
             tr("Součet momentů setrvačnosti obou pásnic k jejich vlastním těžištím, pro ohyb v rovině stojiny."))
    caps.add(tr("Tloušťka ramene tF"), form.number(tr("tloušťka"), "tf"), "mm", tr("Ramene, které leží na stojině."))
    caps.add(tr("Pásnice drží stojinu"), form.choice(tr("strany pásnic"), "twin", lambda _x: [
        (tr("z obou stran"), True), (tr("z jedné strany"), False)]))
    caps.add(tr("Materiál pásnic"), form.material(tr("materiál pásnic"), "chord"))
    caps.add(tr("Napětí při cripplingu"), form.number(tr("crippling pásnice"), "crush", 0.0), "MPa",
             tr("Tlačené pásnice. Spočítá ho třeba díl Profil se stejným průřezem a materiálem."))
    caps.add(tr("Průřezový modul"), form.number(tr("průřezový modul pásnice"), "modulus", 0.0), "mm³",
             tr("Slabší pásnice pro ohyb v rovině stojiny, k vzdálenějšímu vláknu."))
    last = end_section(form)
    rivets = rivet_section(form, tr("Nýty výztuhy"))
    rivets.add(tr("Únosnost v tahu"), form.number(tr("únosnost nýtu"), "pull", 0.0), "N",
               tr("Jednoho nýtu včetně protažení hlavy stojinou."))
    form.shown(rivets.add(tr("Únosnost ve střihu"), form.number(tr("únosnost nýtu"), "cut", 0.0), "N",
                          tr("Jednoho nýtu v jednom střihu. Drží dvojici výztuh pohromadě.")), lambda x: x.double)
    rivets.add(tr("Konec výztuhy"), form.number(tr("únosnost nýtů"), "joint", 0.0), "N",
               tr("Únosnost všech nýtů, které spojují konec výztuhy s pásnicí."))
    rivets.add(tr("Stojina v pásnici"), form.number(tr("únosnost nýtů"), "seam", 0.0), "N/mm",
               tr("Únosnost řady nýtů mezi stojinou a pásnicí na milimetr délky."))
    return [web, posts, holes, upright, caps, rivets, last]


def end_section(form: Form) -> Section:
    last = Section(tr("Konec stojiny"))
    last.add(tr("Konec"), form.choice(tr("konec stojiny"), "end", lambda _x: [(say(v), k) for k, v in ENDS.items()]),
             tip=tr("Na konci nosníku nemá šikmý tah plechu protiváhu a táhne krajní výztuhu dovnitř."))

    def field(label: str, what: str, name: str, unit: str, tip: str, ends: tuple[str, ...], empty: float = 0.0) -> None:
        form.shown(last.add(label, form.number(what, name, empty), unit, tip), lambda x: x.end in ends)
    bay, both, post = ("bay",), ("bay", "post"), ("post",)
    field(tr("Šířka pole"), tr("šířka krajního pole"), "bay", "mm", tr("Mezi řadami nýtů poslední běžné a krajní výztuhy."), bay)
    field(tr("Tloušťka pole"), tr("tloušťka krajního pole"), "bay_t", "mm",
          tr("Celková i se zesílením, které je se stojinou spojené tak, že nese jako celek."), bay)
    field(tr("Výška dílčího pole"), tr("výška dílčího pole"), "bay_h", "mm",
          tr("Největší výška mezi vodorovnými výztuhami krajního pole. Prázdné pole znamená, že tam žádné nejsou."), bay)
    field(tr("Plocha výztuhy"), tr("plocha krajní výztuhy"), "post", "mm²",
          tr("Krajní výztuhy, materiál je stejný jako u ostatních."), both)
    field(tr("I kolmo ke stojině"), tr("tuhost krajní výztuhy"), "post_out", "mm⁴", tr("Pro vybočení výztuhy ze stojiny."), both)
    field(tr("I v rovině stojiny"), tr("tuhost krajní výztuhy"), "post_in", "mm⁴", tr("Pro ohyb vodorovným tahem plechu."), post)
    field(tr("W v rovině stojiny"), tr("průřezový modul krajní výztuhy"), "post_w", "mm³", tr("K vzdálenějšímu vláknu."), post)
    field(tr("Crippling výztuhy"), tr("crippling krajní výztuhy"), "post_crush", "MPa",
          tr("Napětí při cripplingu krajní výztuhy. Spočítá ho třeba díl Profil."), both)
    return last


FORMS: dict[str, Callable[[Form], list[Section]]] = {"plate": plate_sections, "profile": profile_sections, "web": web_sections,
                                                     "girder": girder_sections, "panel": panel_sections}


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


UNIT = r"(da|[kM])?Nm{0,2}|[cdk]?m|mm|[hkMG]?Pa|m?bar|atm|kgf?|kp|lbs?f?|kips?|[kp]s[if]|in|ft"
NUMBER = re.compile(rf"[\W_]*\d[\d\W_]*(e[+\-\u2212]?\d+)?[\W_]*(({UNIT})[\W\d_\u00b2-\u2074]*)*"
                    r"|[\W_]*\d[\d\W_]*\s[^\W\d]+|#[^\W\d].*", re.IGNORECASE)


# číslo s jednotkou a čímkoli za ní
MEASURED = re.compile(rf"[\W_]*\d[\d\W_]*(e[+\-\u2212]?\d+)?[\W_]*({UNIT})(?![^\W\d_])", re.IGNORECASE)


def _plain(text: str) -> str:
    return re.sub(r"[\W_]", "", text).casefold()


def _names(head: str, cells: list[str], symbols: list[str]) -> bool:
    """Je první sloupec s neznámým záhlavím opravdu názvem stavu? Sloupec čísel s cizím záhlavím může být překlep v zatížení.

    Číslo je i ``(100)``, ``−100 N``, ``300 N/mm (limit)`` nebo chyba Excelu ``#N/A``. Záhlaví ``N_x`` je překlep v zatížení vždycky.
    """
    known = {"", "stav", "název", "zatěžovací stav", "case", "load case", "name", "lc", "č.", "no.", "id", "#"}
    filled = [c for c in cells if c]
    if head.casefold() in known:
        return True
    return not (re.search(r"[\[(]", head) or _plain(head) in map(_plain, symbols) or not filled
                or any(_is_number(c) or NUMBER.fullmatch(c) or MEASURED.match(c) for c in filled))


EMPTY = {"nan", "inf", "infinity", "n/a", "na", "none", "null"}      # chybějící hodnoty z jiných programů


def _are_names(cells: list[str]) -> bool:
    """Jsou to bez pochyb názvy stavů? Musí začínat písmenem; ``300x``, ``−300 N`` ani ``#N/A`` název být nemusí."""
    filled = [c for c in cells if c]
    return bool(filled) and all(c[0].isalpha() and c.casefold() not in EMPTY for c in filled)


class Ambiguous(ValueError):
    """Pět čísel bez záhlaví u desky: pět zatížení s přetlakem, nebo název stavu a čtyři bez něj?"""


def read_rows(text: str, columns: list[tuple[str, str]], word: str) -> list[Case]:
    """Stavy ze schránky: sloupec s názvem je nepovinný, záhlaví může sloupce přeházet nebo některé vynechat."""
    rows = [[c.strip() for c in line.split("\t")] for line in text.splitlines()]
    rows = [r for r in rows if any(r)]
    if not rows:
        raise ValueError("")
    width = max(max(i for i, c in enumerate(r) if c) for r in rows) + 1
    cut = max(map(len, rows)) > width                      # s prázdným sloupcem na konci může být první číslo název
    rows = [(r + [""] * width)[:width] for r in rows]
    symbols = [s for s, _ in columns]
    head = rows[0]
    if len(rows) > 1 and any(not _is_number(c) for c in head[1:]) or len(rows) > 1 and width == 1 and not _is_number(head[0]):
        order: list[int | None] = []
        for i, cell in enumerate(head):
            found = re.fullmatch(r"([^\s\[(]+)\s*(?:[\[(](.*?)[\])])?", cell)
            at = symbols.index(found[1]) if found and found[1] in symbols else None
            lost = at is None and (i > 0 or not _names(cell, [r[0] for r in rows[1:]], symbols))
            if lost or at is not None and (at in order or found[2] not in (None, columns[at][1])):  # type: ignore[index]
                raise ValueError("\t".join(head))        # neznámý sloupec nebo jiná jednotka by se tiše spletly
            order.append(at)
        rows = rows[1:]
    elif width == 5 and len(columns) in (4, 5) and not _are_names([r[0] for r in rows]):
        raise Ambiguous("\t".join(rows[0]))
    elif width == len(columns) + 1:
        order = [None, *range(len(columns))]
    elif width == len(columns) and not cut and all(_is_number(c) for r in rows for c in r):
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
        self._kind = ""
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
        if len(part.cases) != self.rowCount() or part.KIND != self._kind:
            self._bad.clear()
        self._kind = part.KIND
        columns = part.columns()
        if any(column > len(columns) for _, column in self._bad):      # odmítnutý přetlak musí zůstat vidět, dokud se neopraví
            columns = part.all_columns()
        self.setColumnCount(len(columns) + 1)
        self.setHorizontalHeaderLabels([tr("Stav"), *(f"{s}\n[{u}]" for s, u in columns)])
        for i, load in enumerate(part.LOADS[:len(columns)], 1):
            self.horizontalHeaderItem(i).setToolTip(say(load.text))
        self.setRowCount(len(part.cases))
        for row, case in enumerate(part.cases):
            for column, text in enumerate((case.name, *map(number_text, case.loads[:len(columns)]))):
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
        self.session.marked.emit()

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
        except Ambiguous as e:
            self.complain(tr("Řádek „{row}“ může být název stavu a čtyři zatížení, nebo pět zatížení i s přetlakem. Přidejte nad čísla "
                             "řádek se záhlavím. Nic se nevložilo.", row=str(e).replace("\t", "  ")))
            return False
        except ValueError as e:
            if str(e):
                self.complain(tr("Řádek „{row}“ nejde přečíst, nic se nevložilo.", row=str(e).replace("\t", "  ")))
            return False
        self._bad.clear()
        size = len(self.session.part.LOADS)
        found = tuple(replace(c, loads=(*c.loads, *[0.0] * (size - len(c.loads)))) for c in found)     # skryté sloupce jsou nulové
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

    def is_rejected(self) -> bool:
        """Je v zadání označená hodnota, kterou model nepřijal?"""
        return self.cases.is_rejected or any(f.is_rejected for f in self.findChildren(CommitField) if not f.is_retired)

    def finish_editing(self) -> bool:
        """Potvrdí rozepsané hodnoty; False, když některá není číslo."""
        fields = [f for f in self.findChildren(CommitField) if not f.is_retired]
        for field in fields:
            field.submit()
        editor = self.cases.focusWidget()
        if editor is not None and editor is not self.cases:
            self.cases.setFocus()
        walls = self.findChildren(WallTable)
        good = [table.finish() for table in walls]
        return all(good) and not self.is_rejected()


def _put_flow(part, flow: object):
    """Přepnutí mezi tokem a napětím přepočte zadaná čísla, zatížení dílu se nezmění."""
    if flow == part.flow or part.t <= 0:                   # bez tloušťky nejde přepočítat, jednotka proto zůstane
        return part
    k = part.t if flow else 1 / part.t
    cases = tuple(replace(c, loads=(*(float(f"{v * k:.10g}") for v in c.loads[:4]), *c.loads[4:])) for c in part.cases)
    return replace(part, flow=flow, cases=cases)
