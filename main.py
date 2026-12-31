"""Spouštěč programu STABILIZER.

    python main.py [soubor.stab]
    python main.py --check zpráva.txt       ověří, že sestavený program má všechno, co potřebuje
"""
import sys
from pathlib import Path


def main() -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from stabilizer.gui.main_window import MainWindow

    from stabilizer.gui import crash, selfcheck
    app = QApplication(sys.argv)
    app.setApplicationName("STABILIZER")
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(Path(selfcheck.__file__).parent.parent / "data" / "icon.ico")))
    if sys.argv[1:2] == ["--check"]:
        return selfcheck.run(app, Path(sys.argv[2] if len(sys.argv) > 2 else "stabilizer-check.txt"))
    crash.install()
    window = MainWindow()
    window.show()
    paths = [a for a in sys.argv[1:] if not a.startswith("-")]
    if paths:
        QTimer.singleShot(0, lambda: window.open_path(Path(paths[0])))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
