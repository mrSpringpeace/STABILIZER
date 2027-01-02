"""Protokol. Obsah se skládá z bloků, ze kterých se udělá HTML, PDF, tisk nebo Word."""
from __future__ import annotations

import base64
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from html import escape, unescape
from io import BytesIO
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QTextDocument
from PySide6.QtPrintSupport import QPrinter

from .. import __version__
from ..calc.result import CaseResult, Check, PartResult, worst_cases
from ..i18n import say, tr
from ..labels import ASSUMED, EDGES, FORMS, HOLES, ONSETS, RIVETS, SECTIONS, TRACKS, rf_text, state_text
from ..model.project import ENDS, OPENINGS, Part, Project
from . import theme
from .canvas import font
from .drawing import paint_drawing
from .results_panel import verdict
from .sheet_view import rows as sheet_rows

WIDTH = 624           # šířka textu na stránce [px při 96 dpi]
FINE = 3              # obrázky v trojnásobném rozlišení
SOURCES = (
    "Boulení rovných desek: Ritzova metoda, kontrola vzorci z NACA TN 3781 (Gerard a Becker).",
    "Vyztužené panely: Niu, kap. 14; G. Gerard, Handbook of Structural Stability, Part V, NACA TN 3785.",
    "Zakřivené desky: lineární teorie s redukcí podle NASA SP-8007 a NACA TN 3783. Boulení mezi nýty: Niu, kap. 14.3.",
    "Plasticita, plátování a interakce: Niu, Airframe Stress Analysis and Sizing, kap. 11.",
    "Crippling: Niu, kap. 10.7, kontrola podle Gerarda, NACA TN 3784. Vzpěr: klasické řešení ohybu se zkrutem, Johnson-Euler podle "
    "Niua, kap. 10.8. Boulení celého průřezu: metoda konečných pásů.",
    "Stojiny s otvory: boulení metodou konečných prvků, únosnost s lemem podle Niua, kap. 13.2, s prolisem podle NACA WR L-402.",
    "Diagonální tah po vyboulení smykem: Kuhn, Peterson, Levin, NACA TN 2661; Niu, kap. 12.4 a 12.5.",
    "Pevnosti a exponenty n z knihovny: MIL-HDBK-5J (2003), zrušená a nahrazená MMPDS. Pro průkaz použijte platné hodnoty.")


class Rich(str):
    """Text buňky, který už je HTML se značkami i, sub, sup a br."""


@dataclass
class Snapshot:
    """Totéž, co okna čtou ze ``Session``, ale nezávislé na otevřeném okně."""
    project: Project
    part: Part
    result: PartResult
    case: int
    check: Check | None

    @property
    def case_result(self) -> CaseResult:
        return self.result.cases[self.case]


@dataclass
class Table:
    head: tuple[str, ...]
    rows: list[tuple[str, ...]]
    left: int = 1                     # kolik prvních sloupců je zarovnaných vlevo
    marks: dict[int, str] = field(default_factory=dict)      # řádek → "bad" | "open"
    widths: tuple[int, ...] = ()      # šířky sloupců v procentech


@dataclass
class Pictures:
    items: list[QImage]


Block = tuple[str, str] | Table | Pictures


