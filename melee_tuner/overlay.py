"""In-game overlay: small always-on-top window; what it shows, its size and opacity are options."""
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import gui_qt as g
from .engine import SI
from .input_log import InputLog
from .remap_macro import to_gc

ITEMS = {"status": "Connection and profile", "filter": "Snapback filter", "notches": "Notches",
         "laser": "Laser assist", "stick": "Stick", "buttons": "Buttons", "history": "Input history"}
DEFAULT = ["status", "filter", "notches", "laser", "stick"]
W, HIST_ROWS = 260, 8


class Overlay(QWidget):
    def __init__(self, win):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus)
        self.w = win
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.drag = None
        self.flash, self.flash_until = "", 0
        self.log = InputLog(HIST_ROWS)
        self.refit()

    def items(self):
        return self.w.cfg.get("overlay_items", DEFAULT)

    def refit(self):
        it = self.items()
        h = 10 + 22 * ("status" in it)
        h += max(18 * sum(k in it for k in ("filter", "notches", "laser")), 54 if "stick" in it else 0)
        h += 34 * ("buttons" in it) + (15 * HIST_ROWS + 6) * ("history" in it) + 8
        self.base_h = max(34, h)
        k = self.w.cfg.get("overlay_scale", 100) / 100
        self.resize(round(W * k), round(self.base_h * k))
        self.update()

    def mousePressEvent(self, e):
        self.drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            self.move(e.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, _e):
        self.drag = None
        self.w.cfg["overlay_pos"] = [self.x(), self.y()]
        self.w.save_appcfg()

    def show_flash(self, text):
        self.flash, self.flash_until = text, time.time() + 1.5

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self.width() / W, self.height() / self.base_h)
        H = self.base_h
        bg = QColor(g.BG)
        bg.setAlphaF(self.w.cfg.get("overlay_opacity", 85) / 100)
        p.setBrush(bg)
        p.setPen(QPen(QColor(g.LINE), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, W - 1, H - 1), 12, 12)
        s, S, it = self.w.state, self.w.S, self.items()
        y = 8
        if "status" in it:
            conn = s[SI["connected"]] and s[SI["running"]]
            p.setFont(QFont("Segoe UI", 9, QFont.Bold))
            p.setPen(QColor(g.OK if conn else g.WARN))
            p.drawText(QPointF(12, y + 12), "● CONNECTED" if conn else "● DISCONNECTED")
            p.setPen(QColor(g.ACCENT))
            p.drawText(QRectF(120, y - 2, W - 132, 18), Qt.AlignRight, self.w.active_char or "no profile")
            y += 22
        top = y
        p.setFont(QFont("Segoe UI", 9))
        rows = [("filter", "Filter", f"{int(s[SI['blocked']])} blocked · {int(s[SI['leaks']])} leaked"
                 if S("filter_on") >= 0.5 else "OFF"),
                ("notches", "Notches", self.w.current_preset_name() if S("notch_on") >= 0.5 else "off"),
                ("laser", "Laser", "ON" if S("laser_on") >= 0.5 else "off")]
        for k, name, v in rows:
            if k in it:
                p.setPen(QColor(g.DIM))
                p.drawText(QPointF(12, y + 12), name)
                p.setPen(QColor(g.FG))
                p.drawText(QPointF(66, y + 12), v)
                y += 18
        if "stick" in it:
            cx, cy, r = W - 34, top + 27, 22
            p.setPen(QPen(QColor("#5a6178"), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), r, r)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(g.OUT))
            p.drawEllipse(QPointF(cx + s[SI["olx"]] * r, cy - s[SI["oly"]] * r), 4, 4)
            y = max(y, top + 54)
        if "buttons" in it:
            b = to_gc(int(s[SI["obuttons"]]))
            p.setFont(QFont("Segoe UI", 8, QFont.Bold))
            for i, (n, on, col) in enumerate((
                    ("A", b & 0x1000, "#21b36b"), ("B", b & 0x2000, "#e0454c"), ("X", b & 0x4000, "#9aa0b4"),
                    ("Y", b & 0x8000, "#9aa0b4"), ("Z", b & 0x0200, g.ACCENT), ("L", s[SI["olt"]] > 0.17, g.OUT),
                    ("R", s[SI["ort"]] > 0.17, g.OUT))):
                q = QRectF(12 + i * 34, y + 5, 28, 22)
                p.setPen(QPen(QColor(col), 1.5))
                p.setBrush(QColor(col) if on else Qt.NoBrush)
                p.drawRoundedRect(q, 6, 6)
                p.setPen(QColor("white"))
                p.drawText(q, Qt.AlignCenter, n)
            y += 34
        if "history" in it:
            p.setFont(QFont("Consolas", 9))
            for i, (t, n) in enumerate(reversed(self.log.rows)):
                c = QColor(g.FG)
                c.setAlphaF(1 - 0.09 * i)
                p.setPen(c)
                p.drawText(QPointF(12, y + 14 + 15 * i), f"{min(n, 999):>3}  {t}")
        if time.time() < self.flash_until:
            q = QRectF(6, H - 28, W - 12, 22)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(g.BG))
            p.drawRoundedRect(q, 8, 8)
            p.setPen(QColor(g.GOLD))
            p.setFont(QFont("Segoe UI", 10, QFont.Bold))
            p.drawText(q, Qt.AlignCenter, self.flash)
        p.end()
