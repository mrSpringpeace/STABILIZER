"""Výkres vybraného dílu se zatížením a tvarem vyboulení. Kreslí se i do protokolu."""
from __future__ import annotations

import math
from collections.abc import Callable
from functools import lru_cache

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QSizePolicy, QWidget
from scipy.interpolate import LinearNDInterpolator

from ..calc.cutout import Hole
from ..calc.panel import SkinWave
from ..calc.profile import Moved, WallWave
from ..calc.ritz import Shape
from ..calc.strips import Mode
from ..i18n import tr
from ..labels import rf_text
from ..model.project import Girder, Panel, Part, Plate, Profile, Shaped, Web
from ..model.section import Section
from .canvas import Bowed, Canvas, font


def wave_image(shape: Shape, colors: dict) -> QImage:
    """Tvar vyboulení barvou: jedna strana k pozorovateli, druhá od něj."""
    base, up, down = (np.array(QColor(colors[k]).getRgb()[:3], float) for k in ("part", "up", "down"))
    w = shape.w[::-1, :, None]                       # řádek obrázku 0 je horní okraj
    mix = np.abs(w) ** 0.8
    rgb = base * (1 - mix) + np.where(w > 0, up, down) * mix
    data = np.ascontiguousarray(rgb.round().astype(np.uint8))
    return QImage(data.tobytes(), data.shape[1], data.shape[0], 3 * data.shape[1], QImage.Format.Format_RGB888).copy()


def edge_line(c: Canvas, kind: str, a: tuple[float, float], b: tuple[float, float], out: tuple[float, float]) -> None:
    """Okraj: plná čára kloub, šrafa vetknutí, čárkovaná volný, obrys vně desky výztuha."""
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
    if kind == "E":
        c.pen("edge", 1.2)
        side = QPointF(out[0] * 6, -out[1] * 6)
        c.p.drawPolyline([p, p + side, q + side, q])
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
    (x, bend, y, s), air = part.cases[session.case].loads[:4], sum(part.cases[session.case].loads[4:])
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
        shear_arrows(c, box, s, 12 if "E" in part.edges else 6)
        c.label(QPointF(box.right() + 58, box.top() - 12), load_text(part, 3, s), "force", back=False)
    if part.rivets:
        c.pen("line", 1)
        count = min(int(a / part.pitch) + 1, 200)
        for py in (0, b):
            for i in range(count):
                p.drawEllipse(c.at(a / 2 + (i - (count - 1) / 2) * part.pitch, py), 2.2, 2.2)
    if part.radius:
        _paint_arc(c, area, part, air)
    c.dimension((0, 0), (a, 0), 66 if y else 40, f"a = {a:g}")
    c.dimension((a, 0), (a, b), 66 if x or bend else 40, f"b = {b:g}")
    c.pen("dim", 1)
    corner = c.at(0, 0) + QPointF(-14, 30)
    for tip, name, off in ((QPointF(26, 0), "x", QPointF(8, 0)), (QPointF(0, -26), "y", QPointF(0, -9))):
        c.pen("dim", 1)
        c.arrow(corner + QPointF(-26, 14), corner + QPointF(-26, 14) + tip, 6)
        c.label(corner + QPointF(-26, 14) + tip + off, name, back=False)


def _paint_arc(c: Canvas, area: QRectF, part: Plate, air: float) -> None:
    """Řez zakřivenou deskou v rohu výkresu."""
    half = min(part.b / part.radius / 2, math.pi)
    chord = 2 * math.sin(min(half, math.pi / 2))
    k = 78 / chord
    middle = QPointF(area.left() + 62, area.top() + 26)
    line = [middle + QPointF(k * math.sin(g), k * (1 - math.cos(g))) for g in np.linspace(-half, half, 41)]
    c.pen("line", 2)
    c.p.drawPolyline(line)
    low = max(q.y() for q in line) + 14
    c.label(QPointF(middle.x(), low), f"R = {part.radius:g}", back=False)
    if air:
        c.label(QPointF(middle.x(), low + c.text + 5), f"p = {air:g} kPa", "force", back=False)


