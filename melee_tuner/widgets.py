"""Shared UI widgets and precision QPainter instrument views for Melee Tuner.

Contains:
- Layout/widget helpers (card, label, button, keycap, ElidedLabel, WrapCheck, WheelGuard, ValueSlider)
- PadView: Matte Jet Black GameCube hardware instrument with zero text overlap & 1/80 Melee telemetry
- GraphView: Dual-channel 2-second stick oscilloscope sampled at pixel resolution (no 8000-float copies)
- PolarView: Calibration reach polar plot
- HistoryChart: Multi-series trend chart on quiet graphite grid
"""
import math

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QSlider, QTabBar, QVBoxLayout, QWidget)

from . import icons, theme as T
from .engine import HIST, SETTINGS, SI, SKEYS
from .gate import gate_radius, notches_from
from .remap_macro import to_gc

BTN = {"A": 0x1000, "B": 0x2000, "X": 0x4000, "Y": 0x8000, "START": 0x0010,
       "LB": 0x0100, "RB": 0x0200, "UP": 0x0001, "DOWN": 0x0002, "LEFT": 0x0004, "RIGHT": 0x0008}


def card(title=None, subtitle=None):
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 16, 16, 16)
    lay.setSpacing(8)
    if title:
        h = QLabel(title)
        h.setObjectName("h2")
        lay.addWidget(h)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("dim")
        s.setWordWrap(True)
        lay.addWidget(s)
    return f, lay


def label(text, name=None, wrap=False):
    l = QLabel(text)
    if name:
        l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


def keycap(text):
    l = QLabel(text)
    l.setObjectName("keycap")
    l.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return l


class ElidedLabel(QLabel):
    """Single-line label that shrinks with ellipsis instead of forcing the window wider."""
    def __init__(self, text=""):
        super().__init__()
        self._full = text
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(0)

    def setText(self, t):
        if t != self._full:
            self._full = t
            self.setToolTip(t)
            self._elide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def _elide(self):
        QLabel.setText(self, self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(0, self.width())))


class WrapCheck(QCheckBox):
    """QCheckBox whose text word-wraps cleanly inside narrow layouts."""
    IND = 24

    def __init__(self, text=""):
        super().__init__()
        self.lbl = QLabel(text, self)
        self.lbl.setWordWrap(True)
        self.lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.lbl.setStyleSheet("background: transparent;")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)

    def setText(self, t):
        self.lbl.setText(t)
        self.updateGeometry()

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return max(22, self.lbl.heightForWidth(max(40, w - self.IND)))

    def sizeHint(self):
        return QSize(260, self.heightForWidth(260))

    def minimumSizeHint(self):
        return QSize(120, self.heightForWidth(120))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.lbl.setGeometry(self.IND, 0, max(40, self.width() - self.IND), self.height())


