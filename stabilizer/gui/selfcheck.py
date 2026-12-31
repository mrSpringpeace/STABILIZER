"""Kontrola sestaveného programu: ``STABILIZER.exe --check zpráva.txt``.

Projde místa, která se při sestavení nejsnáz rozbijí: data, manuál, příklady a protokoly.
"""
from __future__ import annotations

import os
import tempfile
import time
import traceback
from collections.abc import Callable
from pathlib import Path

from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import QApplication

from .. import __version__


def _steps() -> dict[str, Callable[[], str]]:
    from ..model.material import library
    from .main_window import EXAMPLE_DIR, EXAMPLES, MainWindow
    from .manual import FOLDER, ManualWindow
    from .materials import MaterialDialog
    window = MainWindow()
    session = window.session

    def examples() -> str:
        for name in EXAMPLES:
            session.history.mark_saved()
            assert window.open_example(EXAMPLE_DIR / name) and None not in session.results, name
        return f"{len(EXAMPLES)} files"

    def reference() -> str:
        session.history.mark_saved()
        window.open_example(EXAMPLE_DIR / "niu_plates.stab")
        rf = session.results[1].cases[0].checks[0].rf
        assert abs(rf - 1.386) < 0.02, rf         # Niu str. 463: 35 000 psi proti zadaným 25 263 psi
        return f"RF {rf:.3f}"

    def look() -> str:
        assert not window.grab().isNull() and window.windowIcon().availableSizes()
        manual = ManualWindow(window)
        assert manual.contents.count() > 5 and not manual.grab().isNull()
        assert all(QImageReader(str(p)).canRead() for p in FOLDER.glob("*/*.png"))
        return f"{manual.contents.count()} chapters"

    def materials() -> str:
        assert MaterialDialog(None, parent=window).table.rowCount() == len(library())
        return f"{len(library())} materials"

    def reports() -> str:
        sizes = []
        with tempfile.TemporaryDirectory() as folder:
            for suffix in (".pdf", ".docx", ".html"):
                path = Path(folder) / f"a{suffix}"
                assert window.write_report(path), suffix
                sizes.append(f"{suffix[1:]} {path.stat().st_size // 1024} KB")
            path = Path(folder) / "a.xlsx"
            assert window.write_excel(path)
            sizes.append(f"xlsx {path.stat().st_size // 1024} KB")
        return ", ".join(sizes)

    def files() -> str:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.stab"
            before = session.project
            assert window._save_to(path) and window.open_path(path) and session.project == before
        return "saved and read back"

    def close() -> str:
        session.history.mark_saved()
        window.close()
        return "closed"
    return {"examples": examples, "reference value": reference, "window and manual": look, "materials": materials,
            "reports": reports, "files": files, "close": close}


def run(_app: QApplication, report: Path) -> int:
    """Projde kroky s prázdným nastavením a zapíše zprávu; vrátí 0, když je všechno v pořádku."""
    lines, bad = [f"STABILIZER {__version__}"], 0
    folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    os.environ["STABILIZER_CONFIG"] = folder.name
    try:
        for name, step in _steps().items():
            start = time.perf_counter()
            try:
                lines.append(f"ok      {name}: {step()}  ({time.perf_counter() - start:.2f} s)")
            except Exception:
                bad += 1
                lines.append(f"FAILED  {name}\n{traceback.format_exc()}")
    except Exception:
        bad += 1
        lines.append(traceback.format_exc())
    folder.cleanup()
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if bad else 0
