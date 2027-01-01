"""Výpočet do Excelu: co ve výpočtovém listu má vzorec, je živý vzorec, ostatní je označená hodnota z programu."""
from __future__ import annotations

import math
import os
import re
from datetime import date
from pathlib import Path

import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

from .. import __version__
from ..calc import expr
from ..calc.result import Check, PartResult, worst_cases
from ..calc.sheet import Step
from ..i18n import say, tr
from ..labels import TRACKS, state_text
from ..model.project import Part, Project

WIDTHS = (46, 11, 14, 10, 13, 46, 38, 20)
HEAD = ("Krok", "Značka", "Hodnota", "Jednotka", "Původ", "Vzorec", "Zdroj", "Hodnota z programu")
VALUE, ORIGIN, KEPT = 2, 4, 7                  # sloupce živé hodnoty, původu a hodnoty z programu
TOP = 7                                        # řádek záhlaví tabulky, od nuly
GIVEN, LIVE, FIXED = "zadáno", "vzorec", "z programu"
SAME = "Hodnoty odpovídají výpočtu programu."
CHANGED = ("Zadání se liší od programu. Přepočítaly se jen vzorce. Hodnoty označené „z programu“ i volba vzorců platí pro původní zadání, "
           "výsledek proto neplatí jako posudek.")


def source_texts() -> list[str]:
    return [*HEAD, GIVEN, LIVE, FIXED, SAME, CHANGED]


def sheet_name(number: str, title: str) -> str:
    """Název listu bez znaků, které Excel nedovolí, nejvýš 31 znaků."""
    return re.sub(r"[\[\]:*?/\\']", " ", f"{number} {title}")[:31].strip()


def digits(value: float) -> str:
    """Formát se čtyřmi platnými číslicemi."""
    if value == 0:
        return "0"
    size = math.floor(math.log10(abs(value)))
    return "0" + ("." + "0" * (3 - size) if size < 3 else "") if -4 <= size < 7 else "0.000E+00"


def live(step: Step, cells: dict[str, tuple[str, float]]) -> str | None:
    """Vzorec kroku s odkazy na buňky; None, když ho Excel spočítat nemůže."""
    if not step.formula or not all(map(math.isfinite, (step.value, *(v for _, v in step.values)))):
        return None
    refs = {}
    for name, value in step.values:                  # hodnota, která v listu není nebo tam mezitím dostala jiné číslo, se vypíše
        cell, kept = cells.get(name, ("", math.nan))
        refs[name] = cell if kept == value else f"({value!r})"
    return expr.excel(step.formula, refs)


class Book:
    def __init__(self, path: Path):
        self.book = xlsxwriter.Workbook(path, {"strings_to_formulas": False, "strings_to_urls": False, "strings_to_numbers": False})
        self.book.set_properties({"comments": f"STABILIZER {__version__}"})
        self.known: dict[tuple, object] = {}

    def style(self, **look: object):
        """Formát; stejný se nezakládá dvakrát."""
        key = tuple(sorted(look.items()))
        if key not in self.known:
            self.known[key] = self.book.add_format({"font_name": "Segoe UI", "font_size": 9, "valign": "top", **look})
        return self.known[key]

    def page(self, name: str, widths: tuple[int, ...]):
        page = self.book.add_worksheet(name)
        page.hide_gridlines(2)
        page.set_landscape()
        page.set_paper(9)
        page.fit_to_pages(1, 0)
        page.set_footer(f"&L&8STABILIZER {__version__}&R&8&P / &N")
        for i, width in enumerate(widths):
            page.set_column(i, i, width, self.style())
        return page

    def symbol(self, page, row: int, name: str) -> None:
        head, _, low = expr.symbol(name).partition("_")
        look, sub = self.style(italic=True), self.style(font_script=2)
        if low:
            page.write_rich_string(row, 1, look, head, sub, low, self.style())
        else:
            page.write_string(row, 1, head, look)

    def number(self, page, row: int, col: int, value: float, **look: object) -> None:
        if math.isfinite(value):
            page.write_number(row, col, value, self.style(num_format=digits(value), **look))
        else:
            page.write_string(row, col, "∞" if value > 0 else "–", self.style(align="right", **look))


