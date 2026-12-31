"""Každý text v okně, ve výpočtovém listu i v příkladech má anglický překlad se stejnými zástupkami."""
import ast
import re
from pathlib import Path

from stabilizer import i18n, labels
from stabilizer.gui import main_window, materials, report, sheet_view
from stabilizer.io import xlsx
from stabilizer.io.stabfile import load

ROOT = Path(i18n.__file__).parent


def texts():
    found = {*labels.source_texts(), *main_window.source_texts(), *materials.source_texts(), *report.SOURCES, *sheet_view.source_texts(),
             *xlsx.source_texts()}

    def take(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
        elif isinstance(node, ast.IfExp):
            take(node.body), take(node.orelse)
    for path in ROOT.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "FileError", "N_") and node.args:
                take(node.args[0])
    for path in main_window.EXAMPLE_DIR.glob("*.stab"):
        for part in load(path).parts:
            found |= {part.name, part.reason} | {c.name for c in part.cases if not re.fullmatch(r"Stav \d+", c.name)}
    return found - {""}


def test_every_text_is_translated():
    assert sorted(texts() - set(i18n.EN)) == []


def test_no_translation_is_left_over():
    assert sorted(set(i18n.EN) - texts()) == []


def test_placeholders_match():
    def names(text):
        return sorted(re.findall(r"{([^}]+)}", text))
    assert [k for k, v in i18n.EN.items() if names(k) != names(v)] == []
