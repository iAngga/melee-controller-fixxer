"""Main window parts: visual notch editor, stick health page, snapback advice."""
import math
import os
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from . import gui_qt as g, theme as T
from .engine import SETTINGS, SI
from .gate import gate_radius, rim_angle_for_x, rim_angle_for_y
from .health import StickHealth, advise, recent_leaks

# toggle, value, label, upper half?, kind ("y" = exact height, "x" = exact width, "a" = angle)
HANDLES = [("notch_ffs", "ffs_x", "Steep firefox", True, "x"), ("notch_ff", "ff_ang", "Low firefox", True, "a"),
           ("notch_wd", "wd_y", "Max wavedash", False, "y"), ("notch_sd", "sd_y", "Shield drop", False, "y"),
           ("notch_md", "md_x", "Min wavedash", False, "x"), ("notch_cust", "notch_ang", "Custom", False, "a")]


class NotchEditor(QWidget):
    """Drag a notch along the rim. Double-click turns it on or off. Left and right always mirror."""

    def __init__(self, win):
        super().__init__()
        self.w = win
        self.drag = None
        self.setMinimumHeight(304)
        self.setMouseTracking(True)
        self.setToolTip("Drag a dot along the rim to adjust; double-click to toggle on or off")

    def geo(self):
        pad_x = 112 if self.width() >= 420 else 86
        r = min(self.width() / 2.0 - pad_x, self.height() / 2.0 - 24.0)
        return self.width() / 2.0, self.height() / 2.0, max(56.0, r)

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
        if e.button() != Qt.LeftButton:
            self.drag = None
            return
        hit = self.hit(e.position())
        if hit and self.w.locked():
            self.w.guard_unlocked("edit notches")
            self.drag = None
            return
        self.drag = hit
        self.moved = False

    def mouseMoveEvent(self, e):
        if not self.drag:
            self.setCursor(Qt.OpenHandCursor if (not self.w.locked() and self.hit(e.position())) else Qt.ArrowCursor)
            return
        h = self.drag
        if self.w.S(h[0]) < 0.5 or self.w.locked():
            return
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
            if not self.w.guard_unlocked("toggle notches"):
                return
            self.w.push_undo()
            on = self.w.S(h[0]) < 0.5
            self.w.set(h[0], int(on))
            if on:
                self.w.set("notch_on", 1)
            self.w.sync_ui()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.DEEP))
        p.setPen(QPen(QColor(T.LINE), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 8, 8)

        cx, cy, r = self.geo()
        pts = [QPointF(cx + r * self.rim(i * 5) * math.cos(math.radians(i * 5)),
                       cy - r * self.rim(i * 5) * math.sin(math.radians(i * 5))) for i in range(72)]
        p.setPen(QPen(QColor("#6b707d"), 2.0))
        p.setBrush(QColor(T.GC_WELL))
        p.drawPolygon(QPolygonF(pts))

        p.save()
        clip = QPainterPath()
        clip.addPolygon(QPolygonF(pts))
        p.setClipPath(clip)
        dz = T.DZ_MELEE * r
        band = QColor(T.FG_SEC)
        band.setAlpha(22)
        p.setPen(Qt.NoPen)
        p.setBrush(band)
        p.drawRect(QRectF(cx - dz, cy - r, 2 * dz, 2 * r))
        p.drawRect(QRectF(cx - r, cy - dz, 2 * r, 2 * dz))
        p.restore()

        p.setPen(QPen(QColor("#23252a"), 1))
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))

        # Live stick indicator
        s = self.w.state
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.OUT))
        p.drawEllipse(QPointF(cx + s[SI["olx"]] * r, cy - s[SI["oly"]] * r), 4.5, 4.5)

        p.setFont(QFont("Segoe UI", 8))
        master = self.w.S("notch_on") >= 0.5
        # Collect right-side labels and space them vertically so labels never collide
        placed = []
        for h in HANDLES:
            on = self.w.S(h[0]) >= 0.5 and master
            col = QColor(T.GOLD if on else "#454852")
            right, left = self.points(h)
            dots = [right, left]
            if h[0] == "notch_cust" and on:
                # Custom notch applies in all 4 quadrants: draw subtle mirrored upper markers too
                a = math.radians(self.angle(h))
                rr = r * self.rim(self.angle(h))
                for m in (1, -1):
                    p.setPen(QPen(col, 1.4, Qt.DashLine))
                    p.setBrush(QColor(T.DEEP))
                    p.drawEllipse(QPointF(cx + m * rr * math.cos(a), cy - rr * math.sin(a)), 5, 5)
            for q in dots:
                p.setPen(QPen(col, 1.8))
                p.setBrush(col if on else QColor(T.DEEP))
                p.drawEllipse(q, 6.5, 6.5)
            v = self.w.S(h[1])
            val = f"{v:.0f}°" if h[4] == "a" else f"{v * 80:.1f}u"
            txt = f"{h[2]} {val}" if on else f"{h[2]} (off)"
            placed.append([right.y(), right.x(), txt, on])

        placed.sort(key=lambda item: item[0])
        min_gap = 15.0
        for i in range(1, len(placed)):
            if placed[i][0] - placed[i - 1][0] < min_gap:
                placed[i][0] = placed[i - 1][0] + min_gap
        label_x = min(self.width() - 102, cx + r + 14)
        for ly, rx, txt, on in placed:
            p.setPen(QColor(T.FG if on else T.DIM))
            p.drawText(QRectF(max(rx + 11, label_x), ly - 7, self.width() - max(rx + 11, label_x) - 6, 16),
                       Qt.AlignLeft | Qt.AlignVCenter, txt)
        p.end()


