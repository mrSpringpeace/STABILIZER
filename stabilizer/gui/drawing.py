"""Výkres vybraného dílu se zatížením a tvarem vyboulení. Kreslí se i do protokolu."""
from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..calc.ritz import Shape
from ..i18n import tr
from ..labels import rf_text
from ..model.project import Part, Plate
from .canvas import Canvas, font


def wave_image(shape: Shape, colors: dict) -> QImage:
    """Tvar vyboulení barvou: jedna strana k pozorovateli, druhá od něj."""
    base, up, down = (np.array(QColor(colors[k]).getRgb()[:3], float) for k in ("part", "up", "down"))
    w = shape.w[::-1, :, None]                       # řádek obrázku 0 je horní okraj
    mix = np.abs(w) ** 0.8
    rgb = base * (1 - mix) + np.where(w > 0, up, down) * mix
    data = np.ascontiguousarray(rgb.round().astype(np.uint8))
    return QImage(data.tobytes(), data.shape[1], data.shape[0], 3 * data.shape[1], QImage.Format.Format_RGB888).copy()


def edge_line(c: Canvas, kind: str, a: tuple[float, float], b: tuple[float, float], out: tuple[float, float]) -> None:
    """Okraj: plná čára kloub, šrafa vetknutí, čárkovaná volný."""
    if kind == "F":
        c.pen("line", 1.2, Qt.PenStyle.DashLine)
        c.line(*a, *b)
        return
    p, q = c.at(*a), c.at(*b)
    if kind == "C":
        c.pen("edge", 1)
        length = math.hypot(q.x() - p.x(), q.y() - p.y())
        count = max(int(length / 7), 2)
        along = (q - p) / count
        for i in range(count):
            start = p + along * (i + 0.5)
            c.p.drawLine(start, start + QPointF(out[0] * 7, -out[1] * 7) + along * 0.6)
    c.pen("line", 2.2)
    c.p.drawLine(p, q)


def edge_loads(c: Canvas, start: QPointF, end: QPointF, out: QPointF, low: float, high: float, reach: float = 34) -> None:
    """Šipky kolmo na okraj; ``low`` a ``high`` jsou poměrné velikosti na koncích, kladné tlačí."""
    c.pen("force", 1.3)
    length = math.hypot(end.x() - start.x(), end.y() - start.y())
    count = max(3, min(int(length / 26), 13))
    tails = []
    for i in range(count):
        s = i / (count - 1)
        size = low + (high - low) * s
        near = start + (end - start) * s + out * 9
        far = near + out * (reach * abs(size))
        tails.append(far)
        if abs(size) > 0.12:
            c.arrow(*((far, near) if size > 0 else (near, far)), 6)
    c.pen("force", 0.8)
    c.p.drawPolyline(tails)


def shear_arrows(c: Canvas, box: QRectF, sign: float, gap: float = 6) -> None:
    c.pen("force", 1.5)
    left, right, top, bottom = box.left(), box.right(), box.top(), box.bottom()
    half = min(min(box.width(), box.height()) * 0.3, 60)
    x, y = box.center().x(), box.center().y()
    for tail, tip in ((QPointF(x - half, top - gap), QPointF(x + half, top - gap)),
                      (QPointF(x + half, bottom + gap), QPointF(x - half, bottom + gap)),
                      (QPointF(right + gap, y + half), QPointF(right + gap, y - half)),
                      (QPointF(left - gap, y - half), QPointF(left - gap, y + half))):
        c.arrow(*((tail, tip) if sign > 0 else (tip, tail)), 8)


def load_text(part: Part, i: int, value: float) -> str:
    symbol, unit = part.columns()[i]
    return f"{symbol} = {value:g} {unit}"


