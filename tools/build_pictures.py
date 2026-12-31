"""Nakreslí ikonu a obrázky do manuálu a README. Obrázky okna vznikají z běžícího programu."""
from __future__ import annotations

import math
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def icon() -> None:
    """Stlačený prut, který se vybočil, mezi dvěma podporami."""
    image = QImage(256, 256, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1b5da6"))
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 48, 48)
    dash = QPen(QColor("#8fc0f2"), 7)
    dash.setCapStyle(Qt.PenCapStyle.FlatCap)
    dash.setDashPattern([2.4, 1.6])
    p.setPen(dash)
    p.drawLine(QPointF(128, 62), QPointF(128, 194))
    wave = QPainterPath(QPointF(128, 58))
    for i in range(1, 61):
        wave.lineTo(128 + 50 * math.sin(math.pi * i / 60), 58 + 140 * i / 60)
    pen = QPen(QColor("white"), 20)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(wave)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(QRectF(84, 34, 88, 16), 5, 5)
    p.drawRoundedRect(QRectF(84, 206, 88, 16), 5, 5)
    p.end()
    data = ROOT / "stabilizer" / "data"
    image.save(str(data / "icon.png"))
    image.save(str(data / "icon.ico"), "ICO")


def windows(app: QApplication) -> None:
    from stabilizer.gui.main_window import EXAMPLE_DIR, MainWindow
    from stabilizer.gui.settings import Settings
    shots = ROOT / "assets"
    shots.mkdir(exist_ok=True)
    for lang in ("cs", "en"):
        Settings().set("language", lang)
        Settings().set("theme", "light")
        window = MainWindow()
        window.resize(1440, 900)
        window.show()
        window.open_example(EXAMPLE_DIR / "skin_fields.stab")
        window.session.select(part=1)
        app.processEvents()
        folder = ROOT / "stabilizer" / "data" / "manual" / lang
        window.grab().save(str(folder / "window.png"))
        if lang == "en":
            window.grab().save(str(shots / "window.png"))
        window.tabs.setCurrentIndex(1)
        app.processEvents()
        window.sheet.verticalScrollBar().setValue(700)
        window.sheet.grab().save(str(folder / "sheet.png"))
        window.session.history.mark_saved()
        window.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as config:
        os.environ["STABILIZER_CONFIG"] = config
        application = QApplication([])
        application.setStyle("Fusion")
        application.setFont(QFont("Segoe UI", 9))
        icon()
        windows(application)