def reflow(grid, widgets, cols):
    """Re-place widgets in a QGridLayout with `cols` columns."""
    for w in widgets:
        grid.removeWidget(w)
    for i, w in enumerate(widgets):
        grid.addWidget(w, i // cols, i % cols)
    for c in range(max(cols, 4)):
        grid.setColumnStretch(c, 1 if c < cols else 0)


def button(text, cb, kind=None, icon_name=None):
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    if icon_name:
        col = T.PRIMARY_FG if kind == "primary" else (T.WARN if kind == "danger" else T.FG_SEC)
        b.setIcon(icons.make_icon(icon_name, 16, col, col))
        b.setIconSize(QSize(15, 15))
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(cb)
    return b


class WheelGuard(QObject):
    """Scrolling a page must never accidentally change a slider, dropdown, or tab under the cursor."""
    def eventFilter(self, obj, e):
        if e.type() == QEvent.Wheel:
            area = obj.parentWidget()
            while area is not None and not isinstance(area, QScrollArea):
                area = area.parentWidget()
            if area is not None:
                QApplication.sendEvent(area.verticalScrollBar(), e)
            e.accept()
            return True
        return False

    def protect(self, root):
        for cls in (QSlider, QComboBox, QTabBar):
            for w in root.findChildren(cls):
                w.installEventFilter(self)


class ValueSlider(QSlider):
    pressedBefore = Signal()
    doubleClicked = Signal()

    def mousePressEvent(self, e):
        self.pressedBefore.emit()
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        self.doubleClicked.emit()


def step_of(k):
    lo, hi = SETTINGS[k][1], SETTINGS[k][2]
    if k in ("wd_y", "sd_y", "md_x", "ffs_x"):
        return 1 / 80
    if k == "gate_mode" or (hi > 2 and k != "notch_ang"):
        return 1
    return 0.01


def fmt(k, v):
    if k in ("wd_y", "sd_y", "md_x", "ffs_x"):
        return f"{v:.4f} ({round(v * 80)}u)"
    if k in ("window_ms", "fast_ms", "laser_side"):
        return f"{v:.0f} ms"
    if k in ("snap_deg", "csnap_deg", "ff_ang", "notch_ang", "notch_snap"):
        return f"{v:g}°"
    if k == "jumpsquat":
        return f"{v:.0f}f"
    return f"{v:g}"


# ---------------------------------------------------------------- precision QPainter instrument views

class PadView(QWidget):
    """Matte Jet Black GameCube hardware instrument with clean Melee 1/80 telemetry and zero overlap."""

    def __init__(self, win):
        super().__init__()
        self.w = win
        self.small = False
        self.setMinimumHeight(140)

    def S(self, k):
        return self.w.settings[SKEYS.index(k)]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.CARD))

        # Dedicated telemetry strip at bottom when tall enough, so controller geometry never collides with text
        show_telemetry = self.height() >= 220 and self.width() >= 280
        tele_h = 46 if show_telemetry else 0
        draw_h = max(60, self.height() - tele_h)

        # Virtual coordinate box tightly bounding the controller silhouette: x 54..706, y 16..376
        VW, VH, X0, Y0 = 656.0, 362.0, 52.0, 14.0
        k = min(self.width() / VW, draw_h / VH)
        self.small = k < 0.56
        p.save()
        p.translate((self.width() - VW * k) / 2.0 - X0 * k, (draw_h - VH * k) / 2.0 - Y0 * k)
        p.scale(k, k)

        s = self.w.state
        cx = 380.0
        b = to_gc(int(s[SI["obuttons"]]))

        # --- Shoulder triggers (L / R) ---
        for side, rk, ok_, x0, flip in (("L", "rlt", "olt", cx - 296, False),
                                        ("R", "rrt", "ort", cx + 136, True)):
            sh = QPainterPath()
            sh.addRoundedRect(QRectF(x0, 22, 160, 28), 10, 10)
            p.setPen(QPen(QColor(T.GC_RIM), 1.5))
            p.setBrush(QColor(T.GC_WELL))
            p.drawPath(sh)
            # Raw (thin top bar) and Filtered output (main lower bar)
            for frac, col, y0, h in ((s[SI[rk]], T.RAW, 25, 6), (s[SI[ok_]], T.OUT, 34, 13)):
                w_ = 150.0 * max(0.0, min(1.0, frac))
                if w_ > 0.5:
                    xx = x0 + 155.0 - w_ if flip else x0 + 5.0
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(col))
                    p.drawRoundedRect(QRectF(xx, y0, w_, h), 3, 3)
            # Full-press threshold tick
            full = self.S("trig_full")
            xf = x0 + 155.0 - 150.0 * full if flip else x0 + 5.0 + 150.0 * full
            p.setPen(QPen(QColor(T.WARN), 1.8))
            p.drawLine(QPointF(xf, 20), QPointF(xf, 52))
            p.setPen(QColor(T.FG_SEC))
            p.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
            p.drawText(QRectF(x0 - 26 if not flip else x0 + 164, 21, 22, 28), Qt.AlignCenter, side)

        # --- Matte Jet Black GameCube body silhouette ---
        body = QPainterPath()
        body.addRoundedRect(QRectF(cx - 236, 66, 472, 192), 88, 88)
        for sx in (-1, 1):
            grip = QPainterPath()
            grip.addEllipse(QRectF(-74, -120, 148, 240))
            tr = QTransform()
            tr.translate(cx + sx * 212, 250)
            tr.rotate(-18 * sx)
            body = body.united(tr.map(grip))
        body = body.simplified()
        p.setPen(QPen(QColor(T.GC_RIM), 2.0))
        p.setBrush(QColor(T.GC_BODY))
        p.drawPath(body)

        # Subtle hardware contour highlight (flat neutral tone shift, no glow)
        p.setPen(QPen(QColor("#2c2e35"), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(cx - 214, 78, 428, 166), 74, 74)

        # --- Z shoulder button (muted indigo-slate hardware key) ---
        z_on = bool(b & BTN["RB"])
        p.setPen(QPen(QColor(T.GC_Z if z_on else T.GC_RIM), 1.5))
        p.setBrush(QColor(T.GC_Z) if z_on else QColor("#252836"))
        p.drawRoundedRect(QRectF(cx + 162, 56, 72, 16), 5, 5)
        p.setPen(QColor(T.FG if z_on else T.FG_SEC))
        p.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
        p.drawText(QRectF(cx + 162, 56, 72, 16), Qt.AlignCenter, "Z")

        # --- LB walk modifier tab ---
        lb_on = bool(b & BTN["LB"])
        p.setPen(QPen(QColor(T.OUT if lb_on else T.GC_RIM), 1.2))
        p.setBrush(QColor(T.OUT) if lb_on else QColor(T.GC_WELL))
        p.drawRoundedRect(QRectF(cx - 234, 56, 60, 16), 5, 5)
        p.setPen(QColor(T.DEEP if lb_on else T.DIM))
        p.setFont(QFont("Segoe UI", 7.5, QFont.DemiBold))
        p.drawText(QRectF(cx - 234, 56, 60, 16), Qt.AlignCenter, "LB")

        # --- Start button (center) ---
        st_on = bool(b & BTN["START"])
        p.setPen(QPen(QColor(T.FG if st_on else T.GC_RIM), 1.5))
        p.setBrush(QColor(T.FG) if st_on else QColor(T.GC_WELL))
        p.drawEllipse(QPointF(cx, 162), 10, 10)

        # --- Face buttons: Emerald A, Crimson B, Titanium X & Y ---
        def face(c, rx, ry, rot, on, col, text, fs=11):
            p.save()
            p.translate(c)
            p.rotate(rot)
            qc = QColor(col)
            fill = qc if on else QColor(qc.red() // 4 + 14, qc.green() // 4 + 14, qc.blue() // 4 + 16)
            edge = qc.lighter(120) if on else qc.darker(140)
            p.setPen(QPen(edge, 1.8))
            p.setBrush(fill)
            p.drawEllipse(QPointF(0, 0), rx, ry)
            p.restore()
            p.setPen(QColor(T.DEEP if (on and text in ("A", "X", "Y")) else T.FG))
            p.setFont(QFont("Segoe UI", fs + (3 if self.small else 0), QFont.DemiBold))
            p.drawText(QRectF(c.x() - 22, c.y() - 22, 44, 44), Qt.AlignCenter, text)

        face(QPointF(cx + 196, 162), 32, 32, 0, b & BTN["A"], T.GC_A, "A", 13)
        face(QPointF(cx + 138, 208), 19, 19, 0, b & BTN["B"], T.GC_B, "B", 10)
        face(QPointF(cx + 248, 148), 13, 29, -18, b & BTN["X"], T.GC_XY, "X", 9)
        face(QPointF(cx + 190, 104), 29, 12, -12, b & BTN["Y"], T.GC_XY, "Y", 9)

        # --- D-pad (recessed hardware cross) ---
        dc = QPointF(cx - 114, 286)
        for name, dx, dy in (("UP", 0, -15), ("DOWN", 0, 15), ("LEFT", -15, 0), ("RIGHT", 15, 0)):
            on = bool(b & BTN[name])
            p.setPen(QPen(QColor(T.OUT if on else T.GC_RIM), 1.2))
            p.setBrush(QColor(T.OUT) if on else QColor(T.GC_WELL))
            p.drawRoundedRect(QRectF(dc.x() + dx - 8.5, dc.y() + dy - 8.5, 17, 17), 3, 3)
        p.setBrush(QColor(T.GC_WELL))
        p.setPen(Qt.NoPen)
        p.drawRect(QRectF(dc.x() - 8.5, dc.y() - 8.5, 17, 17))

        # --- Sticks: Main stick & Amber C-stick (NO overlapping text labels inside body!) ---
        self._draw_stick(p, cx - 190, 166, 70, (s[SI["rlx"]], s[SI["rly"]]), (s[SI["olx"]], s[SI["oly"]]),
                         zones=True, tint=None)
        self._draw_stick(p, cx + 112, 292, 46, (s[SI["rrx"]], s[SI["rry"]]), (s[SI["orx"]], s[SI["ory"]]),
                         zones=False, tint=T.GOLD)
        p.restore()

        # --- Dedicated non-overlapping Melee 1/80 coordinate telemetry bar at bottom ---
        if show_telemetry:
            olx, oly = s[SI["olx"]], s[SI["oly"]]
            rlx, rly = s[SI["rlx"]], s[SI["rly"]]
            orx, ory = s[SI["orx"]], s[SI["ory"]]
            y0 = self.height() - tele_h + 4
            p.setPen(QPen(QColor(T.LINE), 1))
            p.drawLine(QPointF(8, y0), QPointF(self.width() - 8, y0))

            mono = QFont("Cascadia Mono", 8)
            mono.setStyleHint(QFont.Monospace)
            p.setFont(mono)

            # Row 1: Main stick filtered (with exact Melee /80 units) vs raw
            ux, uy = round(olx * 80), round(oly * 80)
            p.setPen(QColor(T.OUT))
            p.drawText(QRectF(10, y0 + 5, self.width() - 20, 16), Qt.AlignLeft | Qt.AlignVCenter,
                       f"Main out {olx:+.2f}, {oly:+.2f}  ({ux:+d}u, {uy:+d}u)")
            p.setPen(QColor(T.DIM))
            p.drawText(QRectF(10, y0 + 5, self.width() - 20, 16), Qt.AlignRight | Qt.AlignVCenter,
                       f"raw {rlx:+.2f}, {rly:+.2f}")

            # Row 2: C-stick + deadzone / smash reference
            p.setPen(QColor(T.GOLD))
            p.drawText(QRectF(10, y0 + 23, self.width() - 20, 16), Qt.AlignLeft | Qt.AlignVCenter,
                       f"C-stick  {orx:+.2f}, {ory:+.2f}")
            p.setPen(QColor(T.DIM))
            p.drawText(QRectF(10, y0 + 23, self.width() - 20, 16), Qt.AlignRight | Qt.AlignVCenter,
                       "DZ 23u · Dash 64u (0.80)")
        p.end()

    def _draw_stick(self, p, cx, cy, r, raw, out, zones=True, tint=None):
        gm, gd = int(round(self.S("gate_mode"))), self.S("oct_diag")
        pts = [QPointF(cx + r * gate_radius(math.radians(i * 5), gm, gd) * math.cos(math.radians(i * 5)),
                       cy - r * gate_radius(math.radians(i * 5), gm, gd) * math.sin(math.radians(i * 5)))
               for i in range(72)]
        p.setPen(QPen(QColor(tint or "#6b707d"), 2.0))
        p.setBrush(QColor(T.GC_WELL))
        p.drawPolygon(QPolygonF(pts))

        if zones:
            p.save()
            clip = QPainterPath()
            clip.addPolygon(QPolygonF(pts))
            p.setClipPath(clip)
            dz = T.DZ_MELEE * r
            # Subtle neutral deadzone cross bands (12-22% opacity — legible without visual noise)
            ax, ay = abs(out[0]) < T.DZ_MELEE, abs(out[1]) < T.DZ_MELEE
            band_x = QColor(T.FG_SEC)
            band_x.setAlpha(34 if ax else 18)
            band_y = QColor(T.FG_SEC)
            band_y.setAlpha(34 if ay else 18)
            p.setPen(Qt.NoPen)
            p.setBrush(band_x)
            p.drawRect(QRectF(cx - dz, cy - r, 2 * dz, 2 * r))
            p.setBrush(band_y)
            p.drawRect(QRectF(cx - r, cy - dz, 2 * r, 2 * dz))

            # 0.80 (64u) dash/smash threshold hairlines
            p.setPen(QPen(QColor("#3c404a"), 1, Qt.DashLine))
            for v in (-0.8, 0.8):
                p.drawLine(QPointF(cx + v * r, cy - r), QPointF(cx + v * r, cy + r))
                p.drawLine(QPointF(cx - r, cy - v * r), QPointF(cx + r, cy - v * r))
            p.restore()

            # Virtual notch rim markers in hardware gold
            if self.S("notch_on") >= 0.5:
                p.setPen(QPen(QColor(T.GOLD), 2.2, Qt.SolidLine, Qt.RoundCap))
                for n, _ty in notches_from(self.S):
                    th = math.radians(n)
                    gr = gate_radius(th, gm, gd)
                    p.drawLine(QPointF(cx + r * 0.78 * math.cos(th), cy - r * 0.78 * math.sin(th)),
                               QPointF(cx + r * gr * math.cos(th), cy - r * gr * math.sin(th)))

            # Firefox trainer target vector
            tr = self.w.trainer
            if tr.active and tr.ff_target is not None and not tr.ff_wait:
                th = math.radians(tr.ff_target)
                p.setPen(QPen(QColor(T.WARN), 3.0, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(cx, cy), QPointF(cx + r * math.cos(th), cy - r * math.sin(th)))

        # Center crosshair hairlines
        p.setPen(QPen(QColor("#24262c"), 1))
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))

        # Raw (open amber-orange ring) and Filtered output (crisp solid cyan dot, no bloom glow)
        rp = QPointF(cx + raw[0] * r, cy - raw[1] * r)
        op = QPointF(cx + out[0] * r, cy - out[1] * r)
        p.setPen(QPen(QColor(T.RAW), 1.2))
        p.drawLine(QPointF(cx, cy), rp)
        p.setPen(QPen(QColor(T.RAW), 1.8))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(rp, 8, 8)

        p.setPen(QPen(QColor(T.DEEP), 1.5))
        p.setBrush(QColor(tint or T.OUT))
        p.drawEllipse(op, 6, 6)


class GraphView(QWidget):
    """Dual-channel 2-second stick oscilloscope. Samples directly at pixel step (zero 8000-float copy)."""

    def __init__(self, win):
        super().__init__()
        self.w = win
        self.setMinimumHeight(104)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor(T.DEEP))
        p.setPen(QPen(QColor(T.LINE), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, W - 1, H - 1), 8, 8)

        h = self.w.hist
        i0 = self.w.hidx.value
        pad_x = 8.0
        plot_w = max(1.0, W - pad_x * 2)
        half = (H - 36.0) / 2.0
        step = max(1, HIST // max(int(plot_w), 1))

        lbl_font = QFont("Segoe UI", 8)
        mono_font = QFont("Cascadia Mono", 7.5)
        for row, (ri, oi, name) in enumerate(((0, 1, "Main stick X"), (2, 3, "Main stick Y"))):
            top = 20.0 + row * (half + 12.0)
            mid = top + half / 2.0

            p.setFont(lbl_font)
            p.setPen(QColor(T.FG_SEC))
            p.drawText(QPointF(pad_x, top - 5), f"{name} · 2 s")
            p.setFont(mono_font)
            p.setPen(QColor(T.DIM))
            p.drawText(QRectF(pad_x, top - 15, plot_w, 12), Qt.AlignRight | Qt.AlignVCenter, "±23u DZ  ±64u Dash")

            # Center zero line + deadzone / smash reference grid
            p.setPen(QPen(QColor("#23252a"), 1))
            p.drawLine(QPointF(pad_x, mid), QPointF(W - pad_x, mid))
            for v, col in ((0.2875, "#282a30"), (-0.2875, "#282a30"), (0.8, "#343740"), (-0.8, "#343740")):
                y = mid - v * (half * 0.46)
                p.setPen(QPen(QColor(col), 1, Qt.DashLine))
                p.drawLine(QPointF(pad_x, y), QPointF(W - pad_x, y))

            for idx, col, lw in ((ri, T.RAW, 1.3), (oi, T.OUT, 1.7)):
                path = QPainterPath()
                first = True
                scale_x = plot_w / HIST
                scale_y = half * 0.46
                for j in range(0, HIST, step):
                    kk = (i0 + j) % HIST
                    pt = QPointF(pad_x + j * scale_x, mid - h[kk * 4 + idx] * scale_y)
                    if first:
                        path.moveTo(pt)
                        first = False
                    else:
                        path.lineTo(pt)
                p.setPen(QPen(QColor(col), lw))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
        p.end()


class PolarView(QWidget):
    """Calibration result: max reach per angle vs the unit circle."""

    def __init__(self):
        super().__init__()
        self.data = None
        self.live = []
        self.setMinimumHeight(200)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.DEEP))
        p.setPen(QPen(QColor(T.LINE), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 8, 8)

        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        r = min(self.width(), self.height()) / 2.0 - 16.0
        p.setPen(QPen(QColor(T.LINE_STRONG), 1, Qt.DashLine))
        p.drawEllipse(c, r, r)
        p.drawEllipse(c, r * 0.5, r * 0.5)
        p.setPen(QPen(QColor("#23252a"), 1))
        p.drawLine(QPointF(c.x() - r, c.y()), QPointF(c.x() + r, c.y()))
        p.drawLine(QPointF(c.x(), c.y() - r), QPointF(c.x(), c.y() + r))

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.RAW))
        for x, y in self.live[-400:]:
            p.drawEllipse(QPointF(c.x() + x * r, c.y() - y * r), 1.6, 1.6)
        if self.data:
            n = len(self.data)
            pts = [QPointF(c.x() + v * r * math.cos(math.radians((i + 0.5) * 360 / n)),
                           c.y() - v * r * math.sin(math.radians((i + 0.5) * 360 / n)))
                   for i, v in enumerate(self.data) if v > 0]
            if len(pts) >= 3:
                p.setPen(QPen(QColor(T.OUT), 1.8))
                fill = QColor(T.OUT)
                fill.setAlpha(36)
                p.setBrush(fill)
                p.drawPolygon(QPolygonF(pts))
        p.end()