def paint_plate(p: QPainter, area: QRectF, session, colors: dict, text: int) -> None:
    part: Plate = session.part
    x, bend, y, s = part.cases[session.case].loads
    check = session.check
    shape = check.picture if check and isinstance(check.picture, Shape) else None
    side, above = 128, 104
    k = min((area.width() - 2 * side) / part.a, (area.height() - 2 * above) / part.b)
    if k <= 0:
        return
    a, b = part.a, part.b
    c = Canvas(p, colors, QPointF(area.center().x() - a * k / 2, area.center().y() + b * k / 2), k, text, area)
    box = QRectF(c.at(0, b), c.at(a, 0))
    if shape:
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(box, wave_image(shape, colors))
    else:
        p.fillRect(box, QColor(colors["part"]))
    for kind, line in zip(part.edges, (((0, 0), (0, b), (-1, 0)), ((a, b), (a, 0), (1, 0)), ((a, 0), (0, 0), (0, -1)),
                                       ((0, b), (a, b), (0, 1))), strict=True):
        edge_line(c, kind, *line)
    if x or bend:
        most = max(abs(x + bend), abs(x - bend))
        for px, out in ((0, -1), (a, 1)):
            edge_loads(c, c.at(px, 0), c.at(px, b), QPointF(out, 0), (x - bend) / most, (x + bend) / most)
        where = [load_text(part, i, v) for i, v in ((0, x), (1, bend)) if v]
        for i, line in enumerate(where):
            c.label(QPointF(box.left() - 60, box.top() - 12 - (len(where) - 1 - i) * (text + 5)), line, "force", back=False)
    if y:
        for py, out in ((0, 1), (b, -1)):
            edge_loads(c, c.at(0, py), c.at(a, py), QPointF(0, out), math.copysign(1, y), math.copysign(1, y))
        c.label(QPointF(box.center().x(), box.top() - 56), load_text(part, 2, y), "force")
    if s:
        shear_arrows(c, box, s)
        c.label(QPointF(box.right() + 58, box.top() - 12), load_text(part, 3, s), "force", back=False)
    c.dimension((0, 0), (a, 0), 66 if y else 40, f"a = {a:g}")
    c.dimension((a, 0), (a, b), 66 if x or bend else 40, f"b = {b:g}")
    c.pen("dim", 1)
    corner = c.at(0, 0) + QPointF(-14, 30)
    for tip, name, off in ((QPointF(26, 0), "x", QPointF(8, 0)), (QPointF(0, -26), "y", QPointF(0, -9))):
        c.pen("dim", 1)
        c.arrow(corner + QPointF(-26, 14), corner + QPointF(-26, 14) + tip, 6)
        c.label(corner + QPointF(-26, 14) + tip + off, name, back=False)


PAINTERS: dict[str, Callable] = {"plate": paint_plate}


def captions(session) -> list[str]:
    """Věty pod výkresem: co je na obrázku a při jakém zatížení to nastane."""
    out = []
    check = session.check
    if check and isinstance(check.picture, Shape):
        x = check.sheet.values.get("x_cr")
        out.append(tr("Tvar vyboulení při {x} násobku zadaného zatížení. Velikost výchylky výpočet neurčuje.", x=rf_text(x)))
    if session.part.KIND == "plate":
        out.append(tr("Okraje: plná čára kloub, šrafa vetknutí, čárkovaná volný."))
    return out


def paint_drawing(p: QPainter, area: QRectF, session, colors: dict, text: int = 12) -> None:
    p.fillRect(area, QColor(colors["canvas"]))
    if session.result is None:
        return
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setFont(font(text))
    lines = captions(session)
    foot = len(lines) * (text + 7) + 8
    PAINTERS[session.part.KIND](p, area.adjusted(0, 0, 0, -foot), session, colors, text)
    p.setPen(QColor(colors["dim"]))
    p.setFont(font(text))
    p.drawText(QRectF(area.left() + 10, area.bottom() - foot, area.width() - 20, foot), Qt.AlignmentFlag.AlignLeft, "\n".join(lines))


class DrawingView(QWidget):
    def __init__(self, session, colors: dict):
        super().__init__()
        self.session, self.colors = session, colors
        self.setMinimumSize(420, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        session.changed.connect(self.update)
        session.picked.connect(self.update)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        paint_drawing(p, QRectF(self.rect()), self.session, self.colors)
        p.end()