def moved_lines(s: Section, picture: object) -> list[tuple[np.ndarray, np.ndarray]]:
    """Vybočený průřez jako lomené čáry po stěnách: body a jejich posuny, největší posun 1."""
    if isinstance(picture, Mode):
        return list(picture.lines)
    out = []
    bent = s.path(*picture.nodes) if isinstance(picture, WallWave) else set()
    for i in range(len(s.walls)):
        a, b = s.ends(i)
        g = np.linspace(0, 1, 31)[:, None]
        line = a * (1 - g) + b * g
        if isinstance(picture, Moved):
            y, z = line.T
            shift = np.column_stack([picture.v - (z - picture.zs) * picture.phi, picture.w + (y - picture.ys) * picture.phi])
        elif isinstance(picture, WallWave) and i in bent:             # stěna může mít víc kusů s různou tloušťkou
            start, end = s.points[list(picture.nodes)]
            long = float(np.hypot(*(end - start)))
            along = (end - start) / long
            at = (line - start) @ along / long
            shift = np.interp(at, np.linspace(0, 1, len(picture.w)), picture.w)[:, None] * np.array([-along[1], along[0]])
        else:
            shift = np.zeros_like(line)
        out.append((line, shift))
    return out


def _paint_walls(c: Canvas, s: Section, picture: object) -> None:
    """Stěny průřezu; s tvarem vybočení zeslabené a přes ně vybočené."""
    p, k = c.p, c.k
    size = np.ptp(s.points, axis=0)
    shown = isinstance(picture, Mode | Moved | WallWave)
    for a, b, t in s.walls:
        c.pen("dim" if shown else "line", max(t * k, 1.5))
        pen = p.pen()
        pen.setCapStyle(Qt.PenCapStyle.SquareCap if not shown else Qt.PenCapStyle.FlatCap)
        if shown:
            pen.setColor(QColor(c.c["part"]))
        p.setPen(pen)
        c.line(*s.points[a], *s.points[b])
    if shown:
        reach = 0.12 * float(max(size))
        for (_, _, t), (line, shift) in zip(s.walls, moved_lines(s, picture), strict=True):
            c.pen("up", max(t * k * 0.6, 2.0))
            pen = p.pen()
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPolyline([c.at(*q) for q in line + shift * reach])


def paint_profile(p: QPainter, area: QRectF, session, colors: dict, text: int) -> None:
    part: Profile = session.part
    s, check = part.section, session.check
    n, my, mz = part.cases[session.case].loads
    side = min(150.0, area.width() * 0.26)
    room = area.adjusted(0, 0, -side, 0)
    low, high = s.points.min(0), s.points.max(0)
    size = np.maximum(high - low, 1e-6)
    k = min((room.width() - 190) / max(size[0], 0.25 * size[1]), (room.height() - 120) / size[1])
    if k <= 0:
        return
    middle = (low + high) / 2
    c = Canvas(p, colors, QPointF(room.center().x() - 10 - middle[0] * k, room.center().y() + middle[1] * k), k, text, area)
    picture = check.picture if check else None
    _paint_walls(c, s, picture)
    p.setFont(font(text))
    for i in range(len(s.walls)):
        a, b = s.ends(i)
        across = np.array([-(b - a)[1], (b - a)[0]]) / s.width(i)
        spot = c.at(*((a + b) / 2))
        away = 1 if np.dot(across, (a + b) / 2) < 0 else -1       # číslo stěny dovnitř průřezu
        c.label(spot + QPointF(across[0], -across[1]) * (away * (text + 3)), str(i + 1), back=False)
    for at, name in (((0.0, 0.0), "T"), ((s.ys, s.zs), "S")):
        spot = c.at(*at)
        if not room.adjusted(8, 8, -8, -8).contains(spot):
            continue
        c.pen("force" if name == "T" else "edge", 1.4)
        p.drawLine(spot + QPointF(-5, 0), spot + QPointF(5, 0))
        p.drawLine(spot + QPointF(0, -5), spot + QPointF(0, 5))
        c.label(spot + QPointF(9, 9), name, "force" if name == "T" else "edge", back=False)
    c.dimension((float(low[0]), float(low[1])), (float(low[0]), float(high[1])), -46, f"{size[1]:.4g}")
    c.dimension((float(low[0]), float(low[1])), (float(high[0]), float(low[1])), 34, f"{size[0]:.4g}")
    corner = QPointF(room.left() + 22, room.top() + 52)
    for tip, name, off in ((QPointF(26, 0), "y", QPointF(8, 0)), (QPointF(0, -26), "z", QPointF(0, -9))):
        c.pen("dim", 1)
        c.arrow(corner, corner + tip, 6)
        c.label(corner + tip + off, name, back=False)
    _paint_member(c, QRectF(room.right(), area.top(), side, area.height()), part, picture, (n, my, mz))


