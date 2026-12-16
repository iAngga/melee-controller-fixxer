"""Main window parts: visual notch editor, stick health page, snapback advice."""
import math
import os
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from . import gui_qt as g
from .engine import SETTINGS, SI
from .gate import gate_radius, rim_angle_for_x, rim_angle_for_y
from .health import StickHealth, advise, recent_leaks

# toggle, value, label, upper half?, kind ("y" = exact height, "x" = exact width, "a" = angle)
HANDLES = [("notch_ffs", "ffs_x", "Steep firefox", True, "x"), ("notch_ff", "ff_ang", "Low firefox", True, "a"),
           ("notch_wd", "wd_y", "Max wavedash", False, "y"), ("notch_sd", "sd_y", "Shield drop", False, "y"),
           ("notch_md", "md_x", "Min wavedash", False, "x"), ("notch_cust", "notch_ang", "Custom", False, "a")]


class NotchEditor(QWidget):
    """Drag a notch along the rim. Double-click turns it on or off. Both sides always mirror."""

    def __init__(self, win):
        super().__init__()
        self.w = win
        self.drag = None
        self.setMinimumHeight(320)
        self.setMouseTracking(True)
        self.setToolTip("Drag to move, double-click to turn on or off")

    def geo(self):
        r = min(self.width() / 2 - 100, self.height() / 2 - 26)
        return self.width() / 2, self.height() / 2, max(60, r)

    def rim(self, deg):
        return gate_radius(math.radians(deg), int(self.w.S("gate_mode")), self.w.S("oct_diag"))

    def angle(self, h):
        """Degrees from horizontal, 0..90."""
        v, mode, diag = self.w.S(h[1]), int(self.w.S("gate_mode")), self.w.S("oct_diag")
        return v if h[4] == "a" else (rim_angle_for_y if h[4] == "y" else rim_angle_for_x)(v, mode, diag)

    def points(self, h):
        cx, cy, r = self.geo()
        a = math.radians(self.angle(h))
        rr = r * self.rim(self.angle(h))
        s = -1 if h[3] else 1
        return [QPointF(cx + m * rr * math.cos(a), cy + s * rr * math.sin(a)) for m in (1, -1)]

    def hit(self, pos):
        best, bd = None, 18
        for h in HANDLES:
            for p in self.points(h):
                d = math.hypot(p.x() - pos.x(), p.y() - pos.y()) - (3 if self.w.S(h[0]) >= 0.5 else 0)
                if d < bd:
                    best, bd = h, d
        return best

    def mousePressEvent(self, e):
        self.drag = self.hit(e.position()) if e.button() == Qt.LeftButton else None
        self.moved = False

    def mouseMoveEvent(self, e):
        if not self.drag:
            self.setCursor(Qt.OpenHandCursor if self.hit(e.position()) else Qt.ArrowCursor)
            return
        h = self.drag
        if self.w.S(h[0]) < 0.5:
            return                                # off: double-click first
        if not self.moved:
            self.w.push_undo()
            self.moved = True
        cx, cy, _ = self.geo()
        a = math.degrees(math.atan2(abs(e.position().y() - cy), abs(e.position().x() - cx)))
        rr = self.rim(a)
        v = a if h[4] == "a" else rr * (math.sin if h[4] == "y" else math.cos)(math.radians(a))
        _d, lo, hi, _t = SETTINGS[h[1]]
        st = 0.5 if h[4] == "a" else 1 / 160
        self.w.set(h[1], min(hi, max(lo, round(v / st) * st)))
        self.w.sync_ui()

    def mouseReleaseEvent(self, _e):
        self.drag = None

    def mouseDoubleClickEvent(self, e):
        h = self.hit(e.position())
        if h:
            self.w.push_undo()
            on = self.w.S(h[0]) < 0.5
            self.w.set(h[0], int(on))
            if on:
                self.w.set("notch_on", 1)
            self.w.sync_ui()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy, r = self.geo()
        pts = [QPointF(cx + r * self.rim(i * 5) * math.cos(math.radians(i * 5)),
                       cy - r * self.rim(i * 5) * math.sin(math.radians(i * 5))) for i in range(72)]
        p.setPen(QPen(QColor("#8a8fa8"), 2.5))
        p.setBrush(QColor("#14121f"))
        p.drawPolygon(QPolygonF(pts))
        dz = g.DZ_MELEE * r
        band = QColor("#5ab4ff")
        band.setAlpha(28)
        p.setPen(Qt.NoPen)
        p.setBrush(band)
        p.drawRect(QRectF(cx - dz, cy - r * 0.9, 2 * dz, 1.8 * r))
        p.drawRect(QRectF(cx - r * 0.9, cy - dz, 1.8 * r, 2 * dz))
        s = self.w.state
        p.setBrush(QColor(g.OUT))
        p.drawEllipse(QPointF(cx + s[SI["olx"]] * r, cy - s[SI["oly"]] * r), 4, 4)
        p.setFont(QFont("Segoe UI", 8))
        master = self.w.S("notch_on") >= 0.5
        for h in HANDLES:
            on = self.w.S(h[0]) >= 0.5 and master
            col = QColor(g.GOLD if on else "#4b5168")
            right, left = self.points(h)
            for q in (right, left):
                p.setPen(QPen(col, 2))
                p.setBrush(col if on else QColor(g.BG))
                p.drawEllipse(q, 7, 7)
            v = self.w.S(h[1])
            val = f"{v:.0f}°" if h[4] == "a" else f"{v * 80:.1f}u"
            p.setPen(QColor(g.FG if on else g.DIM))
            p.drawText(QPointF(right.x() + 13, right.y() + 4), f"{h[2]} {val}" if on else f"{h[2]} (off)")
        p.end()