def picture(width: int, height: int, paint: Callable[[QPainter, QRectF], None], title: str = "") -> QImage:
    image = QImage(width * FINE, height * FINE, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    p = QPainter(image)
    p.scale(FINE, FINE)
    top = 18 if title else 0
    paint(p, QRectF(0, top, width, height - top))
    if title:
        p.setFont(font(11, True))
        p.setPen(QColor("#222"))
        p.drawText(QRectF(0, 0, width, top), Qt.AlignmentFlag.AlignCenter, title)
    p.end()
    return image


def input_rows(part: Part) -> list[tuple[str, str]]:
    """Rozměry a okraje dílu do tabulky."""
    rows = []
    if part.KIND == "plate":
        rows = [("a × b × t [mm]", f"{part.a:g} × {part.b:g} × {part.t:g}"),
                (tr("Okraje levý, pravý, dolní, horní"), ", ".join(tr(EDGES[e]) for e in part.edges))]
        for name, used, twist, polar in ((tr("Výztuhy ve směru x: J, Ip [mm⁴]"), "E" in part.edges[2:], part.jx, part.ix),
                                         (tr("Výztuhy ve směru y: J, Ip [mm⁴]"), "E" in part.edges[:2], part.jy, part.iy)):
            if used:
                rows.append((name, f"{twist:g}, {polar:g}"))
        if "E" in part.edges:
            rows.append((tr("Za výztuhou pokračuje další pole"), tr("ano") if part.shared else tr("ne")))
        if part.radius:
            rows.append((tr("Poloměr zakřivení [mm]"), f"{part.radius:g}"))
        if part.rivets:
            rows.append((tr("Nýty v okrajích, rozteč [mm]"), f"{tr(RIVETS[part.rivets])}, {part.pitch:g}"))
    if part.KIND in ("profile", "panel", "girder"):
        s = part.section
        rows = [(tr("Průřez"), tr(SECTIONS[part.shape]))]
        if part.shape != "own":
            sizes = [("h", part.h), ("b1", part.b1), ("b2", part.b2), ("c1", part.c1), ("c2", part.c2), ("tw", part.tw), ("t1", part.t1),
                     ("t2", part.t2)]
            rows.append((tr("Vnější rozměry [mm]"), ", ".join(f"{name} = {v:g}" for name, v in sizes if v)))
        walls = ", ".join(f"{i + 1}: {s.width(i):.4g} × {w[2]:g}" for i, w in enumerate(s.walls))
        rows += [(tr("Stěny (střednice × tloušťka) [mm]"), walls),
                 ("A [mm²] / Iy / Iz [mm⁴]", f"{s.area:.5g} / {s.iy:.5g} / {s.iz:.5g}"), (tr("Délka [mm]"), f"{part.length:g}")]
    if part.KIND == "profile":
        rows.append((tr("Součinitele uložení c: ohyb k y, k z, zkrut"), f"{part.cy:g} / {part.cz:g} / {part.ct:g}"))
        if part.bow:
            rows.append((tr("Prohnutí [mm]"), f"{part.bow:g}"))
    if part.KIND == "panel":
        rows += [(tr("Potah t, rozteč výztuh b [mm]"), f"{part.t:g}, {part.b:g}"),
                 (tr("Uložení konců c"), f"{part.c:g}"),
                 (tr("Uložení pro ohyb tlakem: uprostřed / nad žebrem"), f"{part.cm:g} / {part.cs:g}"),
                 (tr("Nýty: hlava, rozteč × průměr [mm]"), f"{tr(RIVETS[part.rivets])}, {part.pitch:g} × {part.d:g}")]
        if part.radius:
            rows += [(tr("Poloměr zakřivení [mm]"), f"{part.radius:g}"),
                     (tr("Přepážky"), tr("plovoucí, jen na výztuhách") if part.floating else tr("přinýtované k potahu"))]
        if part.rib:
            rows.append((tr("Plocha přepážky [mm²]") if part.radius else tr("Plocha pásnice žebra [mm²]"), f"{part.rib:g}"))
        if part.radius and part.hoop:
            rows.append((tr("Poloměr setrvačnosti přepážky s potahem [mm]"), f"{part.hoop:g}"))
    if part.KIND == "girder":
        both = {True: tr("z obou stran"), False: tr("z jedné strany")}
        rows += [(tr("Stojina t, výška he, výška pole hc, mezi nýty hR [mm]"),
                  f"{part.t:g}, {part.depth:g}, {part.clear:g}, {part.gauge or part.depth:g}"),
                 (tr("Výztuhy: rozmístění, rozteč b [mm]"), f"{both[part.double]}, {part.b:g}"),
                 (tr("Otvor uprostřed pole [mm]"), say(OPENINGS[part.hole]) + (f", ⌀{part.d:g}" if part.hole else "")),
                 (tr("Pásnice: AF [mm²], IT + IC [mm⁴], tF [mm]"), f"{part.cap:g}, {part.stiff:g}, {part.tf:g} ({both[part.twin]})"),
                 (tr("Konec stojiny"), say(ENDS[part.end])),
                 (tr("Nýty výztuhy: hlava, rozteč [mm]"), f"{tr(RIVETS[part.rivets])}, {part.pitch:g}")]
        rows += [(name, f"{v:g}") for name, v in ((tr("Únosnost nýtu ve střihu [N]"), part.cut * part.double),
                                                  (tr("Únosnost nýtů na konci výztuhy [N]"), part.joint),
                                                  (tr("Únosnost nýtů stojiny v pásnici [N/mm]"), part.seam)) if v]
        if part.hole == "ring":
            rows.append((tr("Prstenec: šířka, tloušťka [mm], únosnost nýtů [N]"), f"{part.ring:g}, {part.ring_t:g}, {part.hold:g}"))
        if part.crush:
            rows.append((tr("Pásnice: crippling [MPa], průřezový modul [mm³]"), f"{part.crush:g}, {part.modulus:g}"))
        if part.end == "bay":
            rows.append((tr("Krajní pole: šířka, tloušťka, výška dílčího pole [mm]"),
                         f"{part.bay:g}, {part.bay_t:g}, {part.bay_h or part.clear:g}"))
        if part.end in ("bay", "post"):
            rows.append((tr("Krajní výztuha: plocha [mm²], I kolmo ke stojině [mm⁴], crippling [MPa]"),
                         f"{part.post:g}, {part.post_out:g}, {part.post_crush:g}"))
        if part.end == "post":
            rows.append((tr("Krajní výztuha v rovině stojiny: I [mm⁴], W [mm³]"), f"{part.post_in:g}, {part.post_w:g}"))
    if part.KIND in ("panel", "girder"):
        if part.offset:
            rows.append((tr("Řada nýtů od stojiny [mm]"), f"{part.offset:g}"))
        if part.pull:
            rows.append((tr("Únosnost nýtu v tahu [N]"), f"{part.pull:g}"))
    if part.KIND == "web":
        width, height, radius = part.opening
        size = f"{width:g} × {height:g}, r = {radius:g}" if part.hole in ("slot", "rect") else f"⌀{width:g}"
        rows = [("h × t [mm]", f"{part.h:g} × {part.t:g}"), (tr("Otvor [mm]"), f"{tr(HOLES[part.hole])}, {size}"),
                (tr("Rozteč otvorů [mm]") if part.row or part.formed else tr("Délka pole s jedním otvorem [mm]"), f"{part.b:g}")]
        if not part.formed:
            rows.append((tr("Okraje stojiny"), tr(EDGES[part.edge])))
    return rows


def build(project: Project, results: list[PartResult], name: str) -> list[Block]:
    colors = theme.tokens("light")
    out: list[Block] = [("h1", project.title or tr("Posouzení stability"))]
    out.append(("p", f"STABILIZER {__version__} · {date.today():%d.%m.%Y} · {name}"))
    rows, marks = [], {}
    for i, (part, result) in enumerate(zip(project.parts, results, strict=True)):
        worst = result.governing
        rows.append((part.name, say(part.TITLE), rf_text(worst[1].rf if worst else None),
                     f"{say(worst[1].title)} ({result.cases[worst[0]].name})" if worst else "–", state_text(result.state)))
        if result.state != "ok":
            marks[i] = "bad" if result.state == "bad" else "open"
    out.append(Table((tr("Díl"), tr("Druh"), tr("Min. RF"), tr("Rozhoduje"), tr("Posouzení")), rows, 2, marks))
    out.append(Table((tr("Pravidla posouzení"), ""), [
        (tr("Zadaná zatížení jsou"), tr("početní (ultimate)") if project.ultimate else tr("provozní (limit)")),
        (tr("Početní / provozní zatížení"), f"{project.safety:g}"), (tr("Požadované RF"), f"{project.required:g}")]))
    out.append(("p", tr("RF je číslo, kterým se vynásobí celé zatížení, aby nastal mezní stav.")))
    if any(p.KIND == "plate" and any(sum(c.loads[4:]) for c in p.cases) for p in project.parts):
        out.append(("p", tr("U desky s přetlakem je přetlak v boulení a mezi nýty stálý, na úrovni zatížení, při kterém se posuzuje. "
                            "RF tam násobí jen ostatní zatížení.")))
    for part, result in zip(project.parts, results, strict=True):
        out += _part(project, part, result, colors)
    out.append(("h2", tr("Podklady")))
    out += [("li", tr(s)) for s in SOURCES]
    out.append(("p", tr("Výsledky před použitím ověřte nezávislým výpočtem.")))
    return out


def _part(project: Project, part: Part, result: PartResult, colors: dict) -> list[Block]:
    out: list[Block] = [("page", part.name)]
    state, text = verdict(result)
    out.append((state, text))
    worst = result.governing
    at, check = worst if worst else (0, None)
    drawn = [c for c in result.cases[at].checks if c.picture is not None]
    pictured = check if not drawn or check in drawn else drawn[0]
    now = Snapshot(project, part, result, at, pictured)
    out.append(Pictures([picture(WIDTH, 360, lambda p, area: paint_drawing(p, area, now, colors, 11))]))
    if pictured and pictured.picture is not None:
        out.append(("p", tr("Na obrázku: {check}, {case}, RF {rf}.", check=say(pictured.title), case=result.cases[at].name,
                            rf=rf_text(pictured.rf))))
    materials = [(part.material, "")]
    if part.KIND == "panel":
        materials = [(part.material, f" ({tr('výztuha')})"), (part.skin, f" ({tr('potah')})")]
    if part.KIND == "girder":
        materials = [(part.material, f" ({tr('výztuha')})"), (part.skin, f" ({tr('stojina')})")]
        if part.crush:
            materials.append((part.chord, f" ({tr('pásnice')})"))
    onset = tr(ONSETS[part.onset]) + (f" ({part.percent:g} %)" if part.onset == "percent" else "")
    out.append(Table((tr("Zadání"), ""), [
        *input_rows(part), *(row for m, of in materials for row in (
            (tr("Materiál") + of, f"{m.title} ({tr(FORMS[m.form])})"),
            ("E / Ftu / Fty / Fcy / Fsu [MPa]", f"{m.e:.0f} / {m.ftu:.0f} / {m.fty:.0f} / {m.fcy:.0f} / {m.fsu:.0f}"),
            (tr("Zdroj hodnot"), m.source))), (tr("Nesmí se boulit do"), onset), (tr("Důvod"), part.reason or "–")]))
    heads = [f"{s} [{u}]" for s, u in part.columns()]
    rows, marks = [], {}
    for i, (case, found) in enumerate(zip(part.cases, result.cases, strict=True)):
        rows.append((case.name, *(f"{v:g}" for v in case.loads[:len(heads)]), rf_text(found.governing.rf if found.governing else None)))
        if found.state != "ok":
            marks[i] = "bad" if found.state == "bad" else "open"
    out.append(Table((tr("Stav"), *heads, tr("Min. RF")), rows, 1, marks))
    rows, marks = [], {}
    for case in result.cases:
        for c in case.checks:
            if c.state != "ok":
                marks[len(rows)] = "bad" if c.state == "bad" else "open"
            rows.append((case.name, tr(TRACKS[c.track]), say(c.title), state_text(c.state), rf_text(c.rf)))
    out.append(Table((tr("Stav"), tr("Mezní stav"), tr("Kontrola"), tr("Posouzení"), "RF"), rows, 4, marks))
    for text in dict.fromkeys([*result.told(), *map(say, result.notes)]):
        out.append(("li", text))
    out.append(("h2", tr("Co výpočet předpokládá")))
    out += [("li", say(n)) for n in (*ASSUMED[part.KIND], *ASSUMED[""])]
    for i, c in worst_cases(result):
        if not c.sheet.steps:
            continue
        out.append(("h2", tr("Výpočtový list: {check}, {case}", check=say(c.title), case=result.cases[i].name)))
        table: list[tuple[str, ...]] = []
        for row in sheet_rows(c):
            if isinstance(row, str):
                table.append((Rich(f"<b>{row[1:]}</b>" if row.startswith("#") else f"<i>{row}</i>"), "", "", ""))
            else:
                table.append(tuple(map(Rich, row)))
        out.append(Table((tr("Krok"), tr("Výpočet"), tr("Výsledek"), tr("Zdroj")), table, 4, widths=(24, 39, 13, 24)))
    return out


# ── výstupy ─────────────────────────────────────────────────────────────────

STYLE = """body { font-family: 'Segoe UI', sans-serif; font-size: 9pt; color: #1d232a; }
h1 { font-size: 16pt; margin-bottom: 2px; } h2 { font-size: 12pt; margin-top: 18px; margin-bottom: 6px; }
td, th { padding: 3px 7px; } th { background-color: #e8edf3; }
.ok { color: #14683a; font-size: 11pt; } .bad { color: #b3261e; font-size: 11pt; } .open { color: #8a5a00; font-size: 11pt; }"""
MARK = {"bad": "#fbe3e1", "open": "#fdf1d6"}


def _rich(text: str) -> str:
    return text if isinstance(text, Rich) else escape(text)


def _runs(text: str) -> list[tuple[str, frozenset[str]]]:
    """Kousky textu se značkami, které na ně platí."""
    if not isinstance(text, Rich):
        return [(text, frozenset())]
    out, on = [], set[str]()
    for piece in re.split(r"(</?\w+>)", text):
        if piece == "<br>":
            out.append(("\n", frozenset(on)))
        elif re.fullmatch(r"</?\w+>", piece):
            (on.discard if piece[1] == "/" else on.add)(piece.strip("</>"))
        elif piece:
            out.append((unescape(piece), frozenset(on)))
    return out


def _png(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def to_html(blocks: list[Block], store: Callable[[QImage], str], page: bool = True) -> str:
    """``store`` vrátí adresu obrázku; ``page`` přidá šířku stránky pro prohlížeč."""
    out, listing = [], False
    for block in blocks:
        is_item = isinstance(block, tuple) and block[0] == "li"
        if is_item != listing:
            out.append("<ul>" if is_item else "</ul>")
            listing = is_item
        if isinstance(block, Table):
            wide = [f' width="{w}%"' for w in block.widths] or [""] * len(block.head)
            head = "".join(f'<th align="{"left" if i < block.left else "right"}"{wide[i]}>{_rich(h)}</th>'
                           for i, h in enumerate(block.head))
            out.append(f'<table border="0" cellspacing="0" style="border-collapse: collapse; margin-top: 8px;" '
                       f'width="100%"><thead><tr>{head}</tr></thead>')
            for i, row in enumerate(block.rows):
                shade = MARK[block.marks[i]] if i in block.marks else "#f4f6f9" if i % 2 else ""
                color = f' bgcolor="{shade}"' if shade else ""
                cells = "".join(f'<td align="{"left" if n < block.left else "right"}">{_rich(c)}</td>' for n, c in enumerate(row))
                out.append(f"<tr{color}>{cells}</tr>")
            out.append("</table>")
        elif isinstance(block, Pictures):
            tags = [f'<img src="{store(i)}" width="{i.width() // FINE}" height="{i.height() // FINE}">' for i in block.items]
            across = 1 if block.items and block.items[0].width() // FINE > WIDTH // 2 else 2
            out += [f"<p>{' '.join(tags[i:i + across])}</p>" for i in range(0, len(tags), across)]
        else:
            kind, text = block
            if kind == "page":                       # nadpis na nové stránce, aby nezůstal bez grafů
                out.append(f'<h2 style="page-break-before: always;">{_rich(text)}</h2>')
                continue
            tag = kind if kind in ("h1", "h2", "p", "li") else "p"
            css = f' class="{kind}"' if tag == "p" and kind != "p" else ""
            body = f"<b>{_rich(text)}</b>" if css else _rich(text)
            out.append(f"<{tag}{css}>{body}</{tag}>")
    if listing:
        out.append("</ul>")
    limit = f" body {{ max-width: {WIDTH + 60}px; margin: 24px auto; }}" if page else ""
    return f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{STYLE}{limit}</style></head><body>{"".join(out)}</body></html>'


def document(blocks: list[Block]) -> QTextDocument:
    doc = QTextDocument()
    doc.setDefaultFont(QFont("Segoe UI", 9))

    def store(image: QImage) -> str:
        name = f"image{image.cacheKey()}"
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), image)
        return name
    doc.setHtml(to_html(blocks, store, page=False))
    return doc


