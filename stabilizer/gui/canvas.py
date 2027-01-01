"""Kreslení výkresu: milimetry se přepočtou do výřezu, texty a šipky mají stálou velikost."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF


def font(size: int, bold: bool = False) -> QFont:
    f = QFont("Segoe UI")
    f.setPixelSize(size)
    f.setBold(bold)
    return f


class Canvas:
    def __init__(self, p: QPainter, colors: dict, origin: QPointF, scale: float, text: int, room: QRectF):
        self.p, self.c, self.o, self.k, self.text, self.room = p, colors, origin, scale, text, room

    def at(self, x: float, y: float) -> QPointF:
        """Souřadnice výkresu v mm, osa y nahoru."""
        return QPointF(self.o.x() + x * self.k, self.o.y() - y * self.k)

    def pen(self, color: str, width: float = 1.2, style: Qt.PenStyle = Qt.PenStyle.SolidLine) -> None:
        self.p.setPen(QPen(QColor(self.c[color]), width, style))
        self.p.setBrush(Qt.BrushStyle.NoBrush)

    def line(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.p.drawLine(self.at(x0, y0), self.at(x1, y1))

    def label(self, where: QPointF, text: str, color: str = "dim", bold: bool = False, back: bool = True) -> None:
        self.p.setFont(font(self.text, bold))
        box = self.p.fontMetrics().boundingRect(text)
        half = box.width() / 2 + 3                   # popisek nesmí vyjet z výřezu
        where = QPointF(min(max(where.x(), self.room.left() + half + 2), self.room.right() - half - 2), where.y())
        area = QRectF(where.x() - half, where.y() - box.height() / 2, box.width() + 6, box.height())
        if back:
            self.p.fillRect(area, QColor(self.c["canvas"]))
        self.p.setPen(QColor(self.c[color]))
        self.p.drawText(area, Qt.AlignmentFlag.AlignCenter, text)

    def head(self, tip: QPointF, angle: float, size: float = 7) -> None:
        """Hrot šipky mířící pod úhlem ve stupních (kladně proti směru hodin)."""
        a = math.radians(angle)
        points = [tip] + [QPointF(tip.x() - size * math.cos(a + s), tip.y() + size * math.sin(a + s)) for s in (0.38, -0.38)]
        self.p.setBrush(self.p.pen().color())
        self.p.drawPolygon(QPolygonF(points))
        self.p.setBrush(Qt.BrushStyle.NoBrush)

    def arrow(self, tail: QPointF, tip: QPointF, size: float = 7) -> None:
        self.p.drawLine(tail, tip)
        length = math.hypot(tip.x() - tail.x(), tip.y() - tail.y())
        self.head(tip, math.degrees(math.atan2(tail.y() - tip.y(), tip.x() - tail.x())), min(size, length * 0.7))

    def dimension(self, a: tuple[float, float], b: tuple[float, float], shift: float, text: str) -> None:
        """Kóta mezi dvěma body na vodorovné nebo svislé čáře, posunutá o ``shift`` pixelů."""
        p, q = self.at(*a), self.at(*b)
        upright = abs(a[0] - b[0]) < 1e-9
        move = QPointF(shift, 0) if upright else QPointF(0, shift)
        self.pen("dim", 0.8)
        for point in (p, q):
            self.p.drawLine(point, point + move * 1.12)
        p, q = p + move, q + move
        self.p.drawLine(p, q)
        angle = math.degrees(math.atan2(p.y() - q.y(), q.x() - p.x()))
        room = math.hypot(q.x() - p.x(), q.y() - p.y())
        size = min(7.0, room / 3)
        self.head(q, angle, size)
        self.head(p, angle + 180, size)
        middle = (p + q) / 2
        self.p.setFont(font(self.text))
        wide = self.p.fontMetrics().horizontalAdvance(text) + 8
        if upright:
            narrow = room < self.text + 24
            self.label(middle + QPointF(math.copysign(wide / 2 + 3, shift), 0) if narrow else middle, text)
        else:
            self.label(middle + QPointF(0, math.copysign(self.text, shift)) if room < wide + 16 else middle, text)


class Bowed(Canvas):
    """Plátno, na kterém je vodorovná přímka ``y = base`` obloukem o poloměru ``radius`` se středem nahoře nad ``middle``."""
    def __init__(self, *args, radius: float, base: float, middle: float):
        super().__init__(*args)
        self.radius, self.base, self.middle = radius, base, middle

    def at(self, x: float, y: float) -> QPointF:
        turn, near = (x - self.middle) / self.radius, self.radius - (y - self.base)
        return super().at(self.middle + near * math.sin(turn), self.base + self.radius - near * math.cos(turn))

    def line(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.p.drawPolyline([self.at(x0 + (x1 - x0) * g / 24, y0 + (y1 - y0) * g / 24) for g in range(25)])
