"""In-game overlay: compact always-on-top Hardware Instrument HUD with configurable items, size, and opacity."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QApplication, QWidget

from . import theme as T
from .engine import SI
from .gate import gate_radius
from .input_log import InputLog
from .remap_macro import to_gc

ITEMS = {"status": "Connection and profile", "filter": "Snapback filter", "notches": "Notches",
         "laser": "Laser assist", "stick": "Stick", "buttons": "Buttons", "history": "Input history"}
DEFAULT = ["status", "filter", "notches", "laser", "stick"]
W, HIST_ROWS = 264, 8


class Overlay(QWidget):
    def __init__(self, win):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus)
        self.w = win
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.drag = None
        self.flash, self.flash_until = "", 0.0
        self.log = InputLog(HIST_ROWS)
        self.refit()

    def items(self):
        return self.w.cfg.get("overlay_items", DEFAULT)

    def refit(self):
        it = self.items()
        h = 12 + 22 * ("status" in it)
        h += max(18 * sum(k in it for k in ("filter", "notches", "laser")), 54 if "stick" in it else 0)
        h += 34 * ("buttons" in it) + (15 * HIST_ROWS + 8) * ("history" in it) + 10
        self.base_h = max(36, h)
        k = self.w.cfg.get("overlay_scale", 100) / 100.0
        self.resize(round(W * k), round(self.base_h * k))
        self.clamp_to_screens()
        self.update()

    def clamp_to_screens(self):
        """Keep the overlay visible on an active monitor if display geometry changed."""
        screens = QApplication.screens()
        if not screens:
            return
        pt = self.pos()
        if any(sc.availableGeometry().contains(pt) for sc in screens):
            return
        geo = screens[0].availableGeometry()
        x = max(geo.left(), min(geo.right() - self.width(), pt.x()))
        y = max(geo.top(), min(geo.bottom() - self.height(), pt.y()))
        self.move(x, y)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            self.move(e.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.drag is not None:
            self.drag = None
            self.w.cfg["overlay_pos"] = [self.x(), self.y()]
            self.w.save_appcfg()

    def show_flash(self, text):
        self.flash, self.flash_until = text, time.time() + 1.6

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self.width() / W, self.height() / self.base_h)
        H = self.base_h
        bg = QColor(T.DEEP)
        bg.setAlphaF(self.w.cfg.get("overlay_opacity", 85) / 100.0)
        p.setBrush(bg)
        p.setPen(QPen(QColor(T.LINE_STRONG), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, W - 1, H - 1), 10, 10)

        s, S, it = self.w.state, self.w.S, self.items()
        y = 10
        if "status" in it:
            conn = s[SI["connected"]] and s[SI["running"]]
            vigem = bool(s[SI["vigem_ok"]])
            p.setFont(QFont("Segoe UI", 8.5, QFont.DemiBold))
            status_col = T.OK if (conn and vigem) else (T.GOLD if conn else T.WARN)
            status_txt = "Ready" if (conn and vigem) else ("Preview" if conn else "No controller")
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(status_col))
            p.drawEllipse(QPointF(16, y + 7), 3.5, 3.5)
            p.setPen(QColor(T.FG))
            p.drawText(QPointF(25, y + 11), status_txt)
            p.setPen(QColor(T.ACCENT))
            p.drawText(QRectF(124, y - 2, W - 136, 18), Qt.AlignRight | Qt.AlignVCenter, self.w.active_char or "Default")
            y += 22

        top = y
        p.setFont(QFont("Segoe UI", 8.5))
        rows = [
            ("filter", "Filter", f"{int(s[SI['blocked']])} blk · {int(s[SI['leaks']])} leak"
             if S("filter_on") >= 0.5 else "Off"),
            ("notches", "Notches", self.w.current_preset_name() if S("notch_on") >= 0.5 else "Off"),
            ("laser", "Laser", "On" if S("laser_on") >= 0.5 else "Off"),
        ]
        for k, name, v in rows:
            if k in it:
                p.setPen(QColor(T.DIM))
                p.drawText(QPointF(12, y + 12), name)
                p.setPen(QColor(T.FG))
                p.drawText(QPointF(68, y + 12), v)
                y += 18

        if "stick" in it:
            cx, cy, r = W - 34, top + 27, 22
            gm, gd = int(round(S("gate_mode"))), S("oct_diag")
            pts = [QPointF(cx + r * gate_radius(math.radians(i * 10), gm, gd) * math.cos(math.radians(i * 10)),
                           cy - r * gate_radius(math.radians(i * 10), gm, gd) * math.sin(math.radians(i * 10)))
                   for i in range(36)]
            p.setPen(QPen(QColor("#525663"), 1.4))
            p.setBrush(QColor(T.GC_WELL))
            p.drawPolygon(QPolygonF(pts))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.OUT))
            p.drawEllipse(QPointF(cx + s[SI["olx"]] * r, cy - s[SI["oly"]] * r), 3.8, 3.8)
            y = max(y, top + 54)

        if "buttons" in it:
            b = to_gc(int(s[SI["obuttons"]]))
            p.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
            for i, (n, on, col) in enumerate((
                    ("A", b & 0x1000, T.GC_A), ("B", b & 0x2000, T.GC_B), ("X", b & 0x4000, T.GC_XY),
                    ("Y", b & 0x8000, T.GC_XY), ("Z", b & 0x0200, T.GC_Z), ("L", s[SI["olt"]] > 0.17, T.OUT),
                    ("R", s[SI["ort"]] > 0.17, T.OUT))):
                q = QRectF(12 + i * 35, y + 5, 29, 22)
                p.setPen(QPen(QColor(col), 1.4))
                p.setBrush(QColor(col) if on else Qt.NoBrush)
                p.drawRoundedRect(q, 5, 5)
                p.setPen(QColor(T.DEEP if (on and n in ("A", "X", "Y", "L", "R")) else T.FG))
                p.drawText(q, Qt.AlignCenter, n)
            y += 34

        if "history" in it:
            p.setFont(QFont("Cascadia Mono", 8.5))
            for i, (t, n) in enumerate(reversed(self.log.rows)):
                c = QColor(T.FG)
                c.setAlphaF(max(0.2, 1.0 - 0.10 * i))
                p.setPen(c)
                p.drawText(QPointF(12, y + 14 + 15 * i), f"{min(n, 999):>3}  {t}")

        if time.time() < self.flash_until:
            q = QRectF(8, H - 28, W - 16, 22)
            p.setPen(QPen(QColor(T.ACCENT), 1))
            p.setBrush(QColor(T.CARD))
            p.drawRoundedRect(q, 6, 6)
            p.setPen(QColor(T.FG))
            p.setFont(QFont("Segoe UI", 8.5, QFont.DemiBold))
            p.drawText(q, Qt.AlignCenter, self.flash)
        p.end()