def _check(book: Book, name: str, part: Part, case: str, check: Check) -> None:
    page, plain, wrap = book.page(name, WIDTHS), book.style(), book.style(text_wrap=True)
    page.write_string(0, 0, say(check.title), book.style(bold=True, font_size=14))
    page.write_string(1, 0, f"{part.name}, {case}", plain)
    page.write_string(2, 0, f"{tr('Posouzení')}: {state_text(check.state)}", book.style(bold=True))
    if check.rf is not None:
        page.write_string(3, 0, tr("RF podle programu"), plain)
        book.number(page, 3, VALUE, check.rf, bold=True)
    if check.reason or check.warnings:
        page.write_string(4, 0, " ".join(map(say, (check.reason,) if check.reason else check.warnings)), plain)
    for i, text in enumerate(HEAD):
        side = {"align": "right"} if i in (VALUE, KEPT) else {"align": "left", "indent": int(i == VALUE + 1)}
        page.write_string(TOP, i, tr(text), book.style(bold=True, bg_color="#E8EDF3", bottom=1, **side))
    page.freeze_panes(TOP + 1, 0)
    page.repeat_rows(TOP)
    cells: dict[str, tuple[str, float]] = {}
    row = TOP
    for step in check.sheet.steps:
        row += 1
        if step.kind in ("head", "note"):
            if step.kind == "head":
                page.write_string(row, 0, say(step.text), book.style(bold=True))
            else:                                    # sloučené buňky by si výšku řádku samy neurčily
                text = say(step.text)
                page.merge_range(row, 0, row, KEPT, "", book.style())
                page.write_string(row, 0, text, book.style(italic=True, text_wrap=True))
                page.set_row(row, 13.5 * math.ceil(len(text) / 170))
            continue
        page.write_string(row, 0, say(step.text), wrap)
        book.symbol(page, row, step.name)
        formula = live(step, cells)
        if formula:
            page.write_formula(row, VALUE, formula, book.style(num_format=digits(step.value), bold=True), step.value)
        else:
            given = step.kind == "given"
            book.number(page, row, VALUE, step.value, **({"font_color": "#1F4FBF"} if given else {"bg_color": "#FDF1D6"}))
        page.write_string(row, 3, step.unit, book.style(indent=1))
        page.write_string(row, ORIGIN, tr(LIVE if formula else GIVEN if step.kind == "given" else FIXED), plain)
        if step.formula:
            page.write_string(row, 5, step.symbolic(), wrap)
        page.write_string(row, 6, say(step.source), wrap)
        book.number(page, row, KEPT, step.value, font_color="#7A828C")
        cells[step.name] = xl_rowcol_to_cell(row, VALUE, True, True), step.value
    first, last = TOP + 1, max(row, TOP + 1)
    value, kept, origin = (f"{xl_rowcol_to_cell(first, c)}:{xl_rowcol_to_cell(last, c)}" for c in (VALUE, KEPT, ORIGIN))
    same, changed = (tr(t).replace('"', '""') for t in (SAME, CHANGED))
    note = book.style(bold=True)
    if check.sheet.steps:                            # text v Excelu smí mít ve vzorci nejvýš 255 znaků
        pieces = "&".join(f'"{changed[i:i + 200]}"' for i in range(0, len(changed), 200))
        page.write_formula(5, 0, f'=IF(SUMPRODUCT(({origin}<>"{tr(LIVE)}")*({value}<>{kept}))=0,"{same}",{pieces})', note, tr(SAME))
        page.conditional_format(5, 0, 5, 0, {"type": "formula", "criteria": f'=$A$6<>"{same}"',
                                             "format": book.book.add_format({"font_color": "#B3261E"})})