class StickMixin:
    # ---------- notch editor ----------
    def notch_card(self):
        c, cl = g.card("Notch editor",
                       "Drag a gold marker along the rim to tune both sides together; double-click to toggle; Ctrl+Z undoes")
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
        w, lay, _ = self.page("Stick health",
                              "Tracks resting drift and weakest outer reach quietly while you play so wear shows up early")
        c, cl = g.card("Current status")
        self.health_lbl = g.label("", wrap=True)
        cl.addWidget(self.health_lbl)
        cl.addWidget(g.button("Open calibration", lambda: self.setup_tabs.setCurrentIndex(1)))
        lay.addWidget(c)
        c, cl = g.card("Daily trend", "Green = weakest direction reach (higher is better) · Red = resting center drift (lower is better)")
        self.health_chart = g.HistoryChart({"Drift": T.WARN, "Reach": T.OK})
        cl.addWidget(self.health_chart)
        lay.addWidget(c)
        lay.addStretch()
        self.refresh_health()
        return w

    def refresh_health(self):
        if not hasattr(self, "health_lbl"):
            return
        ok, text = self.health.verdict(self.S("center_dz"), self.S("reach"))
        self.health_lbl.setText(text)
        self.health_lbl.setStyleSheet(f"color:{T.FG if ok else T.WARN};")
        self.health_chart.series = self.health.series()
        self.health_chart.update()

    # ---------- snapback advice ----------
    def advice_card(self):
        c, cl = g.card("Snapback log advisor",
                       "Checks recent snapback leaks from your sessions and proposes tighter filter parameters when needed")
        self.adv_lbl = g.label("Run a check after a few Slippi games to verify your filter margin", "dim", True)
        cl.addWidget(self.adv_lbl)
        cl.addWidget(g.button("Check recent games", self.advice_run))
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
        self.adv_apply.setEnabled(not self.locked())
        self.adv_apply.setText("Apply: " + ", ".join(
            f"{SETTINGS[k][3].split(' (')[0].lower()} {self.S(k):g} → {v:g}" for k, v in self.adv_changes.items()))
        return self.adv_changes

    def advice_apply(self):
        if not self.guard_unlocked("apply snapback advice"):
            return
        self.push_undo()
        for k, v in self.adv_changes.items():
            self.set(k, v)
        self.sync_ui()
        self.adv_apply.hide()
        self.adv_lbl.setText("Applied — play a few games and check again")
