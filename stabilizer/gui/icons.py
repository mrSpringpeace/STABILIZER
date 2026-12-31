"""Ikony kreslené čarami v barvě motivu."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_LINES = {
    "new": "M6 3h8l4 4v14H6z M14 3v4h4",
    "open": "M3 19V5h6l2 2h8v3 M3 19l3-9h16l-3 9z",
    "save": "M4 4h13l3 3v13H4z M8 4v5h7V4 M7 20v-7h10v7",
    "undo": "M9 5L4 10l5 5 M4 10h10a5 5 0 0 1 0 10h-3",
    "redo": "M15 5l5 5-5 5 M20 10H10a5 5 0 0 0 0 10h3",
    "report": "M6 3h8l4 4v14H6z M14 3v4h4 M9 12h6 M9 15h6 M9 18h4",
    "table": "M4 4h16v16H4z M4 9.3h16 M4 14.6h16 M10 4v16",
    "print": "M7 9V3h10v6 M7 17H4V9h16v8h-3 M7 14h10v7H7z",
    "catalog": "M5 4h13v16H5z M8 4v16 M11 8h4 M11 11h4",
    "add": "M12 5v14 M5 12h14",
    "remove": "M5 12h14",
    "duplicate": "M9 9h11v11H9z M15 9V4H4v11h5 M14.5 12v5 M12 14.5h5",
}


def _icon(paint, color: str, off: str, size: int) -> QIcon:
    icon = QIcon()
    for mode, tint in ((QIcon.Mode.Normal, color), (QIcon.Mode.Disabled, off)):
        for ratio in (1, 2):
            pix = QPixmap(size * ratio, size * ratio)
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.scale(ratio, ratio)
            paint(painter, tint)
            painter.end()
            pix.setDevicePixelRatio(ratio)
            icon.addPixmap(pix, mode)
    return icon


def action_icon(name: str, colors: dict, size: int = 20) -> QIcon:
    def paint(painter: QPainter, color: str) -> None:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
               'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
               f'<path d="{_LINES[name]}"/></svg>')
        QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, size, size))
    return _icon(paint, colors["text2"], colors["border_strong"], size)
