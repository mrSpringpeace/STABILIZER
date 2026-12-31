"""Manuál, hlášení neočekávané chyby, licence a kontrola sestaveného programu."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

from stabilizer import __version__
from stabilizer.gui import crash
from stabilizer.gui.manual import FOLDER, ManualWindow, manual_file
from stabilizer.i18n import set_language
from stabilizer.i18n_en import EN

ROOT = Path(__file__).parent.parent
LANGUAGES = pytest.mark.parametrize("lang", ["cs", "en"])


def text(lang):
    return manual_file(lang).read_text(encoding="utf-8")


def outline_of(lang):
    """Nadpisy, tabulky, odrážky a obrázky v pořadí, bez textu."""
    rows = []
    for line in text(lang).splitlines():
        found = re.match(r"(#+ |\| |- |\d\. |!\[|```)", line)
        if found:
            rows.append(found[1] if found[1] != "| " else f"| {line.count(' | ')}")
    return rows


def test_both_languages_have_the_same_structure():
    assert outline_of("cs") == outline_of("en")


@LANGUAGES
def test_pictures_exist(lang):
    pictures = re.findall(r"!\[.+?\]\((.+?)\)", text(lang))
    assert len(pictures) == 2 and all((FOLDER / lang / p).is_file() for p in pictures)


def test_menu_items_are_called_the_same():
    """Příkazy „*Nabídka → Položka*“ v manuálu odpovídají textům programu."""
    names = {k.rstrip("…"): v.rstrip("…") for k, v in EN.items()}
    czech, english = ([m.split(" → ") for m in re.findall(r"\*([^*]+? → [^*]+?)\*", " ".join(text(x).split()))]
                      for x in ("cs", "en"))
    assert len(czech) >= 2
    for (menu, item), (menu_en, item_en) in zip(czech, english, strict=True):
        assert (names[menu], names[item]) == (menu_en, item_en)


@LANGUAGES
def test_window_shows_contents_and_searches(app, lang):
    set_language(lang)
    w = ManualWindow()
    w.show()
    assert w.contents.count() == text(lang).count("\n## ")
    w.contents.setCurrentRow(5)
    title = w.contents.item(5).text()
    assert w.text.textCursor().block().text() == title and w.text.verticalScrollBar().value() > 0
    w.search.setText("MMPDS")
    assert w.find_next() and w.text.textCursor().selectedText() == "MMPDS"
    assert w.find_next()                         # za koncem hledá znovu od začátku
    w.search.setText("xyzzy")
    assert not w.find_next() and w.search.property("invalid")
    assert not w.grab().isNull()
    w.close()


# ── neočekávaná chyba ───────────────────────────────────────────────────────

def test_crash_is_logged_and_shown_once(app, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("STABILIZER_CONFIG", str(tmp_path / "config"))
    shown = []
    report = crash.CrashReport()
    monkeypatch.setattr(report, "show", lambda details, logged: shown.append((details, logged)))

    def fail():
        raise ZeroDivisionError("boom")
    for _ in range(3):
        try:
            fail()
        except ZeroDivisionError:
            report(*sys.exc_info())
    for _ in range(5):
        app.processEvents()
    assert len(shown) == 1 and shown[0][1] and "boom" in shown[0][0] and __version__ in shown[0][0]
    assert crash.log_file().read_text(encoding="utf-8").count("Traceback") == 1
    assert "boom" in capsys.readouterr().err


def test_log_does_not_grow_forever(app, tmp_path, monkeypatch):
    monkeypatch.setenv("STABILIZER_CONFIG", str(tmp_path))
    monkeypatch.setattr(crash, "BIGGEST", 100)
    for _ in range(9):
        assert crash.write_log("x" * 60)
    assert crash.log_file().stat().st_size < 200
    monkeypatch.setenv("STABILIZER_CONFIG", str(tmp_path / "errors.log"))     # složka nejde založit
    assert not crash.write_log("x")


# ── sestavení ───────────────────────────────────────────────────────────────

def test_licenses_match_the_released_versions():
    locked = dict(line.split("==") for line in (ROOT / "requirements-lock.txt").read_text().splitlines()
                  if "==" in line)
    head = (ROOT / "THIRD_PARTY_LICENSES.txt").read_text(encoding="utf-8").partition("LIBRARIES UNDER")[0]
    rows = {"PySide6_Essentials": "PySide6", "numpy": "NumPy", "scipy": "SciPy", "python-docx": "python-docx", "lxml": "lxml",
            "typing_extensions": "typing_ext",
            "pyinstaller": "PyInstaller"}
    for name, start in rows.items():
        row = next(line for line in head.splitlines() if line.startswith(start))
        assert locked[name] in row, row


def test_program_checks_itself(tmp_path):
    """Totéž, čím se ověřuje hotové EXE: příklady, okno, manuál, materiály a protokoly."""
    report = tmp_path / "zpráva.txt"
    command = [sys.executable, str(ROOT / "main.py"), "--check", str(report)]
    done = subprocess.run(command, timeout=120, check=False)
    lines = report.read_text(encoding="utf-8").splitlines()
    assert done.returncode == 0 and len([x for x in lines if x.startswith("ok ")]) == 7, "\n".join(lines)