def _paint_member(c: Canvas, area: QRectF, part: Shaped, picture: object, loads: tuple[float, ...]) -> None:
    """Prut z boku: podpory, délka, zatížení a při vybočení prutu i jeho tvar."""
    n = loads[0]
    lines = [load_text(part, i, v) for i, v in enumerate(loads) if v]
    x, top, bottom = area.center().x() - 12, area.top() + 78 + max(0, len(lines) - 2) * (c.text + 4), area.bottom() - 46
    c.pen("part", 7)
    c.p.drawLine(QPointF(x, top), QPointF(x, bottom))
    if isinstance(picture, Moved | Mode):
        waves = 1 if isinstance(picture, Moved) else max(1, round(part.length / picture.wave))
        reach = 13 if waves == 1 else 6
        c.pen("up", 2)
        c.p.drawPolyline([QPointF(x + reach * math.sin(math.pi * waves * g), top + (bottom - top) * g)
                          for g in np.linspace(0, 1, 40 * min(waves, 8) + 1)])
    c.pen("line", 1.6)
    for y in (top, bottom):
        c.p.drawLine(QPointF(x - 10, y), QPointF(x + 10, y))
    if n:
        c.pen("force", 1.5)
        for y, out in ((top, -1), (bottom, 1)):
            near, far = QPointF(x, y + 6 * out), QPointF(x, y + 28 * out)
            c.arrow(*((far, near) if n > 0 else (near, far)), 8)
    for i, line in enumerate(lines):
        c.label(QPointF(area.center().x(), area.top() + 10 + i * (c.text + 4)), line, "force", back=False)
    c.pen("dim", 0.8)
    side = x + 34
    c.p.drawLine(QPointF(side, top), QPointF(side, bottom))
    c.head(QPointF(side, top), 90, 7)
    c.head(QPointF(side, bottom), -90, 7)
    c.label(QPointF(side, (top + bottom) / 2), f"L = {part.length:g}")