def make_printer() -> QPrinter:
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0)))
    printer.setCreator(f"STABILIZER {__version__}")
    return printer


def _write_pdf(blocks: list[Block], path: Path) -> None:
    printer = make_printer()
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(path))
    printer.setDocName(next((b[1] for b in blocks if isinstance(b, tuple) and b[0] == "h1"), "STABILIZER"))
    document(blocks).print_(printer)
    if not path.exists() or not path.stat().st_size:
        raise OSError(tr("PDF se nepodařilo zapsat."))


def _write_html(blocks: list[Block], path: Path) -> None:
    path.write_text(to_html(blocks, lambda i: "data:image/png;base64," + base64.b64encode(_png(i)).decode()), encoding="utf-8")


def _write_docx(blocks: list[Block], path: Path) -> None:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(20)
    section.top_margin = section.bottom_margin = Mm(18)
    doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Segoe UI", Pt(9)
    doc.styles["Normal"].paragraph_format.space_after = Pt(4)

    def shade(cell, color: str) -> None:
        fill = OxmlElement("w:shd")
        fill.set(qn("w:val"), "clear")
        fill.set(qn("w:fill"), color.lstrip("#"))
        cell._tc.get_or_add_tcPr().append(fill)

    def write(cell, text: str, right: bool, bold: bool = False) -> None:
        par = cell.paragraphs[0]
        par.paragraph_format.space_after = Pt(0)
        par.alignment = WD_ALIGN_PARAGRAPH.RIGHT if right else WD_ALIGN_PARAGRAPH.LEFT
        for piece, tags in _runs(text):
            run = par.add_run(piece)
            run.bold, run.italic, run.font.size = bold or "b" in tags, "i" in tags, Pt(8)
            if tags & {"sub", "sup"}:                # druhé nastavení by to první zrušilo
                setattr(run.font, "subscript" if "sub" in tags else "superscript", True)
    for block in blocks:
        if isinstance(block, Table):
            table = doc.add_table(1 + len(block.rows), len(block.head), style="Table Grid")
            repeat = OxmlElement("w:tblHeader")
            repeat.set(qn("w:val"), "true")
            table.rows[0]._tr.get_or_add_trPr().append(repeat)
            for r, row in enumerate([block.head, *block.rows]):
                for c, (cell, text) in enumerate(zip(table.rows[r].cells, row, strict=True)):
                    write(cell, text, c >= block.left, r == 0)
                    if r == 0 or r - 1 in block.marks:
                        shade(cell, "#e8edf3" if r == 0 else MARK[block.marks[r - 1]])
            doc.add_paragraph().paragraph_format.space_after = Pt(2)
        elif isinstance(block, Pictures):
            par = doc.add_paragraph()
            for image in block.items:
                par.add_run().add_picture(BytesIO(_png(image)), width=Mm(image.width() / FINE / WIDTH * 168))
        else:
            kind, text = block
            if kind in ("h1", "h2", "page"):
                head = doc.add_heading(level=1 if kind == "h1" else 2)
                run = head.add_run(text)
                run.font.name, run.font.color.rgb = "Segoe UI", RGBColor(0x1D, 0x23, 0x2A)
            elif kind == "li":
                doc.add_paragraph(text, style="List Bullet")
            else:
                run = doc.add_paragraph().add_run(text)
                if kind != "p":
                    run.bold, run.font.size = True, Pt(11)
                    run.font.color.rgb = RGBColor.from_string({"ok": "14683A", "bad": "B3261E", "open": "8A5A00"}[kind])
    doc.core_properties.author, doc.core_properties.comments = "", f"STABILIZER {__version__}"
    doc.save(str(path))


WRITERS = {".pdf": _write_pdf, ".html": _write_html, ".docx": _write_docx}


def write(blocks: list[Block], path: Path) -> None:
    """Zapíše vedle a přejmenuje, takže nedopsaný protokol nepřepíše starší."""
    draft = path.with_name(f"{path.stem}.tmp{path.suffix}")
    try:
        WRITERS[path.suffix.lower()](blocks, draft)
        os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)