def write(project: Project, results: list[PartResult], name: str, path: Path) -> None:
    """Zapíše vedle a přejmenuje, takže nedopsaný sešit nepřepíše starší."""
    draft = path.with_name(f"{path.stem}.tmp{path.suffix}")
    try:
        _write(project, results, name, draft)
        os.replace(draft, path)
    except xlsxwriter.exceptions.FileCreateError as e:
        raise OSError(str(e)) from None
    finally:
        draft.unlink(missing_ok=True)


def _write(project: Project, results: list[PartResult], name: str, path: Path) -> None:
    book = Book(path)
    front, plain, bold = book.page(tr("Souhrn"), (34, 24, 20, 36, 22, 10, 34)), book.style(), book.style(bold=True)
    front.write_string(0, 0, project.title or tr("Posouzení stability"), book.style(bold=True, font_size=14))
    front.write_string(1, 0, f"STABILIZER {__version__} · {date.today():%d.%m.%Y} · {name}", plain)
    front.write_string(2, 0, tr("RF v tomto souhrnu jsou výsledky programu a v Excelu se nepřepočítávají."), plain)
    front.write_string(3, 0, tr("Výsledky před použitím ověřte nezávislým výpočtem."), plain)
    head = (tr("Díl"), tr("Stav"), tr("Mezní stav"), tr("Kontrola"), tr("Posouzení"), "RF", tr("Výpočtový list"))
    for i, text in enumerate(head):
        side = {"align": "right"} if i == 5 else {"align": "left", "indent": int(i == 6)}
        front.write_string(5, i, text, book.style(bold=True, bg_color="#E8EDF3", bottom=1, **side))
    front.freeze_panes(6, 0)
    row = 6
    color = {"ok": "#14683A", "bad": "#B3261E"}
    for p, (part, result) in enumerate(zip(project.parts, results, strict=True), 1):
        shown = {}
        for i, check in worst_cases(result):
            if check.sheet.steps:
                shown[i, check.key] = sheet_name(f"{p}.{len(shown) + 1}", say(check.title))
        for i, case in enumerate(result.cases):
            for check in case.checks:
                texts = part.name, case.name, tr(TRACKS[check.track]), say(check.title)
                for c, text in enumerate(texts):
                    front.write_string(row, c, text, plain)
                front.write_string(row, 4, state_text(check.state), book.style(font_color=color.get(check.state, "#8A5A00")))
                if check.rf is not None:
                    front.write_number(row, 5, math.floor(check.rf * 100 + 1e-9) / 100, book.style(num_format="0.00"))
                target = shown.get((i, check.key))
                if target:
                    front.write_url(row, 6, f"internal:'{target}'!A1", book.style(font_color="#1F4FBF", underline=1, indent=1), target)
                row += 1
        for (i, key), target in shown.items():
            case = result.cases[i]
            _check(book, target, part, case.name, next(c for c in case.checks if c.key == key))
    remarks = [f"{part.name}: {text}" for part, result in zip(project.parts, results, strict=True) for text in dict.fromkeys(
        [*result.told(), *map(say, result.notes)])]
    for text in remarks:
        row += 1
        front.write_string(row, 0, text, plain)
    front.write_string(row + 1, 0, tr("Každá kontrola má výpočtový list pro stav, kde vychází nejhůř."), plain)
    front.write_string(row + 2, 0, tr("Barvy v listech"), bold)
    front.write_string(row + 3, 0, tr("zadáno: jde přepsat"), book.style(font_color="#1F4FBF"))
    front.write_string(row + 4, 0, tr("vzorec: přepočítá se"), bold)
    front.write_string(row + 5, 0, tr("z programu: nepřepočítá se"), book.style(bg_color="#FDF1D6"))
    book.book.close()