class HistoryChart(QWidget):
    """Multi-series trend chart on a quiet graphite grid with mono labels."""
    COLORS = {
        "Wavedash": T.OUT,
        "Shield drop": T.GOLD,
        "Dashback": T.OK,
        "L-cancel": "#7ea8f8",
        "Ledgedash": "#e8843c",
        "Pivot laser": "#e56b8c",
        "Firefox angle": "#b59bf0",
        "Tilt / smash": T.FG_SEC,
    }

    def __init__(self, colors=None):
        super().__init__()
        self.colors = colors or self.COLORS
        self.series = {}
        self.setMinimumHeight(176)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor(T.DEEP))
        p.setPen(QPen(QColor(T.LINE), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, W - 1, H - 1), 8, 8)

        l, t, r, b = 40, 14, 14, 24
        mono = QFont("Cascadia Mono", 8)
        p.setFont(mono)
        for pct in (0, 50, 100):
            y = t + (H - t - b) * (1 - pct / 100.0)
            p.setPen(QColor(T.DIM))
            p.drawText(QRectF(4, y - 7, 30, 14), Qt.AlignRight | Qt.AlignVCenter, f"{pct}%")
            p.setPen(QPen(QColor(T.LINE), 1, Qt.DashLine))
            p.drawLine(QPointF(l, y), QPointF(W - r, y))

        days = sorted({d for ser in self.series.values() for d, _, _ in ser})
        if not days:
            p.setFont(QFont("Segoe UI", 9))
            p.setPen(QColor(T.DIM))
            p.drawText(QRectF(l, t, W - l - r, H - t - b), Qt.AlignCenter,
                       "No history yet · results save every minute while practicing")
            p.end()
            return

        xs = {d: l + (W - l - r) * (i / max(1, len(days) - 1)) for i, d in enumerate(days)}
        for name, ser in self.series.items():
            if not ser:
                continue
            col = QColor(self.colors.get(name, T.FG))
            path = QPainterPath()
            for i, (d, pct, _n) in enumerate(ser):
                pt = QPointF(xs[d], t + (H - t - b) * (1 - pct / 100.0))
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawEllipse(pt, 3.0, 3.0)
            p.setPen(QPen(col, 1.8))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)

        p.setFont(mono)
        p.setPen(QColor(T.DIM))
        p.drawText(QPointF(l, H - 7), days[0][5:])
        if len(days) > 1:
            p.drawText(QRectF(l, H - 18, W - l - r, 14), Qt.AlignRight | Qt.AlignVCenter, days[-1][5:])
        p.end()