@lru_cache(maxsize=16)
def hole_wave(found: tuple, pitches: int) -> Shape:
    """Výchylka několika roztečí vedle sebe na pravidelné síti; uvnitř otvoru ji překryje kresba."""
    hole: Hole = found[0]
    n = max(41, min(int(80 * hole.mesh.length), 241))
    x, y = np.meshgrid(np.linspace(-0.5, 0.5, n) * hole.mesh.length, np.linspace(-0.5, 0.5, 81))
    w = np.nan_to_num(LinearNDInterpolator(hole.mesh.xy, hole.w)(x, y))
    fields = [np.real(w * np.exp(1j * hole.phase * (i - pitches // 2))) for i in range(pitches)]
    whole = np.concatenate([*(f[:, :-1] for f in fields[:-1]), fields[-1]], 1)
    return Shape(whole / np.abs(whole).max(), hole.mesh.length * pitches)


class _Same(tuple):
    """Klíč podle totožnosti objektu; pole numpy se hashovat nedají."""

    def __hash__(self) -> int:
        return id(self[0])

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Same) and self[0] is other[0]


def paint_web(p: QPainter, area: QRectF, session, colors: dict, text: int) -> None:
    part: Web = session.part
    q, check = part.cases[session.case].loads[0], session.check
    found = check.picture if check and isinstance(check.picture, Hole) else None
    row = part.row or part.formed
    side, above = 96, 74
    pitches = 1 if not row else min(max(3, 2 * int(part.h * 1.6 / part.b / 2) + 1), 7)
    length = pitches * part.b
    k = min((area.width() - 2 * side) / length, (area.height() - 2 * above) / part.h)
    if k <= 0:
        return
    c = Canvas(p, colors, QPointF(area.center().x() - length * k / 2, area.center().y() + part.h * k / 2), k, text, area)
    box = QRectF(c.at(0, part.h), c.at(length, 0))
    if found:
        image = wave_image(hole_wave(_Same((found,)), pitches), colors)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(box, image if q >= 0 else image.mirrored(True, False))
    else:
        p.fillRect(box, QColor(colors["part"]))
    width, height, radius = part.opening
    ring = {"flanged": 1.11, "beaded": 1 + 30 / width}.get(part.hole, 0)
    for i in range(pitches):
        middle = c.at((i + 0.5) * part.b, part.h / 2)
        path = QPainterPath()
        path.addRoundedRect(QRectF(middle.x() - width * k / 2, middle.y() - height * k / 2, width * k, height * k), radius * k, radius * k)
        p.fillPath(path, QColor(colors["canvas"]))
        c.pen("line", 1.6)
        p.drawPath(path)
        if ring:
            c.pen("dim", 1)
            p.drawEllipse(middle, width * ring * k / 2, width * ring * k / 2)
    kind = "S" if part.formed else part.edge
    for a, b, out in (((length, 0), (0, 0), (0, -1)), ((0, part.h), (length, part.h), (0, 1))):
        edge_line(c, kind, a, b, out)
    if row:
        c.pen("dim", 1, Qt.PenStyle.DashDotLine)
        for x in (0, length):
            c.line(x, 0, x, part.h)
    else:
        edge_line(c, kind, (0, 0), (0, part.h), (-1, 0))
        edge_line(c, kind, (length, part.h), (length, 0), (1, 0))
    if q:
        shear_arrows(c, box, q, 9)
        c.label(QPointF(box.right() + 30, box.top() - 14), load_text(part, 0, q), "force", back=False)
    first = (pitches // 2) * part.b
    c.dimension((first, 0) if not row else (first + part.b / 2, 0), (first + part.b, 0) if not row else (first + 1.5 * part.b, 0), 40,
                f"b = {part.b:g}")
    c.dimension((length, 0), (length, part.h), 44, f"h = {part.h:g}")
    middle = c.at(first + part.b / 2, part.h / 2)
    size = f"{width:g} × {height:g}" if part.hole in ("slot", "rect") else f"⌀{width:g}"
    c.label(middle, size, back=False)


def paint_panel(p: QPainter, area: QRectF, session, colors: dict, text: int) -> None:
    """Dvě sousední výztuhy na potahu při pohledu podél výztuh."""
    part: Panel = session.part
    s, check = part.section, session.check
    picture, v = (check.picture, check.sheet.values) if check else (None, {})
    side = min(150.0, area.width() * 0.26)
    room = area.adjusted(0, 0, -side, 0)
    low, high = s.points.min(0), s.points.max(0)
    skin = float(low[1]) - (part.rows[0].t + part.t) / 2
    reach = float(max(high[0], -low[0])) + 0.12 * part.b
    height = float(high[1]) - skin
    rise = part.radius * (1 - math.cos(min((part.b / 2 + reach) / part.radius, math.pi / 2))) if part.radius else 0.0
    k = min((room.width() - 110) / (part.b + 2 * reach), (room.height() - 130) / (height + rise))
    if k <= 0:
        return
    zero = QPointF(room.center().x() + 14 - part.b / 2 * k, room.center().y() + (float(high[1]) + skin + rise) / 2 * k)

    def canvas(shift: float) -> Canvas:
        """Plátno posunuté o ``shift`` podél potahu, u zakřiveného natočené kolem středu oblouku."""
        if not part.radius:
            return Canvas(p, colors, zero + QPointF(shift * k, 0), k, text, area)
        middle = part.rows[0].y + part.b / 2 - shift
        return Bowed(p, colors, zero + QPointF(shift * k, 0), k, text, area, radius=part.radius, base=skin, middle=middle)
    c = canvas(0.0)
    waved = isinstance(picture, SkinWave)
    c.pen("part" if waved else "line", max(part.t * k, 1.5))
    c.line(-reach, skin, part.b + reach, skin)
    rows = [r.y for r in part.rows]
    if waved:
        c.pen("up", max(part.t * k * 0.6, 2.0))
        fields = [(rows[0] + n * part.b, rows[-1] + n * part.b) for n in (0, 1)] if picture.inner else [(rows[-1], rows[0] + part.b)]
        for y0, y1 in fields:
            p.drawPolyline([c.at(y0 + (y1 - y0) * g, skin - 0.1 * (y1 - y0) * math.sin(math.pi * g)) for g in np.linspace(0, 1, 41)])
    if check and check.key == "column" and "w_1" in v:       # potah, který po vyboulení nese
        c.pen("down", max(part.t * k, 3.0))
        half = v["w_1"] / 2
        inner = v.get("w_2", 0.0) / 2
        for n in (0, 1):
            for y0, y1 in ((rows[0] - half, rows[0] + inner), (rows[-1] - inner, rows[-1] + half)):
                c.line(max(y0 + n * part.b, -reach), skin, min(y1 + n * part.b, part.b + reach), skin)
    for n in (0, 1):
        near = canvas(n * part.b)
        _paint_walls(near, s, picture)
        near.pen("edge", max(min(part.d * k * 0.5, 5.0), 1.6))
        for row in part.rows:
            foot = float(low[1]) + row.t / 2
            near.line(row.y, skin - part.t / 2 - 1.5 / k, row.y, foot + 3 / k)
    air = part.cases[session.case].loads[2]
    if air:                                                   # tlak na vnější stranu potahu, ta je ve výkresu dole
        c.pen("force", 1.3)
        for g in np.linspace(0.04, 0.96, 9):
            near = c.at(-reach + g * (part.b + 2 * reach), skin) + QPointF(0, 5)
            far = near + QPointF(0, 20)
            c.arrow(*((far, near) if air > 0 else (near, far)), 6)
    c.dimension((rows[0], skin), (rows[0] + part.b, skin), 44, f"b = {part.b:g}")
    c.dimension((-reach, float(low[1])), (-reach, float(high[1])), -26, f"{high[1] - low[1]:.4g}")
    p.setFont(font(text))
    if part.radius:                                           # nad střed pole, po stranách se potah zvedá k popisu
        c.label(c.at(part.b / 2, skin) + QPointF(0, -14), f"t = {part.t:g}, R = {part.radius:g}", back=False)
    else:
        c.label(c.at(part.b + reach, skin) + QPointF(-6, 40 if air else 14), f"t = {part.t:g}", back=False)
    _paint_member(c, QRectF(room.right(), area.top(), side, area.height()), part, picture, part.cases[session.case].loads)


def paint_girder(p: QPainter, area: QRectF, session, colors: dict, text: int) -> None:
    """Nahoře pohled na stojinu mezi pásnicemi, dole řez stojinou s výztuhami."""
    part: Girder = session.part
    (q, moment), check = part.cases[session.case].loads, session.check
    picture, v = (check.picture, check.sheet.values) if check else (None, {})
    side, above, s = 92, 62, part.section
    cut = min(118.0, area.height() * 0.3)
    room = area.adjusted(0, 0, 0, -cut)
    bays = min(max(2, round(part.depth * 1.7 / part.b)), 6)
    regular = bays * part.b
    tip = part.bay if part.end == "bay" else 0.0
    length = regular + tip
    k = min((room.width() - 2 * side) / length, (room.height() - above - 56) / part.depth)
    if k <= 0:
        return
    zero = QPointF(room.center().x() - length * k / 2, room.top() + (room.height() + above - 40 + part.depth * k) / 2)
    c = Canvas(p, colors, zero, k, text, area)
    box = QRectF(c.at(0, part.depth), c.at(length, 0))
    p.fillRect(box, QColor(colors["part"]))
    low = (part.depth - part.clear) / 2
    if isinstance(picture, Shape | Hole):
        image = wave_image(hole_wave(_Same((picture,)), 1) if isinstance(picture, Hole) else picture, colors)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for i in range(bays):
            middle = (i + 0.5) * part.b
            p.drawImage(QRectF(c.at(middle - part.between / 2, low + part.clear), c.at(middle + part.between / 2, low)),
                        image if q >= 0 else image.mirrored(True, False))
    if v.get("k", 0) > 0 and "T" in v:                        # směr diagonálního tahu
        p.save()
        p.setClipRect(QRectF(c.at(0, low + part.clear), c.at(regular, low)))
        c.pen("up", 1.1)
        rise = part.depth * (1 if q >= 0 else -1)
        for x in np.arange(-part.depth / v["T"], length + part.depth / v["T"], part.b / 5):
            start = 0 if q >= 0 else part.depth
            c.line(x, start, x + part.depth / v["T"], start + rise)
        p.restore()
    if part.hole:
        around = part.d / 2 + part.ring if part.hole == "ring" else part.d * 0.555
        for i in range(bays):
            at = c.at((i + 0.5) * part.b, part.depth / 2)
            c.pen("line", 1)
            p.drawEllipse(at, around * k, around * k)
            c.pen("line", 1.6)
            p.setBrush(QColor(colors["canvas"]))
            p.drawEllipse(at, part.d * k / 2, part.d * k / 2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        c.label(c.at((bays // 2 + 0.5) * part.b, part.depth / 2), f"⌀{part.d:g}", back=False)
    foot = part.feet
    middle = sum(foot) / 2
    end = (part.depth - part.length) / 2
    c.pen("line", 1)
    p.setBrush(QColor(colors["canvas"]))
    for i in range(bays + 1):                                 # pata výztuhy a řada nýtů
        left, right = (c.at(i * part.b + y - middle, 0).x() for y in (min(foot), max(foot)))
        p.drawRect(QRectF(QPointF(left, c.at(0, part.depth - end).y()), QPointF(right, c.at(0, end).y())))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if part.end in ("post", "bay"):                           # krajní výztuha
        thick = max((max(foot) - min(foot)) * k, 7.0)
        p.fillRect(QRectF(c.at(length, part.depth - end) - QPointF(thick / 2, 0), c.at(length, end) + QPointF(thick / 2, 0)),
                   QColor(colors["line"]))
    c.pen("dim", 1, Qt.PenStyle.DotLine)
    for i in range(bays + (part.end != "post")):
        for row in part.rows:
            c.line(i * part.b + row.y - middle, end, i * part.b + row.y - middle, part.depth - end)
    band = max(low * k, 4.0)
    c.pen("line", 1.4)
    for top in (box.top() - 3, box.bottom() - band + 3):      # pásnice
        strip = QRectF(box.left() - 14, top, box.width() + 28, band)
        p.fillRect(strip, QColor(colors["canvas"]))
        p.drawRect(strip)
    if q:
        shear_arrows(c, box.adjusted(-14, -4, 14, 4), q, 8)
        c.label(QPointF(box.right() + 40, box.top() - 22), load_text(part, 0, q), "force", back=False)
    if moment:
        c.label(QPointF(box.left() - 14, box.top() - 22), load_text(part, 1, moment), "force", back=False)
    first = (bays // 2) * part.b
    c.dimension((first, 0), (first + part.b, 0), 34, f"b = {part.b:g}")
    c.dimension((length, 0), (length, part.depth), 48, f"he = {part.depth:g}")
    c.dimension((0, end), (0, part.depth - end), -48, f"hU = {part.length:g}")

    height = float(np.ptp(s.points[:, 1])) + part.t           # řez
    tall = height * part.pair + part.t
    wide = float(np.ptp(s.points[:, 0]))
    under = QRectF(area.left(), area.bottom() - cut, area.width(), cut)
    size = min((cut - 30) / tall, (area.width() - 150) / (part.b + 2 * wide + 0.2 * part.b), 6.0)
    line = under.center().y() + (6 if part.double else height * size / 2)
    d = Canvas(p, colors, QPointF(under.center().x() - part.b * size / 2, line), size, text, area)
    reach = wide + 0.1 * part.b
    d.pen("line", max(part.t * size, 1.5))
    d.line(-reach, 0, part.b + reach, 0)
    for n in (0, 1):
        for turn in (1, -1)[:part.pair]:
            for a, b, t in s.walls:
                d.pen("line", max(t * size, 1.5))
                pen = p.pen()
                pen.setCapStyle(Qt.PenCapStyle.SquareCap)
                p.setPen(pen)
                (ya, za), (yb, zb) = s.points[a], s.points[b]
                d.line(ya - middle + n * part.b, turn * (za + part.arm), yb - middle + n * part.b, turn * (zb + part.arm))
        d.pen("edge", max(min(1.6 * size, 5.0), 1.6))
        for row in part.rows:
            deep = part.t / 2 + part.foot + 1.5 / size
            d.line(row.y - middle + n * part.b, -deep, row.y - middle + n * part.b, deep)
    d.label(d.at(part.b / 2, 0) + QPointF(0, text), f"t = {part.t:g}", back=False)


PAINTERS: dict[str, Callable] = {"plate": paint_plate, "profile": paint_profile, "web": paint_web, "girder": paint_girder,
                                "panel": paint_panel}


def captions(session) -> list[str]:
    """Věty pod výkresem: co je na obrázku a při jakém zatížení to nastane."""
    out = []
    check = session.check
    if check and isinstance(check.picture, Shape | Hole):
        x = check.sheet.values.get("x_cr")
        out.append(tr("Tvar vyboulení při {x} násobku zadaného zatížení. Velikost výchylky výpočet neurčuje.", x=rf_text(x)))
    if check and isinstance(check.picture, Mode | Moved | WallWave):
        kind = {"onset": tr("Tvar vyboulení průřezu."), "column": tr("Tvar vybočení prutu."),
                "bow": tr("Tvar vybočení prutu."), "stringer": tr("Tvar vyboulení výztuhy.")}.get(check.key, "")
        if isinstance(check.picture, Mode):
            kind += " " + tr("Půlvlna má délku {a:.0f} mm.", a=check.picture.wave)
        out.append(kind + " " + tr("Velikost výchylky výpočet neurčuje."))
    if check and isinstance(check.picture, SkinWave):
        out.append(tr("Tvar vyboulení potahu.") + " " + tr("Velikost výchylky výpočet neurčuje."))
    if session.part.KIND == "panel":
        out.append(tr("Pohled podél výztuh na dvě sousední.") + (" " + tr("Zvýrazněný potah nese i po vyboulení.")
                                                               if check and check.key == "column" and "w_1" in check.sheet.values else ""))
        if session.part.cases[session.case].loads[2]:
            out.append(tr("Šipky pod potahem jsou tlak vzduchu na jeho vnější stranu."))
    if session.part.KIND == "girder":
        if session.part.end in ("post", "bay"):
            out.append(tr("Plně vybarvená je krajní výztuha na konci nosníku."))
        out.append(tr("Nahoře pohled na stojinu, dole řez stojinou s výztuhami."))
        if check and check.sheet.values.get("k", 0) > 0 and "T" in check.sheet.values:
            out.append(tr("Šikmé čáry ukazují směr diagonálního tahu při početním zatížení."))
    if session.part.KIND == "profile":
        out.append(tr("T těžiště, S střed smyku. Kóty jsou mezi střednicemi stěn."))
    if session.part.KIND == "web" and (session.part.row or session.part.formed):
        out.append(tr("Řada otvorů pokračuje na obě strany."))
    if session.part.KIND in ("plate", "web"):
        out.append(tr("Okraje: plná čára kloub, šrafa vetknutí, čárkovaná volný, dvojitá výztuha."))
    return out


def paint_drawing(p: QPainter, area: QRectF, session, colors: dict, text: int = 12) -> None:
    p.fillRect(area, QColor(colors["canvas"]))
    if session.result is None:
        return
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setFont(font(text))
    lines = "\n".join(captions(session))
    wrap = Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap
    foot = p.boundingRect(QRectF(0, 0, area.width() - 20, area.height()), wrap, lines).height() + 10 if lines else 8
    PAINTERS[session.part.KIND](p, area.adjusted(0, 0, 0, -foot), session, colors, text)
    p.setPen(QColor(colors["dim"]))
    p.setFont(font(text))
    p.drawText(QRectF(area.left() + 10, area.bottom() - foot, area.width() - 20, foot), wrap, lines)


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
