"""Crisp 16px stroke-1.5 vector icon library and flat geometric Shine app mark.

Drawn directly via QPainter (zero QtSvg DLL overhead in PyInstaller, crisp at every HiDPI scale,
uniform box & stroke, tinted strictly to the Graphite text roles).
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from . import theme as T


def shine_pixmap(size=64, glow=False):
    """Flat geometric Shine emblem: crisp hexagon shell + six-point inner star (no AI glow blobs)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = size / 2.0

    def hexagon(r, rot=30):
        return QPolygonF([
            QPointF(c + r * math.cos(math.radians(rot + 60 * i)),
                    c + r * math.sin(math.radians(rot + 60 * i)))
            for i in range(6)
        ])

    # Solid deep matte plate with crisp cyan hardware edge
    p.setBrush(QColor("#162328"))
    p.setPen(QPen(QColor(T.ACCENT), max(1.4, size * 0.065), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolygon(hexagon(size * 0.42, 30))

    # Crisp inner geometric star in off-white
    star = []
    for i in range(12):
        r = size * (0.27 if i % 2 == 0 else 0.11)
        a = math.radians(-90 + 30 * i)
        star.append(QPointF(c + r * math.cos(a), c + r * math.sin(a)))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(T.FG))
    p.drawPolygon(QPolygonF(star))
    p.end()
    return pm


def app_icon():
    ic = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(shine_pixmap(sz))
    return ic


def _draw_glyph(p, name):
    """Draw a Lucide-style 16x16 line glyph on a normalized 0..16 coordinate grid."""
    if name == "home":
        path = QPainterPath()
        path.moveTo(2.5, 7.5)
        path.lineTo(8.0, 2.5)
        path.lineTo(13.5, 7.5)
        p.drawPath(path)
        p.drawRoundedRect(QRectF(4.0, 7.0, 8.0, 6.5), 1.0, 1.0)
    elif name == "setup":
        # Calibration crosshair target
        p.drawEllipse(QPointF(8.0, 8.0), 5.0, 5.0)
        p.drawEllipse(QPointF(8.0, 8.0), 1.6, 1.6)
        p.drawLine(QPointF(8.0, 1.5), QPointF(8.0, 3.8))
        p.drawLine(QPointF(8.0, 12.2), QPointF(8.0, 14.5))
        p.drawLine(QPointF(1.5, 8.0), QPointF(3.8, 8.0))
        p.drawLine(QPointF(12.2, 8.0), QPointF(14.5, 8.0))
    elif name == "tuning":
        # Horizontal faders / sliders
        for y, knob in ((4.0, 5.5), (8.0, 10.5), (12.0, 6.5)):
            p.drawLine(QPointF(2.0, y), QPointF(knob - 1.6, y))
            p.drawLine(QPointF(knob + 1.6, y), QPointF(14.0, y))
            p.drawEllipse(QPointF(knob, y), 1.6, 1.6)
    elif name == "profiles":
        # Stacked profile cards / layers
        path = QPainterPath()
        path.moveTo(8.0, 2.5)
        path.lineTo(13.8, 5.5)
        path.lineTo(8.0, 8.5)
        path.lineTo(2.2, 5.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(2.5, 9.0), QPointF(8.0, 11.8))
        p.drawLine(QPointF(8.0, 11.8), QPointF(13.5, 9.0))
        p.drawLine(QPointF(2.5, 11.8), QPointF(8.0, 14.4))
        p.drawLine(QPointF(8.0, 14.4), QPointF(13.5, 11.8))
    elif name == "practice":
        # Oscilloscope / pulse activity
        path = QPainterPath()
        path.moveTo(1.8, 8.5)
        path.lineTo(4.6, 8.5)
        path.lineTo(6.4, 3.5)
        path.lineTo(9.4, 12.5)
        path.lineTo(11.3, 8.5)
        path.lineTo(14.2, 8.5)
        p.drawPath(path)
    elif name == "system":
        # CPU / hardware chip
        p.drawRoundedRect(QRectF(4.2, 4.2, 7.6, 7.6), 1.4, 1.4)
        for v in (6.2, 9.8):
            p.drawLine(QPointF(v, 1.8), QPointF(v, 4.2))
            p.drawLine(QPointF(v, 11.8), QPointF(v, 14.2))
            p.drawLine(QPointF(1.8, v), QPointF(4.2, v))
            p.drawLine(QPointF(11.8, v), QPointF(14.2, v))
    elif name == "lock":
        p.drawRoundedRect(QRectF(3.5, 7.2, 9.0, 6.5), 1.5, 1.5)
        arc = QPainterPath()
        arc.moveTo(5.4, 7.2)
        arc.lineTo(5.4, 5.0)
        arc.arcTo(QRectF(5.4, 2.5, 5.2, 5.0), 180, -180)
        arc.lineTo(10.6, 7.2)
        p.drawPath(arc)
    elif name == "unlock":
        p.drawRoundedRect(QRectF(3.5, 7.2, 9.0, 6.5), 1.5, 1.5)
        arc = QPainterPath()
        arc.moveTo(5.4, 7.2)
        arc.lineTo(5.4, 5.0)
        arc.arcTo(QRectF(5.4, 2.5, 5.2, 5.0), 180, -150)
        p.drawPath(arc)
    elif name == "shield":
        path = QPainterPath()
        path.moveTo(8.0, 2.0)
        path.lineTo(13.2, 4.2)
        path.lineTo(13.2, 8.0)
        path.quadTo(13.2, 12.2, 8.0, 14.2)
        path.quadTo(2.8, 12.2, 2.8, 8.0)
        path.lineTo(2.8, 4.2)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "check":
        path = QPainterPath()
        path.moveTo(3.0, 8.4)
        path.lineTo(6.5, 11.8)
        path.lineTo(13.2, 4.4)
        p.drawPath(path)
    elif name == "alert":
        path = QPainterPath()
        path.moveTo(8.0, 2.4)
        path.lineTo(13.8, 13.0)
        path.lineTo(2.2, 13.0)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(8.0, 6.2), QPointF(8.0, 9.2))
        p.drawPoint(QPointF(8.0, 11.1))
    elif name == "undo":
        path = QPainterPath()
        path.moveTo(4.2, 6.0)
        path.lineTo(2.2, 8.0)
        path.lineTo(4.2, 10.0)
        p.drawPath(path)
        arc = QPainterPath()
        arc.moveTo(2.5, 8.0)
        arc.lineTo(9.8, 8.0)
        arc.arcTo(QRectF(6.8, 8.0, 6.2, 5.2), 90, -180)
        arc.lineTo(5.5, 13.2)
        p.drawPath(arc)
    elif name == "play":
        poly = QPolygonF([QPointF(4.2, 3.0), QPointF(13.0, 8.0), QPointF(4.2, 13.0)])
        p.drawPolygon(poly)
    elif name == "stop":
        p.drawRoundedRect(QRectF(3.5, 3.5, 9.0, 9.0), 1.5, 1.5)
    elif name == "download":
        p.drawLine(QPointF(8.0, 2.5), QPointF(8.0, 10.5))
        p.drawLine(QPointF(5.0, 7.8), QPointF(8.0, 10.8))
        p.drawLine(QPointF(11.0, 7.8), QPointF(8.0, 10.8))
        p.drawLine(QPointF(3.0, 13.2), QPointF(13.0, 13.2))
    elif name == "gamepad":
        p.drawRoundedRect(QRectF(2.0, 4.5, 12.0, 7.2), 3.0, 3.0)
        p.drawLine(QPointF(4.5, 8.1), QPointF(6.9, 8.1))
        p.drawLine(QPointF(5.7, 6.9), QPointF(5.7, 9.3))
        p.drawPoint(QPointF(10.2, 7.4))
        p.drawPoint(QPointF(11.6, 8.8))
    elif name == "overlay":
        p.drawRoundedRect(QRectF(2.2, 3.0, 11.6, 10.0), 1.6, 1.6)
        p.drawRoundedRect(QRectF(7.2, 6.8, 5.0, 4.4), 1.0, 1.0)
    elif name == "export":
        p.drawLine(QPointF(8.0, 10.5), QPointF(8.0, 2.5))
        p.drawLine(QPointF(5.0, 5.4), QPointF(8.0, 2.4))
        p.drawLine(QPointF(11.0, 5.4), QPointF(8.0, 2.4))
        p.drawLine(QPointF(3.0, 13.2), QPointF(13.0, 13.2))
    elif name == "live":
        p.drawEllipse(QPointF(8.0, 8.0), 5.2, 5.2)
        p.drawEllipse(QPointF(8.0, 8.0), 2.0, 2.0)


def icon_pixmap(name, size=16, color=T.FG_SEC, stroke=1.5):
    """Render a uniform crisp line icon pixmap."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    scale = size / 16.0
    p.scale(scale, scale)
    pen = QPen(QColor(color), stroke, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    _draw_glyph(p, name)
    p.end()
    return pm


def make_icon(name, size=16, color=T.FG_SEC, active_color=T.FG):
    """Return a QIcon with muted default state and primary selected/active state."""
    ic = QIcon()
    ic.addPixmap(icon_pixmap(name, size, color), QIcon.Normal, QIcon.Off)
    ic.addPixmap(icon_pixmap(name, size, active_color), QIcon.Selected, QIcon.Off)
    ic.addPixmap(icon_pixmap(name, size, active_color), QIcon.Active, QIcon.Off)
    return ic
