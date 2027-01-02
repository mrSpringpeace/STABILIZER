"""Hlavní okno: zadání, výkres a výpočtový list, výsledky."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtPrintSupport import QPrintDialog
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..i18n import DEFAULT, say, set_language, tr
from ..io import xlsx
from ..io.stabfile import FileError, load
from ..model.new import new_project
from ..model.project import Plate, Project
from . import report, theme
from .drawing import DrawingView
from .icons import action_icon
from .input_panel import InputPanel
from .manual import ManualWindow
from .materials import MaterialDialog
from .results_panel import ResultsPanel
from .session import Session
from .settings import Settings
from .sheet_view import SheetView

EXAMPLE_DIR = Path(__file__).parents[2] / "examples"
EXAMPLES = {
    "niu_plates.stab": "Rovné desky podle Niua, kap. 11", "skin_fields.stab": "Pole potahu a stojiny",
    "curved.stab": "Zakřivené desky: příklad z Niua, potah trupu s nýty",
    "profiles.stab": "Profily: sloupek U, Z podle Niua, klobouk",
    "webs.stab": "Stojiny s otvory: příklad z Niua, prolisy, velký výřez",
    "girders.stab": "Stojiny s výztuhami: příklad z Niua, zkouška NACA, nosník",
    "panels.stab": "Vyztužené panely: panel J podle Niua, Z a klobouk",
    "fuselage.stab": "Potah trupu: zkouška válce NACA, příklad z Niua, bok trupu"}
THEMES = {"grey": "Šedý", "light": "Světlý", "dark": "Tmavý"}


def source_texts() -> list[str]:
    return [*THEMES.values(), *EXAMPLES.values()]


def load_example(path: Path) -> Project:
    """Příklad s názvy v jazyce programu."""
    project = load(path)
    parts = tuple(replace(p, name=tr(p.name), reason=tr(p.reason), cases=tuple(replace(c, name=_case_name(c.name)) for c in p.cases))
                  for p in project.parts)
    return replace(project, title=tr(EXAMPLES.get(path.name, project.title)), parts=parts)


def _case_name(name: str) -> str:
    word, space, count = name.rpartition(" ")
    return f"{tr('Stav')} {count}" if space and word == "Stav" else tr(name)


def first_project() -> Project:
    return new_project(f"{say(Plate.TITLE)} 1", f"{tr('Stav')} 1")


class MainWindow(QMainWindow):
    def __init__(self, session: Session | None = None):
        super().__init__()
        self.settings = Settings()
        set_language(self.settings.text("language", DEFAULT))
        self.session = session or Session(first_project(), self)
        self.setAcceptDrops(True)
        self.resize(1420, 880)
        self._manual: ManualWindow | None = None
        self._tab = 0
        self._apply_theme()
        self._build()
        self.session.changed.connect(self._on_changed)
        self.session.picked.connect(self._on_changed)
        geometry = self.settings.raw("geometry")
        if geometry:
            self.restoreGeometry(geometry)

    # ── sestavení okna ──────────────────────────────────────────────────────

    @property
    def colors(self) -> dict:
        return theme.tokens(self.settings.text("theme", "grey"))

    def _apply_theme(self) -> None:
        theme.apply_theme(QApplication.instance(), self.settings.text("theme", "grey"))

    def _build(self) -> None:
        """Vytvoří obsah okna; po změně motivu nebo jazyka se zavolá znovu."""
        for bar in self.findChildren(QToolBar):
            self.removeToolBar(bar)
            bar.deleteLater()
        for action in self.actions():
            self.removeAction(action)
            action.deleteLater()
        self.menuBar().clear()
        replaced = self.takeCentralWidget()
        if replaced:                             # starý obsah už nesmí poslouchat změny zadání
            replaced.hide()
            replaced.deleteLater()

        self.inputs = InputPanel(self.session, self.colors)
        self.drawing = DrawingView(self.session, self.colors)
        self.sheet = SheetView(self.session, self.colors)
        self.results = ResultsPanel(self.session, self.colors, self._ready, self.inputs.is_rejected)
        self.errors = QLabel(objectName="errors")
        self.errors.setWordWrap(True)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.drawing, tr("Výkres"))
        self.tabs.addTab(self.sheet, tr("Výpočtový list"))
        self.tabs.setCurrentIndex(self._tab)
        self.tabs.currentChanged.connect(lambda i: setattr(self, "_tab", i))
        middle = QWidget()
        box = QVBoxLayout(middle)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self.errors)
        box.addWidget(self.tabs, 1)
        self.split = QSplitter(Qt.Orientation.Horizontal)
        for w in (self.inputs, middle, self.results):
            self.split.addWidget(w)
        self.split.setStretchFactor(1, 1)
        self.split.setCollapsible(1, False)
        self.split.setSizes([410, 640, 370])
        state = self.settings.raw("split")
        if state:
            self.split.restoreState(state)
        self._make_actions()
        self.setCentralWidget(self.split)
        self._on_changed()

    def _action(self, text: str, run, keys: str | QKeySequence.StandardKey | None = None, icon: str = "",
                in_field: bool = False) -> QAction:
        """Akce okna. Rozepsané pole se před ní potvrdí, pokud nepatří právě jemu (``in_field``)."""
        action = QAction(text, self)
        if keys is not None:
            action.setShortcut(QKeySequence(keys))
        if icon:
            action.setIcon(action_icon(icon, self.colors))
        action.triggered.connect(lambda _=False: (in_field or self.finish_editing(), run()))
        shown = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        action.setToolTip(f"{text}  ({shown})" if shown else text)
        self.addAction(action)
        return action

    def _make_actions(self) -> None:
        a, std = self._action, QKeySequence.StandardKey
        self.act_new = a(tr("Nový"), self.new, std.New, "new")
        self.act_open = a(tr("Otevřít…"), self.open_dialog, std.Open, "open")
        self.act_save = a(tr("Uložit"), self.save, std.Save, "save")
        self.act_save_as = a(tr("Uložit jako…"), self.save_as, "Ctrl+Shift+S")
        self.act_report = a(tr("Uložit protokol…"), self.report_dialog, "Ctrl+R", "report")
        self.act_excel = a(tr("Uložit výpočet do Excelu…"), self.excel_dialog, "Ctrl+E", "table")
        self.act_print = a(tr("Tisknout protokol…"), self.print_dialog, std.Print, "print")
        self.act_quit = a(tr("Konec"), self.close)
        self.act_undo = a(tr("Zpět"), self._undo, std.Undo, "undo")
        self.act_redo = a(tr("Znovu"), self._redo, "Ctrl+Y", "redo", in_field=True)
        self.act_add = a(tr("Přidat stav"), lambda: self.inputs.cases.add_case(), "Ctrl+D", "add")
        self.act_remove = a(tr("Smazat stav"), lambda: self.inputs.cases.remove_cases(), icon="remove")
        self.act_materials = a(tr("Materiály…"), self.show_materials, "Ctrl+K", "catalog")
        self.act_manual = a(tr("Manuál"), self.show_manual, std.HelpContents)
        self.act_about = a(tr("O programu"), self.about)

        self._looks: list[tuple[QAction, str, str, str]] = []
        bar = self.menuBar()
        menu = bar.addMenu(tr("Soubor"))
        menu.addActions([self.act_new, self.act_open])
        self.recent = menu.addMenu(tr("Naposledy otevřené"))
        self.recent.aboutToShow.connect(self._fill_recent)
        examples = menu.addMenu(tr("Příklady"))
        for name, label in EXAMPLES.items():
            action = examples.addAction(tr(label), lambda name=name: self.open_example(EXAMPLE_DIR / name))
            action.setEnabled((EXAMPLE_DIR / name).is_file())
        menu.addActions([self.act_save, self.act_save_as])
        menu.addSeparator()
        menu.addActions([self.act_report, self.act_excel, self.act_print])
        menu.addSeparator()
        menu.addAction(self.act_quit)
        menu = bar.addMenu(tr("Úpravy"))
        menu.addActions([self.act_undo, self.act_redo])
        menu.addSeparator()
        menu.addActions([self.act_add, self.act_remove])
        menu.addSeparator()
        menu.addAction(self.act_materials)
        menu = bar.addMenu(tr("Zobrazení"))
        self._choices(menu.addMenu(tr("Motiv")), "theme", {k: tr(v) for k, v in THEMES.items()}, "grey")
        self._choices(menu.addMenu("Jazyk / Language"), "language", {"en": "English", "cs": "Čeština"}, DEFAULT)
        bar.addMenu(tr("Nápověda")).addActions([self.act_manual, self.act_about])

        top = QToolBar(tr("Hlavní lišta"), objectName="top", movable=False)
        top.setIconSize(QSize(20, 20))
        for group in ([self.act_new, self.act_open, self.act_save], [self.act_undo, self.act_redo],
                      [self.act_add, self.act_remove], [self.act_materials], [self.act_report, self.act_excel, self.act_print]):
            top.addActions(group)
            top.addSeparator()
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, top)

    def _choices(self, menu, key: str, options: dict[str, str], default: str) -> None:
        group = QActionGroup(menu)
        for value, label in options.items():
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(self.settings.text(key, default) == value)
            action.triggered.connect(lambda _=False, value=value: self.set_look(key, value))
            group.addAction(action)
            self._looks.append((action, key, value, default))

    def set_look(self, key: str, value: str) -> None:
        """Změna motivu nebo jazyka; okno se přestaví se stejným zadáním."""
        if not self._ready():                        # přestavění by odmítnutou hodnotu zahodilo
            for action, name, option, default in self._looks:
                action.setChecked(self.settings.text(name, default) == option)
            return
        self.settings.set(key, value)
        set_language(self.settings.text("language", DEFAULT))
        self._apply_theme()
        self._remember_layout()
        QTimer.singleShot(0, self, self._build)      # nabídka, ze které změna přišla, musí nejdřív doběhnout

    # ── stav ────────────────────────────────────────────────────────────────

    def show_message(self, text: str) -> None:
        self.statusBar().showMessage(text, 9000)

    def _on_changed(self) -> None:
        s, h = self.session, self.session.history
        name = s.path.name if s.path else tr("bez názvu")
        self.setWindowTitle(f"{name}[*] – STABILIZER")
        self.setWindowModified(h.is_dirty)
        self.act_undo.setEnabled(h.can_undo)
        self.act_redo.setEnabled(h.can_redo)
        self.act_undo.setText(tr("Zpět: {what}", what=h.undo_label) if h.can_undo else tr("Zpět"))
        self.act_redo.setText(tr("Znovu: {what}", what=h.redo_label) if h.can_redo else tr("Znovu"))
        self.act_remove.setEnabled(len(s.part.cases) > 1)
        whole = bool(s.results) and None not in s.results
        self.act_report.setEnabled(whole)
        self.act_excel.setEnabled(whole)
        self.act_print.setEnabled(whole)
        lines = [say(n) for n in s.problems]
        lines += [f"{p.name}: {say(n)}" for p in s.project.parts for n in p.problems()]
        self.errors.setText(tr("Zadání má chybu, označený díl nemá výsledky.") + "\n" + "\n".join(lines[:6]))
        self.errors.setVisible(bool(lines))

    def _undo(self) -> None:
        if self.inputs.cases.is_rejected:            # poslední změna je ta odmítnutá
            self.inputs.cases.revert()
        else:
            self.session.undo()

    def _redo(self) -> None:
        if not self.inputs.cases.show_rejected():
            self.session.redo()

    def finish_editing(self) -> bool:
        return self.inputs.finish_editing()

    def _ready(self) -> bool:
        """Před vším, co ze zadání něco odnáší: rozepsané hodnoty musí být v modelu."""
        if self.finish_editing():
            return True
        self._complain(tr("V zadání je hodnota, která není číslo."), tr("Opravte označené pole, nebo změnu zrušte klávesou Esc."))
        return False

    def _complain(self, text: str, why: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, "STABILIZER", text, parent=self)
        box.setInformativeText(why)
        box.exec()

    # ── soubory ─────────────────────────────────────────────────────────────

    def may_discard(self) -> bool:
        """Zeptá se na neuložené změny; False znamená zůstat."""
        good = self.finish_editing()
        if good and not self.session.history.is_dirty:
            return True
        box = QMessageBox(QMessageBox.Icon.Question, "STABILIZER", tr("Zadání má neuložené změny."), parent=self)
        save = box.addButton(tr("Uložit"), QMessageBox.ButtonRole.AcceptRole)
        drop = box.addButton(tr("Zahodit"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(tr("Zrušit"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is save:
            return self.save()
        return box.clickedButton() is drop

    def new(self) -> None:
        if self.may_discard():
            self.session.reset(first_project())

    def _folder(self) -> str:
        return str(self.session.path.parent) if self.session.path else self.settings.text("folder")

    def open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Otevřít zadání"), self._folder(), tr("Zadání STABILIZER") + " (*.stab)")
        if path:
            self.open_path(Path(path))

    def open_path(self, path: Path) -> bool:
        if not self.may_discard():
            return False
        path = path.absolute()
        try:
            self.session.open(path)
        except (OSError, ValueError) as e:
            self._complain(tr("Soubor {name} nejde otevřít.", name=path.name), tr(str(e)) if isinstance(e, FileError) else str(e))
            return False
        self._remember(path)
        return True

    def open_example(self, path: Path) -> bool:
        """Příklad se otevře jako nové neuložené zadání, takže zůstane pro příště beze změny."""
        if not self.may_discard():
            return False
        self.session.reset(load_example(path))
        return True

    def _remember(self, path: Path) -> None:
        self.settings.add_recent(str(path))
        self.settings.set("folder", str(path.parent))

    def _fill_recent(self) -> None:
        self.recent.clear()
        for path in self.settings.recent():
            self.recent.addAction(path, lambda path=path: self.open_path(Path(path)))

    def save(self) -> bool:
        return self._save_to(self.session.path) if self.session.path else self.save_as()

    def save_as(self) -> bool:
        start = self.session.path or Path(self._folder()) / f"{tr('stabilita')}.stab"
        path = self._ask_path(tr("Uložit zadání"), start, {tr("Zadání STABILIZER"): ".stab"})
        return path is not None and self._save_to(path)

    def _ask_path(self, title: str, start: Path, kinds: dict[str, str]) -> Path | None:
        """Soubor k zápisu. Na přepsání se dialog ptá sám, kromě jména s doplněnou příponou."""
        filters = {f"{label} (*{suffix})": suffix for label, suffix in kinds.items()}
        name, chosen = QFileDialog.getSaveFileName(self, title, str(start), ";;".join(filters))
        if not name:
            return None
        if Path(name).suffix.lower() in kinds.values():
            return Path(name)
        path = Path(name + filters.get(chosen, next(iter(kinds.values()))))
        if path.exists() and QMessageBox.question(self, "STABILIZER", tr("Soubor {name} už existuje. Přepsat?", name=path.name)
                                                  ) != QMessageBox.StandardButton.Yes:
            return None
        return path

    def _save_to(self, path: Path) -> bool:
        if not self._ready():
            return False
        try:
            self.session.save(path)
        except (OSError, FileError) as e:
            self._complain(tr("Soubor {name} nejde uložit.", name=path.name), tr(str(e)) if isinstance(e, FileError) else str(e))
            return False
        self._remember(path)
        self.show_message(tr("Uloženo."))
        return True

    # ── protokol ────────────────────────────────────────────────────────────

    @property
    def _source(self) -> str:
        return self.session.path.name if self.session.path else tr("neuložené zadání")

    def _report(self) -> list[report.Block]:
        return report.build(self.session.project, self.session.results, self._source)

    def report_dialog(self) -> None:
        if not self._ready() or not self.act_report.isEnabled():
            return
        stem = self.session.path.stem if self.session.path else tr("stabilita")
        path = self._ask_path(tr("Uložit protokol"), Path(self._folder()) / f"{stem}.pdf",
                              {"PDF": ".pdf", "Word": ".docx", "HTML": ".html"})
        if path:
            self.write_report(path)

    def write_report(self, path: Path) -> bool:
        return self._write(path, lambda: report.write(self._report(), path), tr("Protokol uložen: {name}", name=path.name))

    def excel_dialog(self) -> None:
        if not self._ready() or not self.act_excel.isEnabled():
            return
        stem = self.session.path.stem if self.session.path else tr("stabilita")
        path = self._ask_path(tr("Uložit výpočet do Excelu"), Path(self._folder()) / f"{stem}.xlsx", {"Excel": ".xlsx"})
        if path:
            self.write_excel(path)

    def write_excel(self, path: Path) -> bool:
        s = self.session
        return self._write(path, lambda: xlsx.write(s.project, s.results, self._source, path), tr("Výpočet uložen: {name}", name=path.name))

    def _write(self, path: Path, run: Callable[[], None], done: str) -> bool:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            run()
        except OSError as e:
            QApplication.restoreOverrideCursor()
            self._complain(tr("Soubor {name} nejde uložit.", name=path.name), str(e))
            return False
        QApplication.restoreOverrideCursor()
        self.show_message(done)
        return True

    def print_dialog(self) -> None:
        if not self._ready() or not self.act_report.isEnabled():
            return
        printer = report.make_printer()
        if QPrintDialog(printer, self).exec():
            report.document(self._report()).print_(printer)

    # ── ostatní ─────────────────────────────────────────────────────────────

    def show_materials(self) -> None:
        MaterialDialog(None, parent=self, browse=True).exec()

    def show_manual(self) -> None:
        """Manuál vedle okna programu; znovu otevřený jen vystoupí dopředu."""
        if self._manual is None or not self._manual.isVisible():
            self._manual = ManualWindow(self)
            self._manual.show()
        self._manual.raise_()
        self._manual.activateWindow()

    def about(self) -> None:
        text = f"<b>STABILIZER {__version__}</b><p>" + tr("Stabilita tenkostěnných kovových dílů.") + "</p><p>" + tr(
            "Výsledky před použitím ověřte nezávislým výpočtem.") + "</p><p>" + tr(
            "Program je ve vývoji. Napište nám, co v něm nesedí nebo chybí:") + (
            ' <a href="https://github.com/mrSpringpeace/STABILIZER/issues">GitHub</a>, <a href="https://discord.gg/qHYEwrkfWm">Discord</a></p>')
        licenses = EXAMPLE_DIR.parent / "THIRD_PARTY_LICENSES.txt"
        if licenses.exists():
            text += f'<p><a href="{licenses.as_uri()}">{tr("Licence použitých knihoven")}</a></p>'
        QMessageBox.about(self, "STABILIZER", text)

    def dragEnterEvent(self, e) -> None:
        urls = e.mimeData().urls()
        if len(urls) == 1 and Path(urls[0].toLocalFile()).suffix.lower() == ".stab":
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        path = Path(e.mimeData().urls()[0].toLocalFile())
        QTimer.singleShot(0, self, lambda: self.open_path(path))     # dialog nesmí blokovat Průzkumníka

    def _remember_layout(self) -> None:
        self.settings.set_raw("geometry", self.saveGeometry())
        self.settings.set_raw("split", self.split.saveState())

    def closeEvent(self, e: QCloseEvent) -> None:
        if not self.may_discard():
            e.ignore()
            return
        self._remember_layout()
        e.accept()