class StickMixin:
    # ---------- notch editor ----------
    def notch_card(self):
        c, cl = g.card("Notch editor")
        cl.addWidget(g.label("Drag a gold dot along the rim to move that notch on both sides. Double-click a dot to turn "
                             "it on or off. Ctrl+Z undoes.", "dim", True))
        self.notch_editor = NotchEditor(self)
        cl.addWidget(self.notch_editor)
        return c

    # ---------- stick health ----------
    def init_health(self):
        self.health = StickHealth(os.path.join(g.DATA, "stick_health.json"))
        self.health_next = time.time() + 60

    def health_tick(self):
        if time.time() < self.health_next:
            return
        self.health_next = time.time() + 60
        if self.health.commit(time.strftime("%Y-%m-%d")):
            self.refresh_health()

    def build_health(self):
        w, lay, _ = self.page("Stick health", "Measured quietly while you use the controller: where the stick rests "
                                              "and how far it still reaches. Slow changes mean wear.")
        c, cl = g.card("Now")
        self.health_lbl = g.label("", wrap=True)
        cl.addWidget(self.health_lbl)
        cl.addWidget(g.button("Open calibration", lambda: self.setup_tabs.setCurrentIndex(0)))
        lay.addWidget(c)
        c, cl = g.card("Per day")
        self.health_chart = g.HistoryChart({"Drift": g.WARN, "Reach": g.OK})
        cl.addWidget(self.health_chart)
        cl.addWidget(g.label("Green = reach in the weakest direction (higher is better). Red = resting distance from "
                             "center (lower is better). Both in % of full stick.", "dim", True))
        lay.addWidget(c)
        lay.addStretch()
        self.refresh_health()
        return w

    def refresh_health(self):
        ok, text = self.health.verdict(self.S("center_dz"), self.S("reach"))
        self.health_lbl.setText(text)
        self.health_lbl.setStyleSheet(f"color:{g.FG if ok else g.WARN};")
        self.health_chart.series = self.health.series()
        self.health_chart.update()

    # ---------- snapback advice ----------
    def advice_card(self):
        c, cl = g.card("Snapback check")
        self.adv_lbl = g.label("Reads the leaks from your last games and suggests filter values if they need it.",
                               "dim", True)
        cl.addWidget(self.adv_lbl)
        cl.addWidget(g.button("Check my last games", self.advice_run))
        self.adv_apply = g.button("", self.advice_apply, "primary")
        self.adv_apply.hide()
        cl.addWidget(self.adv_apply)
        return c

    def advice_run(self):
        try:
            with open(g.LOGFILE, encoding="utf-8") as f:
                lines = f.readlines()[-5000:]
        except OSError:
            lines = []
        self.adv_changes, text = advise(recent_leaks(lines), self.S("window_ms"), self.S("intent"), self.S("fast_ms"))
        self.adv_lbl.setText(text)
        self.adv_apply.setVisible(bool(self.adv_changes))
        self.adv_apply.setText("Apply: " + ", ".join(
            f"{SETTINGS[k][3].split(' (')[0].lower()} {self.S(k):g} → {v:g}" for k, v in self.adv_changes.items()))
        return self.adv_changes

    def advice_apply(self):
        self.push_undo()
        for k, v in self.adv_changes.items():
            self.set(k, v)
        self.sync_ui()
        self.adv_apply.hide()
        self.adv_lbl.setText("Applied. Play a few games, then check again.")
