"""Výpočtový list vybrané kontroly: popis, vzorec, dosazení, výsledek a zdroj."""
from __future__ import annotations

from html import escape

from PySide6.QtWidgets import QTextBrowser

from ..calc import expr
from ..calc.result import Check
from ..calc.sheet import Step
from ..i18n import say, tr
from ..labels import state_text

HEAD = ("Krok", "Výpočet", "Výsledek", "Zdroj")
WIDTHS = (25, 37, 15, 23)                      # sloupce v procentech, aby dlouhý vzorec tabulku neroztáhl


def source_texts() -> list[str]:
    return list(HEAD)


def value_text(step: Step) -> str:
    return f"{expr.number(step.value)}\u00a0{step.unit}".strip()


def formula_html(step: Step) -> str:
    """Symbol, vzorec a dosazení pod sebou."""
    if not step.formula:
        return expr.symbol(step.name, True)
    formula, numbers = step.symbolic(True), step.substituted(True)
    first = f"{expr.symbol(step.name, True)} = {formula}"
    return first if not numbers or numbers == step.symbolic(True) else f"{first}<br>= {numbers}"


def rows(check: Check) -> list[tuple[str, str, str, str] | str]:
    """Řádky listu v HTML; samotný text je nadpis (začíná #) nebo poznámka."""
    out: list[tuple[str, str, str, str] | str] = []
    for s in check.sheet.steps:
        if s.kind in ("head", "note"):
            out.append(("#" if s.kind == "head" else "") + escape(say(s.text)))
        else:
            out.append((escape(say(s.text)), formula_html(s), escape(value_text(s)), escape(say(s.source))))
    return out


def sheet_html(check: Check, colors: dict) -> str:
    c = colors
    line = f"border-bottom: 1px solid {c['border']};"
    out = [f"<h3>{escape(say(check.title))}: {escape(state_text(check.state))}</h3>"]
    if check.reason:
        out.append(f'<p style="color: {c["attn_fg"]};">{escape(say(check.reason))}</p>')
    if check.sheet.steps:
        head = "".join(f'<th align="left" width="{w}%" style="{line}">{escape(tr(h))}</th>' for h, w in zip(HEAD, WIDTHS, strict=True))
        out.append(f'<table width="100%" cellspacing="0" cellpadding="5"><tr>{head}</tr>')
        for row in rows(check):
            if isinstance(row, str):
                body = f"<b>{row[1:]}</b>" if row.startswith("#") else f"<i>{row}</i>"
                out.append(f'<tr><td colspan="4" style="padding-top: 10px;">{body}</td></tr>')
            else:
                text, formula, value, source = row
                out.append(f'<tr><td style="{line}">{text}</td><td style="{line}">{formula}</td>'
                           f'<td style="{line}" ><b>{value}</b></td><td style="{line} color: {c["muted"]};">{source}</td></tr>')
        out.append("</table>")
    return "".join(out)


class SheetView(QTextBrowser):
    def __init__(self, session, colors: dict):
        super().__init__()
        self.session, self.colors = session, colors
        self.document().setDocumentMargin(14)
        session.changed.connect(self.refresh)
        session.picked.connect(self.refresh)
        self._shown = ""
        self.refresh()

    def refresh(self) -> None:
        check = self.session.check
        html = sheet_html(check, self.colors) if check else ""
        if html != self._shown:
            self._shown = html
            at = self.verticalScrollBar().value()
            self.setHtml(html)
            self.verticalScrollBar().setValue(at)
