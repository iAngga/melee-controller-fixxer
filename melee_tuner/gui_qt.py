"""Melee Controller Tuner - Qt (PySide6) GUI.

The input engine runs in its own process (engine.py); this window only shows state and
edits shared settings, so the GUI framework never sits in the input path.
"""
import json
import math
import multiprocessing as mp
import os
import queue
import subprocess
from struct import error as struct_error
import sys
import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QPointF, QRectF, Signal, QSize
from PySide6.QtGui import (QAction, QColor, QFont, QIcon, QKeySequence, QPainter, QPainterPath,
                           QPen, QPixmap, QPolygonF, QShortcut, QBrush, QTransform)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMenu,
                               QPushButton, QRadioButton, QScrollArea, QSizePolicy, QSlider,
                               QSplitter, QSystemTrayIcon, QTabWidget, QVBoxLayout, QWidget,
                               QInputDialog, QMessageBox, QFileDialog, QTableWidget, QTableWidgetItem,
                               QHeaderView, QAbstractItemView, QStackedWidget, QTabBar)

from . import autostart, dolphin, legality, share, slp, snaptune
from .obs_server import InputDisplayServer, PORT as OBS_PORT
from .calibration import analyze_center, analyze_spin
from .characters import JUMPSQUAT, CharacterStore, ComboWatcher, starter_overrides
from .engine import BAT_TYPES, HIST, SETTINGS, SI, SKEYS, engine_main
from .gate import GATE_NAMES, NOTCH_PRESETS, gate_radius, notches_from
from .remap_macro import (BITS, LT_FULL, MACRO_SH, MACRO_WD, REMAP_LEN, RT_FULL,
                          GC_FACE, default_remap, to_gc)
from .trainer import Trainer, TrainerHistory, show_angle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
LOGDIR = os.path.join(DATA, "logs")
EXPORTS = os.path.join(ROOT, "exports")
PROFILE = os.path.join(DATA, "profile.json")
APPCFG = os.path.join(DATA, "app.json")
LOGFILE = os.path.join(LOGDIR, "tuner.log")
for _d in (DATA, LOGDIR, EXPORTS):
    os.makedirs(_d, exist_ok=True)

BG, PANEL, CARD, LINE = "#0f1117", "#161922", "#1e2230", "#2a3042"
FG, DIM, ACCENT = "#e8eaf0", "#8a90a2", "#7c6cff"
DZ_MELEE = 0.2875
RAW, OUT, WARN, OK, GOLD = "#ff8a3d", "#36d6e7", "#ff5a60", "#46c37b", "#e2b93b"

BTN = {"A": 0x1000, "B": 0x2000, "X": 0x4000, "Y": 0x8000, "START": 0x0010,
       "LB": 0x0100, "RB": 0x0200, "UP": 0x0001, "DOWN": 0x0002, "LEFT": 0x0004, "RIGHT": 0x0008}

GROUPS = [("Snapback filter", ["filter_on", "window_ms", "intent", "fast_ms", "cfilter_on"]),
          ("Stick shaping", ["center_dz", "snap_deg", "csnap_deg", "reach"]),
          ("Gate", ["gate_mode", "oct_diag"]),
          ("Notches", ["notch_on", "_presets", "notch_snap", "notch_diag", "notch_wd", "wd_y",
                       "notch_md", "md_x", "notch_sd", "sd_y", "notch_ff", "ff_ang", "notch_ffs", "ffs_x", "notch_cust", "notch_ang"]),
          ("Triggers & rumble", ["trig_full", "trig_dead", "rumble"]),
          ("Laser assist (Falco / Fox)", ["laser_on", "laser_side"]),
          ("Controller hotkeys", ["hotkeys", "_hotkey_help"]),
          ("Macros (banned in tournament / ranked)", ["macro_on", "jumpsquat"])]
PRESET_CYCLE = list(NOTCH_PRESETS) + ["Off"]

QSS = f"""
* {{ font-family: 'Segoe UI'; font-size: 10pt; color: {FG}; }}
QMainWindow, QWidget#root {{ background: {BG}; }}
QWidget#panel, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {PANEL}; }}
QFrame#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; }}
QFrame#card QLabel, QFrame#card QCheckBox, QFrame#card QRadioButton {{ background: transparent; }}
QLabel#h1 {{ font-size: 15pt; font-weight: 700; color: white; }}
QLabel#h2 {{ font-size: 9pt; font-weight: 700; color: {ACCENT}; letter-spacing: 1px; }}
QLabel#dim {{ color: {DIM}; font-size: 9pt; }}
QLabel#val {{ background: {BG}; color: {OUT}; font-family: Consolas; font-weight: 700;
             border-radius: 5px; padding: 1px 7px; }}
QLabel#brand {{ color: {ACCENT}; font-size: 13pt; font-weight: 800; }}
QLabel#banner {{ background: {WARN}; color: white; font-weight: 700; padding: 8px; border-radius: 8px; }}
QPushButton {{ background: {LINE}; border: none; border-radius: 8px; padding: 7px 14px; font-weight: 600; }}
QPushButton:hover {{ background: #3a4258; }}
QPushButton:pressed {{ background: #222838; }}
QPushButton#primary {{ background: {ACCENT}; color: white; }}
QPushButton#primary:hover {{ background: #9387ff; }}
QPushButton#danger {{ background: #3a1f25; color: #ff9da1; }}
QPushButton#danger:hover {{ background: #552a33; }}
QPushButton#chip {{ background: {BG}; padding: 5px 8px; font-size: 9pt; border: 1px solid {LINE}; }}
QPushButton#chip:hover {{ border-color: {ACCENT}; }}
QPushButton#seg {{ background: {BG}; color: {DIM}; padding: 6px; }}
QPushButton#seg:checked {{ background: {ACCENT}; color: white; }}
QSlider::groove:horizontal {{ height: 6px; background: {BG}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: white; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QSlider::handle:horizontal:hover {{ background: {OUT}; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; }}
QCheckBox::indicator {{ border: 2px solid {LINE}; border-radius: 4px; background: {BG}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QRadioButton::indicator {{ border: 2px solid {LINE}; border-radius: 9px; background: {BG}; }}
QRadioButton::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QComboBox {{ background: {BG}; color: white; border: 1px solid {LINE}; border-radius: 6px; padding: 4px 8px; }}
QComboBox:hover {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {CARD}; color: white; selection-background-color: {ACCENT}; }}
QTabWidget::pane {{ border: none; background: {PANEL}; border-radius: 10px; }}
QTabBar::tab {{ background: transparent; color: {DIM}; padding: 8px 8px; font-weight: 700; }}
QTabBar::tab:selected {{ color: white; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: white; }}
QListWidget {{ background: {BG}; border: none; border-radius: 8px; font-family: Consolas; font-size: 10pt; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QPushButton#chip:checked {{ background: {ACCENT}; color: white; }}
QScrollBar:vertical {{ background: transparent; width: 9px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 9px; }}
QScrollBar::handle:horizontal {{ background: {LINE}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QListWidget#nav {{ background: {PANEL}; border-radius: 12px; padding: 8px; font-family: 'Segoe UI';
                  font-size: 11pt; font-weight: 600; outline: none; }}
QListWidget#nav::item {{ padding: 11px 12px; border-radius: 8px; color: {DIM}; margin: 2px 0; }}
QListWidget#nav::item:hover {{ background: {CARD}; color: white; }}
QListWidget#nav::item:selected {{ background: {ACCENT}; color: white; }}
QPushButton#mode {{ background: {BG}; color: {DIM}; padding: 6px 14px; border-radius: 0; }}
QPushButton#mode:checked {{ background: {ACCENT}; color: white; }}
QFrame#stat {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 12px; }}
QLabel#big {{ font-size: 17pt; font-weight: 800; color: white; background: transparent; }}
QMenu {{ background: {CARD}; border: 1px solid {LINE}; }}
QMenu::item:selected {{ background: {ACCENT}; }}
"""


def toast(title, text):
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
          "ContentType = WindowsRuntime] > $null;"
          "$t=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
          "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
          "$n=$t.GetElementsByTagName('text');"
          "$n.Item(0).AppendChild($t.CreateTextNode($env:T_TITLE)) > $null;"
          "$n.Item(1).AppendChild($t.CreateTextNode($env:T_TEXT)) > $null;"
          "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
          "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe')"
          ".Show([Windows.UI.Notifications.ToastNotification]::new($t))")
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-Command", ps],
                         env=dict(os.environ, T_TITLE=title, T_TEXT=text), creationflags=0x08000000)
    except OSError:
        pass


def shine_pixmap(size=64, glow=True):
    """Original 'shine' style mark: glowing hexagon with a six-point star."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = size / 2

    def hexagon(r, rot=0):
        return QPolygonF([QPointF(c + r * math.cos(math.radians(rot + 60 * i)),
                                  c + r * math.sin(math.radians(rot + 60 * i))) for i in range(6)])
    if glow:
        for i, a in enumerate((40, 70)):
            col = QColor(OUT)
            col.setAlpha(a)
            p.setPen(QPen(col, size * (0.10 - 0.04 * i)))
            p.setBrush(Qt.NoBrush)
            p.drawPolygon(hexagon(size * 0.42, 30))
    fill = QColor("#1b5f8c")
    fill.setAlpha(230)
    p.setBrush(fill)
    p.setPen(QPen(QColor("#9ff3ff"), max(1.5, size * 0.045)))
    p.drawPolygon(hexagon(size * 0.42, 30))
    star = []
    for i in range(12):
        r = size * (0.30 if i % 2 == 0 else 0.13)
        a = math.radians(-90 + 30 * i)
        star.append(QPointF(c + r * math.cos(a), c + r * math.sin(a)))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#eaffff"))
    p.drawPolygon(QPolygonF(star))
    p.end()
    return pm


def app_icon():
    ic = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(shine_pixmap(sz, glow=sz >= 32))
    return ic


def card(title=None):
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(6)
    if title:
        h = QLabel(title.upper())
        h.setObjectName("h2")
        lay.addWidget(h)
    return f, lay


def label(text, name=None, wrap=False):
    l = QLabel(text)
    if name:
        l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


class ElidedLabel(QLabel):
    """Single-line label that shrinks (with ... at the end) instead of forcing the window wider."""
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
    """QCheckBox whose text word-wraps. A plain QCheckBox forces the page as wide as its longest text."""
    IND = 26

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
        return self.rect().contains(pos)     # the text is clickable too, not only the box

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
    """Re-place widgets in a QGridLayout with `cols` columns (used to go 2 -> 1 column on narrow pages)."""
    for w in widgets:
        grid.removeWidget(w)
    for i, w in enumerate(widgets):
        grid.addWidget(w, i // cols, i % cols)
    for c in range(2):
        grid.setColumnStretch(c, 1 if c < cols else 0)


def button(text, cb, kind=None):
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(cb)
    return b


class WheelGuard(QObject):
    """Scrolling a page must never change the slider, dropdown or tab under the cursor.
    The wheel event is passed on to the page instead."""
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
    return f"{v:g}  ({round(v * 80)}u)" if k in ("wd_y", "sd_y", "md_x", "ffs_x") else f"{v:g}"


# ---------------------------------------------------------------- drawing widgets
class PadView(QWidget):
    def __init__(self, win):
        super().__init__()
        self.w = win
        self.small = False
        self.setMinimumHeight(110)

    def S(self, k):
        return self.w.settings[SKEYS.index(k)]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(PANEL))
        # visible part of the 760x400 drawing is x 50..710, y 15..395: crop the empty margin so it draws bigger
        VW, VH, X0, Y0 = 660, 380, 50, 15
        k = min(self.width() / VW, self.height() / VH)
        self.small = k < 0.62                  # too small for the secondary text
        p.translate((self.width() - VW * k) / 2 - X0 * k, (self.height() - VH * k) / 2 - Y0 * k)
        p.scale(k, k)
        s = self.w.state
        cx = 380
        b = to_gc(int(s[SI["obuttons"]]))     # what the game receives, in GameCube names
        # --- shoulder triggers (L / R) with analog fill: orange = raw, cyan = output
        for side, rk, ok_, x0, flip in (("L", "rlt", "olt", cx - 300, False), ("R", "rrt", "ort", cx + 140, True)):
            sh = QPainterPath()
            sh.addRoundedRect(QRectF(x0, 28, 160, 34), 16, 16)
            p.fillPath(sh, QColor("#2c2750"))
            for frac, col, y0, h in ((s[SI[rk]], RAW, 30, 8), (s[SI[ok_]], OUT, 42, 16)):
                w_ = 150 * max(0.0, min(1.0, frac))
                xx = x0 + 155 - w_ if flip else x0 + 5
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(col))
                p.drawRoundedRect(QRectF(xx, y0, w_, h), 4, 4)
            full = self.S("trig_full")
            xf = x0 + 155 - 150 * full if flip else x0 + 5 + 150 * full
            p.setPen(QPen(QColor(WARN), 2))
            p.drawLine(QPointF(xf, 26), QPointF(xf, 64))
            p.setPen(QColor("white"))
            p.setFont(QFont("Segoe UI", 11, QFont.Bold))
            p.drawText(QRectF(x0 - 26 if not flip else x0 + 164, 30, 24, 30), Qt.AlignCenter, side)
        # --- body: GameCube silhouette (center block + two angled grips)
        body = QPainterPath()
        body.addRoundedRect(QRectF(cx - 235, 70, 470, 190), 90, 90)
        for sx in (-1, 1):
            grip = QPainterPath()
            grip.addEllipse(QRectF(-75, -125, 150, 250))
            tr = QTransform()
            tr.translate(cx + sx * 215, 255)
            tr.rotate(-18 * sx)
            body = body.united(tr.map(grip))
        p.setPen(QPen(QColor("#6a5fb0"), 2.5))
        p.setBrush(QColor("#3a3368"))
        p.drawPath(body.simplified())
        # face plate highlight
        hl = QColor("#ffffff")
        hl.setAlpha(14)
        p.setPen(Qt.NoPen)
        p.setBrush(hl)
        p.drawRoundedRect(QRectF(cx - 210, 80, 420, 80), 60, 40)
        # --- Z button (purple, top right)
        p.setPen(QPen(QColor("#9b7bff"), 1.5))
        p.setBrush(QColor("#b39cff") if b & BTN["RB"] else QColor("#4b3f8a"))
        p.drawRoundedRect(QRectF(cx + 165, 64, 70, 14), 6, 6)
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI", 8, QFont.Bold))
        p.drawText(QRectF(cx + 165, 64, 70, 14), Qt.AlignCenter, "Z")
        # LB (walk modifier) small tab top left
        p.setPen(QPen(QColor(LINE), 1))
        p.setBrush(QColor(OUT) if b & BTN["LB"] else QColor("#2c2750"))
        p.drawRoundedRect(QRectF(cx - 235, 64, 60, 14), 6, 6)
        p.setPen(QColor(FG))
        p.setFont(QFont("Segoe UI", 7, QFont.Bold))
        p.drawText(QRectF(cx - 235, 64, 60, 14), Qt.AlignCenter, "LB")
        # --- Start
        p.setPen(QPen(QColor("#8b84c4"), 1.5))
        p.setBrush(QColor(FG) if b & BTN["START"] else QColor("#2a2550"))
        p.drawEllipse(QPointF(cx, 165), 10, 10)
        # --- face buttons: big green A, red B, kidney X / Y
        def face(c, rx, ry, rot, on, col, text, fs=11):
            p.save()
            p.translate(c)
            p.rotate(rot)
            p.setPen(QPen(QColor(col).lighter(130), 2))
            p.setBrush(QColor(col) if on else QColor(col).darker(260))
            p.drawEllipse(QPointF(0, 0), rx, ry)
            p.restore()
            p.setPen(QColor("white"))
            p.setFont(QFont("Segoe UI", fs + (4 if self.small else 0), QFont.Bold))
            p.drawText(QRectF(c.x() - 20, c.y() - 20, 40, 40), Qt.AlignCenter, text)
        face(QPointF(cx + 200, 165), 34, 34, 0, b & BTN["A"], "#21b36b", "A", 14)
        face(QPointF(cx + 140, 212), 20, 20, 0, b & BTN["B"], "#e0454c", "B")
        face(QPointF(cx + 252, 150), 14, 30, -18, b & BTN["X"], "#9aa0b4", "X", 9)
        face(QPointF(cx + 192, 105), 30, 13, -12, b & BTN["Y"], "#9aa0b4", "Y", 9)
        # --- D-pad
        dc = QPointF(cx - 115, 292)
        for name, dx, dy in (("UP", 0, -15), ("DOWN", 0, 15), ("LEFT", -15, 0), ("RIGHT", 15, 0)):
            p.setPen(QPen(QColor("#8b84c4"), 1))
            p.setBrush(QColor(OUT) if b & BTN[name] else QColor("#262147"))
            p.drawRoundedRect(QRectF(dc.x() + dx - 9, dc.y() + dy - 9, 18, 18), 3, 3)
        p.setBrush(QColor("#262147"))
        p.setPen(Qt.NoPen)
        p.drawRect(QRectF(dc.x() - 9, dc.y() - 9, 18, 18))
        # --- sticks: grey main stick, yellow C-stick
        self.stick(p, cx - 190, 172, 72, (s[SI["rlx"]], s[SI["rly"]]), (s[SI["olx"]], s[SI["oly"]]), "Main stick")
        self.stick(p, cx + 115, 300, 48, (s[SI["rrx"]], s[SI["rry"]]), (s[SI["orx"]], s[SI["ory"]]), "C-stick", False,
                   tint="#e2b93b")
        p.setPen(QColor(DIM))
        p.setFont(QFont("Segoe UI", 8))
        if not self.small:
            p.drawText(QRectF(cx - 150, 378, 300, 16), Qt.AlignCenter, "Buttons show what the game receives")
        p.end()

    def stick(self, p, cx, cy, r, raw, out, name, zones=True, tint=None):
        gm, gd = int(round(self.S("gate_mode"))), self.S("oct_diag")
        pts = [QPointF(cx + r * gate_radius(math.radians(i * 5), gm, gd) * math.cos(math.radians(i * 5)),
                       cy - r * gate_radius(math.radians(i * 5), gm, gd) * math.sin(math.radians(i * 5)))
               for i in range(72)]
        p.setPen(QPen(QColor(tint or "#8a8fa8"), 2.5))
        p.setBrush(QColor("#14121f"))
        p.drawPolygon(QPolygonF(pts))
        if zones:
            # Melee deadzone is per axis: |x| < 0.2875 ignores horizontal, |y| < 0.2875 ignores vertical.
            p.save()
            clip = QPainterPath()
            clip.addPolygon(QPolygonF(pts))
            p.setClipPath(clip)
            dz = DZ_MELEE * r
            xb, yb = QColor("#ff5a9e"), QColor("#5ab4ff")
            ax, ay = abs(out[0]) < DZ_MELEE, abs(out[1]) < DZ_MELEE
            xb.setAlpha(70 if ax else 34)
            yb.setAlpha(70 if ay else 34)
            p.setPen(Qt.NoPen)
            p.setBrush(xb)
            p.drawRect(QRectF(cx - dz, cy - r, 2 * dz, 2 * r))      # X deadzone (vertical band)
            p.setBrush(yb)
            p.drawRect(QRectF(cx - r, cy - dz, 2 * r, 2 * dz))      # Y deadzone (horizontal band)
            p.setPen(QPen(QColor("#4f5770"), 1, Qt.DashLine))       # smash / dash threshold per axis
            for v in (-0.8, 0.8):
                p.drawLine(QPointF(cx + v * r, cy - r), QPointF(cx + v * r, cy + r))
                p.drawLine(QPointF(cx - r, cy - v * r), QPointF(cx + r, cy - v * r))
            p.restore()
            p.setFont(QFont("Segoe UI", 7, QFont.Bold))
            p.setPen(QColor("#ff8fbf"))
            p.drawText(QPointF(cx + dz + 2, cy - r + 10), "X dz")
            p.setPen(QColor("#8fcaff"))
            p.drawText(QPointF(cx + r - 26, cy - dz - 3), "Y dz")
            p.setPen(QColor("#6a7290"))
            p.drawText(QPointF(cx + 0.8 * r + 2, cy + r - 4), "0.8")
            if self.S("notch_on") >= 0.5:
                p.setPen(QPen(QColor(GOLD), 2.5, Qt.SolidLine, Qt.RoundCap))
                for n, _ty in notches_from(self.S):
                    th = math.radians(n)
                    gr = gate_radius(th, gm, gd)
                    p.drawLine(QPointF(cx + r * 0.72 * math.cos(th), cy - r * 0.72 * math.sin(th)),
                               QPointF(cx + r * gr * math.cos(th), cy - r * gr * math.sin(th)))
            tr = self.w.trainer
            if tr.active and tr.ff_target is not None and not tr.ff_wait:
                th = math.radians(tr.ff_target)
                p.setPen(QPen(QColor("#ff8fbf"), 4, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(cx, cy), QPointF(cx + r * math.cos(th), cy - r * math.sin(th)))
        p.setPen(QPen(QColor("#262b38"), 1))
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))
        rp = QPointF(cx + raw[0] * r, cy - raw[1] * r)
        op = QPointF(cx + out[0] * r, cy - out[1] * r)
        p.setPen(QPen(QColor(RAW), 1))
        p.drawLine(QPointF(cx, cy), rp)
        p.setPen(QPen(QColor(RAW), 2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(rp, 9, 9)
        glow = QColor(OUT)
        glow.setAlpha(70)
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(op, 10, 10)
        p.setBrush(QColor(OUT))
        p.drawEllipse(op, 6, 6)
        p.setPen(QColor(DIM))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(QRectF(cx - r, cy - r - 22, 2 * r, 16), Qt.AlignCenter, name)
        if not getattr(self, "small", False):
            p.setFont(QFont("Consolas", 8))
            p.drawText(QRectF(cx - 120, cy + r + 6, 240, 14), Qt.AlignCenter,
                       f"raw {raw[0]:+.2f},{raw[1]:+.2f}   out {out[0]:+.2f},{out[1]:+.2f}")


class GraphView(QWidget):
    def __init__(self, win):
        super().__init__()
        self.w = win
        self.setMinimumHeight(90)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(PANEL))
        W, H = self.width(), self.height()
        h = self.w.hist[:]
        i0 = self.w.hidx.value
        half = (H - 34) / 2
        step = max(1, HIST // max(W, 1))
        for row, (ri, oi, name) in enumerate(((0, 1, "Main stick X"), (2, 3, "Main stick Y"))):
            top = 22 + row * (half + 8)
            mid = top + half / 2
            p.setPen(QColor(DIM))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(QPointF(10, top - 4), f"{name}  ·  last 2 s")
            for v, col in ((0.2875, "#30364a"), (-0.2875, "#30364a"), (0.8, "#3e4660"), (-0.8, "#3e4660")):
                y = mid - v * half / 2
                p.setPen(QPen(QColor(col), 1, Qt.DashLine))
                p.drawLine(QPointF(0, y), QPointF(W, y))
            for idx, col in ((ri, RAW), (oi, OUT)):
                path = QPainterPath()
                first = True
                for j in range(0, HIST, step):
                    kk = (i0 + j) % HIST
                    pt = QPointF(j * W / HIST, mid - h[kk * 4 + idx] * half / 2)
                    if first:
                        path.moveTo(pt)
                        first = False
                    else:
                        path.lineTo(pt)
                p.setPen(QPen(QColor(col), 1.8))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
        p.end()


class PolarView(QWidget):
    """Calibration result: max reach per angle vs the unit circle."""

    def __init__(self):
        super().__init__()
        self.data = None
        self.live = []
        self.setMinimumHeight(220)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = min(self.width(), self.height()) / 2 - 12
        p.setPen(QPen(QColor(LINE), 1, Qt.DashLine))
        p.drawEllipse(c, r, r)
        p.drawEllipse(c, r * 0.5, r * 0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(RAW))
        for x, y in self.live[-400:]:
            p.drawEllipse(QPointF(c.x() + x * r, c.y() - y * r), 1.5, 1.5)
        if self.data:
            n = len(self.data)
            pts = [QPointF(c.x() + v * r * math.cos(math.radians((i + 0.5) * 360 / n)),
                           c.y() - v * r * math.sin(math.radians((i + 0.5) * 360 / n)))
                   for i, v in enumerate(self.data) if v > 0]
            p.setPen(QPen(QColor(OUT), 2))
            fill = QColor(OUT)
            fill.setAlpha(40)
            p.setBrush(fill)
            p.drawPolygon(QPolygonF(pts))
        p.end()


class HistoryChart(QWidget):
    COLORS = {"Wavedash": OUT, "Shield drop": GOLD, "Tilt / smash": "#a99dff", "Dashback": OK,
              "Pivot laser": RAW, "Firefox angle": "#ff8fbf"}

    def __init__(self, colors=None):
        super().__init__()
        self.colors = colors or self.COLORS
        self.series = {}
        self.setMinimumHeight(170)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        l, t, r, b = 34, 10, 10, 22
        p.setPen(QColor(DIM))
        p.setFont(QFont("Segoe UI", 8))
        for pct in (0, 50, 100):
            y = t + (H - t - b) * (1 - pct / 100)
            p.drawText(QPointF(4, y + 4), f"{pct}%")
            p.setPen(QPen(QColor(LINE), 1, Qt.DashLine))
            p.drawLine(QPointF(l, y), QPointF(W - r, y))
            p.setPen(QColor(DIM))
        days = sorted({d for ser in self.series.values() for d, _, _ in ser})
        if not days:
            p.drawText(QRectF(0, 0, W, H), Qt.AlignCenter, "No history yet: results are saved every minute.")
            return
        xs = {d: l + (W - l - r) * (i / max(1, len(days) - 1)) for i, d in enumerate(days)}
        for name, ser in self.series.items():
            col = QColor(self.colors.get(name, FG))
            path = QPainterPath()
            for i, (d, pct, _n) in enumerate(ser):
                pt = QPointF(xs[d], t + (H - t - b) * (1 - pct / 100))
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawEllipse(pt, 3, 3)
            p.setPen(QPen(col, 2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.setPen(QColor(DIM))
        p.drawText(QPointF(l, H - 6), days[0][5:])
        if len(days) > 1:
            p.drawText(QPointF(W - r - 30, H - 6), days[-1][5:])
        p.end()


class Overlay(QWidget):
    """Small always-on-top status window to keep over Dolphin (borderless/windowed mode)."""

    def __init__(self, win):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.w = win
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(260, 118)
        self.drag = None
        self.flash, self.flash_until = "", 0

    def mousePressEvent(self, e):
        self.drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            self.move(e.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, e):
        self.drag = None
        self.w.cfg["overlay_pos"] = [self.x(), self.y()]
        self.w.save_appcfg()

    def show_flash(self, text):
        self.flash, self.flash_until = text, time.time() + 1.5

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        bg = QColor(BG)
        bg.setAlpha(215)
        p.setBrush(bg)
        p.setPen(QPen(QColor(LINE), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 12, 12)
        s, S = self.w.state, self.w.S
        conn = s[SI["connected"]] and s[SI["running"]]
        p.setFont(QFont("Segoe UI", 9, QFont.Bold))
        p.setPen(QColor(OK if conn else WARN))
        p.drawText(QPointF(12, 20), "● CONNECTED" if conn else "● DISCONNECTED")
        p.setPen(QColor(ACCENT))
        p.drawText(QRectF(100, 6, 150, 18), Qt.AlignRight, self.w.active_char or "no profile")
        p.setFont(QFont("Segoe UI", 9))
        rows = [("Filter", "on" if S("filter_on") >= 0.5 else "OFF"),
                ("Notches", (self.w.current_preset_name() if S("notch_on") >= 0.5 else "off")
                 + ("  ·  LASER" if S("laser_on") >= 0.5 else "")),
                ("Snapback", f"{int(s[SI['blocked']])} blocked · {int(s[SI['leaks']])} leaked")]
        for i, (k, v) in enumerate(rows):
            p.setPen(QColor(DIM))
            p.drawText(QPointF(12, 42 + i * 18), k)
            p.setPen(QColor(FG))
            p.drawText(QPointF(80, 42 + i * 18), v)
        if time.time() < self.flash_until:
            p.setPen(QColor(GOLD))
            p.setFont(QFont("Segoe UI", 10, QFont.Bold))
            p.drawText(QRectF(10, 92, self.width() - 20, 20), Qt.AlignCenter, self.flash)
        else:
            # mini main stick
            cx, cy, r = self.width() - 34, 64, 22
            p.setPen(QPen(QColor("#5a6178"), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), r, r)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(OUT))
            p.drawEllipse(QPointF(cx + s[SI["olx"]] * r, cy - s[SI["oly"]] * r), 4, 4)
        p.end()


# ---------------------------------------------------------------- main window
from .ui_safety import SafetyMixin  # noqa: E402  (these need the helpers above)
from .ui_controller import ControllerMixin  # noqa: E402
from .ui_stick import StickMixin  # noqa: E402


class Main(StickMixin, ControllerMixin, SafetyMixin, QMainWindow):
    def __init__(self, start_hidden=False):
        super().__init__()
        self.setWindowTitle("Melee Tuner")
        self.setWindowIcon(app_icon())
        self.resize(1400, 880)
        self.setMinimumSize(640, 420)       # below this nothing can lay out; tiling WMs honour it
        self.layout_mode = None
        self.settings = mp.Array("d", [SETTINGS[k][0] for k in SKEYS], lock=False)
        self.state = mp.Array("d", len(SI), lock=False)
        self.hist = mp.Array("f", HIST * 4, lock=False)
        self.hidx = mp.Value("i", 0, lock=False)
        self.remap = mp.Array("i", default_remap(), lock=False)
        self.events = mp.Queue(200)
        self.stop_ev = mp.Event()
        self.proc = None
        self.sliders, self.checks, self.vals = {}, {}, {}
        self.undo_stack, self.session_log = [], []
        self.change_pending, self.logged_snap = None, None
        self.cfg = self.load_appcfg()
        self.chars = CharacterStore(os.path.join(DATA, "characters"))
        self.active_char = self.cfg.get("active_char")
        self.combo = ComboWatcher()
        self.trainer = Trainer()
        self.history = TrainerHistory(os.path.join(DATA, "trainer_history.json"))
        self.calib = None
        self.tuner = None
        self.last_vslot = None
        self.disc_since = None
        self.probe = None
        self.probe_next = 0.0
        self.obs = InputDisplayServer(self.obs_state)
        self.overlay = Overlay(self)
        self.load_profile(silent=True)
        self.init_history()
        self.init_sessions()
        self.init_health()
        self.build()
        self.build_tray()
        self.build_activation_server()
        QShortcut(QKeySequence.Undo, self).activated.connect(self.undo)
        QShortcut(QKeySequence("Ctrl+Q"), self).activated.connect(self.quit_app)
        self.start_engine()
        self.ui_timer = QTimer(self, timeout=self.tick, interval=33)
        self.ui_timer.start()
        self.fast_timer = QTimer(self, timeout=self.fast_tick, interval=16)   # ~Melee frame
        self.fast_timer.start()
        self.hist_timer = QTimer(self, timeout=self.commit_history, interval=60000)
        self.hist_timer.start()
        if self.cfg.get("obs_on"):
            self.toggle_obs(True)
        if self.cfg.get("overlay_on"):
            self.toggle_overlay(True)
        if start_hidden and self.close_mode() != "tray":
            self.showMinimized()          # autostart: stays on the taskbar, in Task Manager > Apps
        elif not start_hidden:
            self.showMaximized()
            if not self.cfg.get("wizard_done"):
                QTimer.singleShot(600, self.open_wizard)

    # ---------- config ----------
    def load_appcfg(self):
        try:
            with open(APPCFG, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def close_mode(self):
        # minimize (default): window stays on the taskbar and in Task Manager > Apps.
        # tray: hide to the notification area. quit: close the app.
        m = self.cfg.get("close_mode", "minimize")
        return m if m in ("minimize", "tray", "quit") else "minimize"

    def save_appcfg(self):
        with open(APPCFG, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=2)

    # ---------- build ----------
    def build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(14, 10, 14, 12)
        v.setSpacing(10)
        self.banner = label("", "banner")
        self.banner.hide()
        v.addWidget(self.banner)

        # header: brand · mode switch · status · badges · engine button
        top = QHBoxLayout()
        top.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(shine_pixmap(30))
        top.addWidget(logo)
        self.brand = label("Melee Tuner", "brand")
        top.addWidget(self.brand)
        top.addSpacing(8)
        self.mode_group = QButtonGroup(self)
        seg = QFrame()
        seg.setStyleSheet(f"QFrame{{background:{BG}; border:1px solid {LINE}; border-radius:8px;}}")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        for i, t in enumerate(("Beginner", "Advanced")):
            b = QPushButton(t)
            b.setObjectName("mode")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.mode_group.addButton(b, i)
            sl.addWidget(b)
        self.mode_group.idClicked.connect(lambda i: self.set_mode("advanced" if i else "beginner"))
        seg.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)   # never squeezed: "Beginner" stays whole
        top.addWidget(seg)
        top.addSpacing(8)
        self.status = ElidedLabel("")
        top.addWidget(self.status, 1)
        self.live_btn = QPushButton("◉  Live")
        self.live_btn.setObjectName("chip")
        self.live_btn.setCheckable(True)
        self.live_btn.setCursor(Qt.PointingHandCursor)
        self.live_btn.toggled.connect(lambda _on: self.apply_layout(force=True))
        self.live_btn.hide()
        top.addWidget(self.live_btn)
        self.legal_badge = QPushButton("")
        self.legal_badge.setObjectName("chip")
        self.legal_badge.setCursor(Qt.PointingHandCursor)
        top.addWidget(self.legal_badge)
        self.char_badge = label("", "val")
        top.addWidget(self.char_badge)
        self.wiz_btn = button("Setup wizard", self.open_wizard)
        top.addWidget(self.wiz_btn)
        self.btn_run = button("■  Stop", self.toggle_engine, "danger")
        top.addWidget(self.btn_run)
        v.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(12)
        v.addLayout(body, 1)

        # sidebar
        self.nav = QListWidget(objectName="nav")
        self.nav.setFixedWidth(176)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        self.pages = {}

        self.nav_items = []

        def add_page(name, icon, widget):
            self.nav.addItem(QListWidgetItem(f"{icon}   {name}"))
            self.nav_items.append((icon, name))
            self.nav.item(self.nav.count() - 1).setToolTip(name)
            self.stack.addWidget(widget)
            self.pages[name] = self.stack.count() - 1

        add_page("Home", "⌂", self.scroll(self.build_home()))
        add_page("Setup", "◎", self.inner_tabs([("Calibrate", self.build_calibration()),
                                                ("Button test", self.build_buttons()),
                                                ("Stick health", self.build_health())], key="setup_tabs"))
        add_page("Tuning", "⚙", self.scroll(self.build_tuning()))
        add_page("Profiles", "☰", self.inner_tabs([("Characters", self.build_profiles()),
                                                   ("Remap && Dolphin", self.build_remap()),
                                                   ("History", self.build_versions())], key="profiles_tabs"))
        add_page("Practice", "▶", self.inner_tabs([("Trainer", self.build_trainer()),
                                                   ("Replays", self.build_replays())]))
        add_page("System", "≡", self.scroll(self.build_system()))
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.currentRowChanged.connect(lambda _i: self.live_btn.setChecked(False))   # compact: back to the page
        self.nav.itemClicked.connect(lambda _i: self.live_btn.setChecked(False))
        self.nav.setCurrentRow(0)
        self.legal_badge.clicked.connect(lambda: self.goto("System"))
        body.addWidget(self.nav)
        self.stack.setMinimumWidth(300)
        self.stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        body.addWidget(self.stack, 6)

        # live panel (always visible): controller + graph + snapback stats
        self.pad = PadView(self)
        self.graph = GraphView(self)
        fr = QFrame(objectName="card")
        fl = QVBoxLayout(fr)
        fl.setContentsMargins(6, 6, 6, 6)
        legend = QHBoxLayout()
        legend.addWidget(label("LIVE", "h2"))
        legend.addStretch()
        for txt, col in (("● after (filter)", OUT), ("● before (raw)", RAW)):
            l = QLabel(txt)
            l.setStyleSheet(f"color:{col}; font-weight:700; background:transparent;")
            legend.addWidget(l)
        fl.addLayout(legend)
        fl.addWidget(self.pad, 5)
        fl.addWidget(self.graph, 3)
        self.stats = label("")
        self.stats.setStyleSheet("font-size:11pt; font-weight:700; background:transparent;")
        fl.addWidget(self.stats)
        self.live_frame = fr
        self.body = body
        body.addWidget(fr, 5)
        self.set_mode(self.cfg.get("mode", "beginner"), save=False)
        self.apply_layout(force=True)
        self.wheel_guard = WheelGuard(self)
        self.wheel_guard.protect(self)

    # ---------- responsive layout ----------
    # wide   >= 1200 px : sidebar with labels (176), page, live panel proportional (original look)
    # medium  860-1199  : icon-only sidebar (60), page, live panel fixed 340, graph only if tall enough
    # compact  < 860    : icon-only sidebar, live panel hidden; header "Live" button swaps it in for the page
    def layout_name(self):
        w = self.width()
        return "wide" if w >= 1200 else ("medium" if w >= 860 else "compact")

    def apply_layout(self, force=False):
        m = self.layout_name()
        if m == self.layout_mode and not force:
            self.fit_live()
            return
        self.layout_mode = m
        wide, compact = m == "wide", m == "compact"
        for i, (icon, name) in enumerate(self.nav_items):
            self.nav.item(i).setText(f"{icon}   {name}" if wide else icon)
            self.nav.item(i).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter if wide else Qt.AlignCenter)
        self.nav.setFixedWidth(176 if wide else 60)
        self.nav.setStyleSheet("" if wide else "QListWidget#nav::item { padding: 11px 0px; }")
        self.brand.setVisible(wide)
        self.wiz_btn.setVisible(wide)
        self.char_badge.setVisible(not compact)
        self.live_btn.setVisible(compact)
        if not compact:
            self.live_btn.blockSignals(True)
            self.live_btn.setChecked(False)
            self.live_btn.blockSignals(False)
        show_live = (not compact) or self.live_btn.isChecked()
        self.live_frame.setVisible(show_live)
        self.stack.setVisible(not (compact and show_live))
        self.live_frame.setMinimumWidth(0)
        self.live_frame.setMaximumWidth(340 if m == "medium" else 16777215)
        self.body.setStretch(1, 6)
        self.body.setStretch(2, 5)
        self.fit_live()

    def fit_live(self):
        # graph needs ~90 px + pad ~110 px + header/stats ~70 px; otherwise drop the graph, keep the pad
        self.graph.setVisible(self.height() >= 560 or (self.layout_mode == "compact" and self.height() >= 480))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.apply_layout()
        if hasattr(self, "home_grid"):
            narrow = self.stack.width() < 560
            reflow(self.home_grid, self.home_widgets, 1 if narrow else 2)
            reflow(self.qa_grid, self.qa_widgets, 1 if narrow else 2)

    def goto(self, name):
        self.nav.setCurrentRow(self.pages[name])

    def inner_tabs(self, items, key=None):
        t = QTabWidget()
        for name, wdg in items:
            t.addTab(self.scroll(wdg), name)
        if key:
            setattr(self, key, t)
        return t

    # ----- home
    def build_home(self):
        w, lay, _ = self.page("Home", "Your controller at a glance. Everything important is one click away.")
        grid = QGridLayout()
        grid.setSpacing(10)
        self.home_cards = {}
        self.home_widgets, self.qa_widgets = [], []
        for i, (key, title) in enumerate((("conn", "Controller"), ("profile", "Profile"),
                                          ("snap", "Snapback fix"), ("rules", "Ruleset"))):
            f = QFrame(objectName="stat")
            fl = QVBoxLayout(f)
            fl.setContentsMargins(14, 12, 14, 12)
            fl.addWidget(label(title.upper(), "h2"))
            big = label("–", "big")
            sub = label("", "dim", True)
            fl.addWidget(big)
            fl.addWidget(sub)
            grid.addWidget(f, i // 2, i % 2)
            self.home_widgets.append(f)
            self.home_cards[key] = (big, sub)
        self.home_grid = grid
        lay.addLayout(grid)
        c, cl = card("Quick actions")
        g = QGridLayout()
        g.setSpacing(8)
        acts = [("◎  Run setup wizard", self.open_wizard, "primary"),
                ("⚙  Apply to Dolphin", lambda: (self.goto("Profiles"), self.profiles_tabs.setCurrentIndex(1), self.apply_dolphin()), None),
                ("▶  Practice", lambda: self.goto("Practice"), None),
                ("⇪  Export report", self.export_report, None),
                ("◫  Toggle overlay", lambda: self.toggle_overlay(), None),
                (None, None, None)]
        for i, (t, cb, kind) in enumerate(acts):
            b = button(t, cb, kind) if t else self.tourney_button()
            self.qa_widgets.append(b)
            g.addWidget(b, i // 2, i % 2)
        self.qa_grid = g
        cl.addLayout(g)
        lay.addWidget(c)
        lay.addWidget(self.session_card())
        c, cl = card("Activity log")
        self.log = QListWidget()
        self.log.setWordWrap(True)
        self.log.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.log.setMinimumHeight(220)
        cl.addWidget(self.log)
        lay.addWidget(c)
        lay.addStretch()
        return w

    def update_home(self):
        s = self.state
        conn = s[SI["running"]] and s[SI["connected"]]
        big, sub = self.home_cards["conn"]
        big.setText("Connected" if conn else ("Disconnected" if s[SI["running"]] else "Engine off"))
        big.setStyleSheet(f"color:{OK if conn else WARN};")
        sub.setText(f"{BAT_TYPES.get(int(s[SI['bat_type']]), '?') if conn else 'waiting for controller'} · virtual pad XInput/{int(s[SI['vslot']])} · "
                    f"{int(s[SI['in_hz']])} reports/s")
        big, sub = self.home_cards["profile"]
        big.setText(self.active_char or "Default")
        sub.setText("Back + D-pad ←/→ to switch" if self.chars.names() else "Create one in Profiles")
        big, sub = self.home_cards["snap"]
        b, l = int(s[SI["blocked"]]), int(s[SI["leaks"]])
        on = self.S("filter_on") >= 0.5
        big.setText(f"{self.snap_level_name()}" if on else "Off")
        sub.setText(f"{b} blocked · {l} leaked" + (f" ({100 * l / b:.1f}%)" if b else ""))
        big, sub = self.home_cards["rules"]
        bad = sum(st == legality.BAD for st, _, _ in getattr(self, "_legal_key", ()) or ())
        big.setText("OK" if not bad else f"{bad} issue{'s' * (bad != 1)}")
        big.setStyleSheet(f"color:{OK if not bad else WARN};")
        sub.setText("Community ruleset drafts · click badge for details")

    # ----- tuning (beginner quick card + advanced groups)
    SNAP_LEVELS = {"Off": None, "Light": (70, 0.60, 45), "Normal": (100, 0.70, 55), "Strong": (140, 0.80, 65)}
    SHIELD_LEVELS = {"Light": 0.70, "Normal": 0.85, "Hard": 0.95}

    def build_tuning(self):
        w, lay, head = self.page("Tuning", "Changes apply instantly. Ctrl+Z undoes, double-click a slider resets it.")
        head.addWidget(button("↶  Undo", self.undo))
        c, cl = card("Quick setup")
        self.quick = {}

        def segrow(title, key, options, cb):
            cl.addWidget(label(title))
            row = QGridLayout()
            row.setSpacing(6)
            grp = QButtonGroup(self)
            for i, o in enumerate(options):
                b = QPushButton(o)
                b.setObjectName("seg")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                grp.addButton(b, i)
                b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                row.addWidget(b, i // 3, i % 3)
            grp.idClicked.connect(lambda i, options=options: cb(options[i]))
            cl.addLayout(row)
            self.quick[key] = (grp, options)

        segrow("Snapback fix", "snap", list(self.SNAP_LEVELS), self.set_snap_level)
        segrow("Stick gate", "gate", ["Circle", "GC octagon", "Square"],
               lambda o: (self.push_undo(), self.set("gate_mode", ["Circle", "GC octagon", "Square"].index(o)),
                          self.sync_ui()))
        segrow("Notches", "notch", PRESET_CYCLE, self.apply_notch_preset)
        segrow("Shield press point", "shield", list(self.SHIELD_LEVELS),
               lambda o: (self.push_undo(), self.set("trig_full", self.SHIELD_LEVELS[o]), self.sync_ui()))
        segrow("Laser assist (Falco / Fox)", "laser", ["Off", "On"], lambda o: self.set_laser(o == "On"))
        cl.addWidget(label("B shoots a laser even with the stick pushed sideways, and turnaround lasers still "
                           "work. For side B: hold the stick fully for 0.3 s first, or hold LB and press B. "
                           "In game: Back + D-pad up. Not tournament legal.", "dim", True))
        cl.addWidget(label("Not sure? Run the setup wizard: it measures your stick and picks these for you.",
                           "dim", True))
        lay.addWidget(c)
        lay.addWidget(self.notch_card())
        lay.addWidget(self.advice_card())
        self.adv_box = self.build_settings()
        lay.addWidget(self.adv_box)
        lay.addStretch()
        return w

    def snap_level_name(self):
        cur = (self.S("window_ms"), self.S("intent"), self.S("fast_ms"))
        if self.S("filter_on") < 0.5:
            return "Off"
        for n, v in self.SNAP_LEVELS.items():
            if v and all(abs(a - b) < 1e-6 for a, b in zip(v, cur)):
                return n
        return "Custom"

    def set_snap_level(self, name):
        self.push_undo()
        v = self.SNAP_LEVELS[name]
        if v is None:
            self.set("filter_on", 0)
        else:
            self.set("filter_on", 1)
            for k, x in zip(("window_ms", "intent", "fast_ms"), v):
                self.set(k, x)
        self.sync_ui()
        self.add_log("change", f"Snapback fix: {name}")

    def set_laser(self, on):
        if on and self.tourney_on():
            self.add_log("info", "Laser assist stays off in tournament mode.")
            on = False
        self.push_undo()
        self.set("laser_on", int(on))
        self.sync_ui()

    def sync_quick(self):
        if not hasattr(self, "quick"):
            return
        sel = {"snap": self.snap_level_name(),
               "laser": "On" if self.S("laser_on") >= 0.5 else "Off",
               "gate": ["Circle", "GC octagon", "Square"][int(self.S("gate_mode"))],
               "notch": self.current_preset_name() if self.S("notch_on") >= 0.5 else "Off",
               "shield": next((n for n, v in self.SHIELD_LEVELS.items() if abs(v - self.S("trig_full")) < 1e-6), None)}
        for key, (grp, options) in self.quick.items():
            grp.setExclusive(False)
            for i, o in enumerate(options):
                grp.button(i).setChecked(o == sel[key])
            grp.setExclusive(True)

    def set_mode(self, mode, save=True):
        adv = mode == "advanced"
        self.mode_group.button(1 if adv else 0).setChecked(True)
        self.adv_box.setVisible(adv)
        for wdg in getattr(self, "adv_only", []):
            wdg.setVisible(adv)
        if save:
            self.cfg["mode"] = mode
            self.save_appcfg()

    def open_wizard(self):
        from .wizard import SetupWizard
        SetupWizard(self).exec()

    def scroll(self, inner):
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sa.setWidget(inner)
        return sa

    def page(self, title, subtitle=None):
        w = QWidget(objectName="panel")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(label(title, "h1"))
        head.addStretch()
        lay.addLayout(head)
        if subtitle:
            lay.addWidget(label(subtitle, "dim", True))
        return w, lay, head

    # ----- settings tab
    def build_settings(self):
        w, lay, head = self.page("Advanced", "Every setting, grouped. Hover the group titles for what they do.")
        lay.setContentsMargins(0, 6, 0, 0)
        for title, keys in GROUPS:
            c, cl = card(title)
            for k in keys:
                self.build_setting(cl, k)
            lay.addWidget(c)
        c, cl = card("Export report")
        self.exp = {}
        for key, txt, on in (("log", "Full event log (this session)", True),
                             ("changes", "Setting change history", True),
                             ("settings", "Current settings + remap", True),
                             ("latency", "Latency & filter stats", True),
                             ("trainer", "Trainer results", True),
                             ("alltime", "Include older sessions (whole log file)", False)):
            cb = WrapCheck(txt)
            cb.setChecked(on)
            cl.addWidget(cb)
            self.exp[key] = cb
        cl.addWidget(button("⇪  Export report", self.export_report, "primary"))
        lay.addWidget(c)
        row = QHBoxLayout()
        row.addWidget(button("💾  Save", self.save_profile, "primary"))
        row.addWidget(button("Load", lambda: self.load_profile(apply_ui=True)))
        row.addWidget(button("Defaults", self.reset_default))
        lay.addLayout(row)
        lay.addWidget(label("Tip: in Slippi Dolphin select the virtual controller (XInput/N in the status bar). "
                            "The Dolphin tab sets everything for you.", "dim", True))
        lay.addStretch()
        return w

    def build_setting(self, lay, k):
        if k == "_hotkey_help":
            lay.addWidget(label("Choose what each combination does in Profiles → Remap & Dolphin.", "dim", True))
            return
        if k == "_presets":
            lay.addWidget(label("Presets: click to apply, then fine-tune below", "dim"))
            grid = QGridLayout()
            grid.setSpacing(6)
            for i, nm in enumerate(list(NOTCH_PRESETS) + ["Off"]):
                grid.addWidget(button(nm, lambda _=False, nm=nm: self.apply_notch_preset(nm), "chip"), i // 3, i % 3)
            lay.addLayout(grid)
            return
        d, lo, hi, text = SETTINGS[k]
        i = SKEYS.index(k)
        if k == "gate_mode":
            row = QHBoxLayout()
            self.gate_group = QButtonGroup(self)
            for gi, gn in enumerate(GATE_NAMES):
                b = QPushButton(gn.replace("GameCube ", "GC "))
                b.setObjectName("seg")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                self.gate_group.addButton(b, gi)
                row.addWidget(b)
            self.gate_group.button(int(self.settings[i])).setChecked(True)
            self.gate_group.idClicked.connect(lambda gi: (self.push_undo(), self.set(k, gi)))
            lay.addLayout(row)
            return
        if lo == 0 and hi == 1 and isinstance(d, int):
            cb = WrapCheck(text)
            cb.setChecked(self.settings[i] >= 0.5)
            cb.clicked.connect(lambda on, k=k: self.on_toggle(k, on))
            lay.addWidget(cb)
            self.checks[k] = cb
            return
        row = QHBoxLayout()
        row.addWidget(label(text))
        row.addStretch()
        val = label("", "val")
        row.addWidget(val)
        lay.addLayout(row)
        st = step_of(k)
        sl = ValueSlider(Qt.Horizontal)
        sl.setRange(0, round((hi - lo) / st))
        sl.setValue(round((self.settings[i] - lo) / st))
        sl.valueChanged.connect(lambda n, k=k, lo=lo, st=st: self.set(k, lo + n * st))
        sl.pressedBefore.connect(self.push_undo)
        sl.doubleClicked.connect(lambda k=k: self.reset_one(k))
        lay.addWidget(sl)
        self.sliders[k], self.vals[k] = sl, val
        val.setText(fmt(k, self.settings[i]))

    # ----- profiles tab
    def build_profiles(self):
        w, lay, _ = self.page("Character profiles",
                              "One settings set per character. In game: hold Back/Select and tap "
                              "D-pad left/right to switch.")
        c, cl = card("New profile")
        row = QHBoxLayout()
        self.char_pick = QComboBox()
        self.char_pick.addItems(sorted(JUMPSQUAT))
        row.addWidget(self.char_pick, 1)
        row.addWidget(button("Create from current", self.create_char, "primary"))
        cl.addLayout(row)
        cl.addWidget(label("New profiles start from your current settings with the character's jumpsquat "
                           "and suggested notches.", "dim", True))
        lay.addWidget(c)
        c, cl = card("Saved profiles")
        self.char_list = QListWidget()
        self.char_list.setMinimumHeight(220)
        self.char_list.itemDoubleClicked.connect(lambda it: self.activate_char(it.text()))
        cl.addWidget(self.char_list)
        row = QHBoxLayout()
        row.addWidget(button("Activate", lambda: self.char_list.currentItem() and
                             self.activate_char(self.char_list.currentItem().text()), "primary"))
        row.addWidget(button("Save current into it", self.overwrite_char))
        row.addWidget(button("Delete", self.delete_char, "danger"))
        cl.addLayout(row)
        lay.addWidget(c)
        c, cl = card("Share")
        cl.addWidget(label("Send your setup to a friend as a file or a short code. Importing applies it to your "
                           "current settings (Ctrl+Z to undo).", "dim", True))
        grid = QGridLayout()
        grid.addWidget(button("Export file…", self.share_export_file), 0, 0)
        grid.addWidget(button("Import file…", self.share_import_file), 0, 1)
        grid.addWidget(button("Copy share code", self.share_copy_code, "primary"), 1, 0)
        grid.addWidget(button("Paste share code…", self.share_paste_code), 1, 1)
        cl.addLayout(grid)
        lay.addWidget(c)
        lay.addStretch()
        self.refresh_chars()
        return w

    # ----- trainer tab
    def build_trainer(self):
        w, lay, head = self.page("Input trainer",
                                 "Reads this app's output once per Melee frame and grades your inputs. "
                                 "Press Start practice first: nothing is counted otherwise, so matches "
                                 "stay out of your stats.")
        self.practice_btn = button("Start practice", self.trainer_toggle)
        head.addWidget(self.practice_btn)
        head.addWidget(button("Reset", self.trainer_reset))
        self.drill_ui = {}
        for name, hint in (("Wavedash", "Trigger press with the stick down-sideways. Y must be past the "
                                        "deadzone (23u) or the airdodge goes flat."),
                           ("Shield drop", "Hold shield, push down. First frame past -53u must stay at or "
                                           "above -55u (vanilla window)."),
                           ("Tilt / smash", "From neutral: reaching 0.8 within 2 frames = smash, otherwise tilt. "
                                            "Pick a drill target to get a success rate."),
                           ("Dashback", "Dash one way, then the other. No frame may sit in the opposite "
                                        "tilt zone on the way."),
                           ("Pivot laser", "Dash, turn the stick the other way, jump, then B. Counts a side B or a "
                                           "B pressed during jumpsquat as a miss."),
                           ("Firefox angle", "Press Show target, hold the stick at that angle on the rim until it "
                                             "is graded (3° tolerance), then let go for the next one.")):
            c, cl = card(name)
            cl.addWidget(label(hint, "dim", True))
            row = QHBoxLayout()
            rate = label("–")
            rate.setStyleSheet("font-size:20pt; font-weight:800; color:white;")
            row.addWidget(rate)
            info = label("", wrap=True)
            row.addWidget(info, 1)
            cl.addLayout(row)
            dots = label("")
            dots.setStyleSheet("font-size:12pt; letter-spacing:2px;")
            cl.addWidget(dots)
            if name == "Firefox angle":
                self.ff_btn = button("Show target", self.ff_toggle)
                cl.addWidget(self.ff_btn)
            if name == "Tilt / smash":
                r = QHBoxLayout()
                self.ts_group = QButtonGroup(self)
                for i, t in enumerate(("Just classify", "Drill: tilt", "Drill: smash")):
                    rb = QRadioButton(t)
                    self.ts_group.addButton(rb, i)
                    r.addWidget(rb)
                self.ts_group.button(0).setChecked(True)
                self.ts_group.idClicked.connect(lambda i: setattr(self.trainer, "want_smash",
                                                                  [None, False, True][i]))
                cl.addLayout(r)
            lay.addWidget(c)
            self.drill_ui[name] = (rate, info, dots)
        c, cl = card("Progress (success rate per day)")
        self.hist_chart = HistoryChart()
        cl.addWidget(self.hist_chart)
        legend = QGridLayout()
        for li, (n, col) in enumerate(HistoryChart.COLORS.items()):
            l = QLabel(f"● {n}")
            l.setStyleSheet(f"color:{col}; font-size:9pt;")
            legend.addWidget(l, li // 3, li % 3)
        cl.addLayout(legend)
        lay.addWidget(c)
        self.refresh_history_chart()
        lay.addStretch()
        return w

    # ----- calibration tab
    def build_calibration(self):
        w, lay, _ = self.page("Stick calibration",
                              "Measures your physical stick (raw values) and suggests center deadzone "
                              "and full-reach radius.")
        c, cl = card("Step 1 · Center")
        cl.addWidget(label("Let go of the main stick completely, then press Start. Takes 2 seconds.", "dim", True))
        cl.addWidget(button("Start center test", lambda: self.calib_start("center", 2.0), "primary"))
        self.cal_center = label("", wrap=True)
        cl.addWidget(self.cal_center)
        lay.addWidget(c)
        c, cl = card("Step 2 · Spin")
        cl.addWidget(label("Press Start, then roll the main stick along the rim slowly for 6 seconds "
                           "(3+ full laps, both directions).", "dim", True))
        cl.addWidget(button("Start spin test", lambda: self.calib_start("spin", 6.0), "primary"))
        self.polar = PolarView()
        cl.addWidget(self.polar)
        self.cal_spin = label("", wrap=True)
        cl.addWidget(self.cal_spin)
        lay.addWidget(c)
        c, cl = card("Step 3 · Snapback tuner")
        cl.addWidget(label("Press Start, then 20 times: push the main stick fully in any direction and let go "
                           "(let it snap back by itself). Wait about half a second between releases.", "dim", True))
        cl.addWidget(button("Start snapback test", self.tuner_start, "primary"))
        self.tune_lbl = label("", wrap=True)
        cl.addWidget(self.tune_lbl)
        lay.addWidget(c)
        self.cal_apply = button("Apply suggested values", self.calib_apply, "primary")
        self.cal_apply.setEnabled(False)
        lay.addWidget(self.cal_apply)
        self.cal_result = {}
        lay.addStretch()
        return w

    # ----- remap tab
    def build_remap(self):
        w, lay, head = self.page("Remap & Dolphin", "Left: GameCube button in the game. Right: the button you "
                                                       "press on your controller. Changes work right away; Apply also "
                                                       "saves them and sets up Dolphin.")
        self.remap_choices = [("(none)", -1)] + [("RB" if n.startswith("RB") else n, b) for n, b in BITS.items()]
        head.addWidget(button("Reset", self.reset_remap))
        head.addWidget(button("✔  Apply", self.apply_dolphin, "primary"))
        self.remap_status = label("", wrap=True)
        lay.addWidget(self.remap_status)
        self.combos = {}
        c, cl = card("Buttons")
        grid = QGridLayout()
        rows = [(bit, name) for name, bit in GC_FACE.items()] + [
            (BITS["RB (Z)"], "Z"), (BITS["Start"], "Start"),
            (LT_FULL, "L full press (besides the trigger)"), (RT_FULL, "R full press (besides the trigger)"),
            (BITS["D-Up"], "D-Up"), (BITS["D-Down"], "D-Down"), (BITS["D-Left"], "D-Left"),
            (BITS["D-Right"], "D-Right"), (BITS["LB"], "Walk modifier (if enabled below)")]
        for r, (slot, name) in enumerate(rows):
            grid.addWidget(label(name), r, 0)
            cb = QComboBox()
            for n, bit in self.remap_choices:
                cb.addItem(n, bit)
            cb.activated.connect(lambda _i, slot=slot, cb=cb: self.set_remap(slot, cb.currentData()))
            grid.addWidget(cb, r, 1)
            grid.addWidget(self.listen_button(slot), r, 2)
            grid.setColumnStretch(1, 1)
            self.combos[slot] = cb
        cl.addLayout(grid)
        lay.addWidget(c)
        lay.addWidget(self.light_shield_card())
        lay.addWidget(self.hotkey_card())
        self.add_dolphin_cards(lay)
        c, cl = card("Macros")
        self.adv_only = getattr(self, "adv_only", []) + [c]
        warn = label("Banned in tournaments and ranked. Enable in Tuning → Macros.", wrap=True)
        warn.setStyleSheet(f"color:{WARN}; font-weight:700;")
        cl.addWidget(warn)
        grid = QGridLayout()
        for r, (slot, name) in enumerate(((MACRO_SH, "Short hop"), (MACRO_WD, "Wavedash (aim with stick)"))):
            grid.addWidget(label(name), r, 0)
            cb = QComboBox()
            for n, bit in self.remap_choices:
                cb.addItem(n, bit)
            cb.activated.connect(lambda _i, slot=slot, cb=cb: self.set_remap(slot, cb.currentData()))
            grid.addWidget(cb, r, 1)
            self.combos[slot] = cb
        cl.addLayout(grid)
        cl.addWidget(label("Jumpsquat: Fox 3, Falco 5, Marth 4, Sheik 3, Puff 5, Peach 5, Falcon 4. "
                           "Character profiles set it automatically.", "dim", True))
        lay.addWidget(c)
        lay.addStretch()
        self.sync_remap()
        return w

    # ----- dolphin section of the remap tab
    def add_dolphin_cards(self, lay):
        c, cl = card("Slippi Dolphin")
        self.dol_cfgs = dolphin.found_configs()
        grid = QGridLayout()
        grid.addWidget(label("Config"), 0, 0)
        self.dol_target = QComboBox()
        self.dol_target.addItems([n for n, _ in self.dol_cfgs] or ["(Dolphin config not found)"])
        grid.addWidget(self.dol_target, 0, 1)
        grid.addWidget(label("Port"), 1, 0)
        self.dol_port = QComboBox()
        self.dol_port.addItems(["1", "2", "3", "4"])
        grid.addWidget(self.dol_port, 1, 1)
        cl.addLayout(grid)
        lay.addWidget(c)
        c, cl = card("Values")
        self.dol_sl = {}
        for key, text, lo, hi, d in (("radius", "Main stick radius", 50, 100, dolphin.IDEAL_RADIUS),
                                     ("c_radius", "C-stick radius", 50, 100, dolphin.IDEAL_RADIUS),
                                     ("trig", "Trigger digital threshold", 50, 100, 95)):
            row = QHBoxLayout()
            row.addWidget(label(text))
            row.addStretch()
            val = label(str(d), "val")
            row.addWidget(val)
            cl.addLayout(row)
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            sl.setValue(d)
            sl.valueChanged.connect(lambda n, val=val: val.setText(str(n)))
            cl.addWidget(sl)
            self.dol_sl[key] = sl
        self.dol_std = WrapCheck("Standard button mapping (required for the remap above)")
        self.dol_std.setChecked(True)
        self.dol_walk = WrapCheck("LB = walk modifier (50% stick)")
        self.dol_walk.setChecked(True)
        cl.addWidget(self.dol_std)
        cl.addWidget(self.dol_walk)
        cl.addWidget(label("Dead zone is always 0 (this app handles it). Radius 63 makes this app's 1.0 "
                           "equal Melee's full 80 units.", "dim", True))
        row = QHBoxLayout()
        row.addWidget(button("✔  Apply remap + Dolphin", self.apply_dolphin, "primary"), 1)
        row.addWidget(button("↶  Restore", self.restore_dolphin))
        cl.addLayout(row)
        self.dol_status = label("Close Slippi Dolphin before applying.", "dim", True)
        cl.addWidget(self.dol_status)
        lay.addWidget(c)
        c, cl = card("Auto sync")
        self.cb_sync = WrapCheck("Keep Dolphin pointed at the virtual pad (updates the Device line if the "
                                 "XInput slot changes, with backup)")
        self.cb_sync.setChecked(self.cfg.get("auto_sync", True))
        self.cb_sync.clicked.connect(lambda on: (self.cfg.__setitem__("auto_sync", on), self.save_appcfg()))
        cl.addWidget(self.cb_sync)
        lay.addWidget(c)

    # ----- system tab (latency + tray/autostart)
    def build_system(self):
        w, lay, _ = self.page("System")
        c, cl = card("Ruleset check (community drafts)")
        cl.addWidget(label("Based on the Melee Controller Ruleset Proposal 2024 (rev. 2025-08) and the Conch "
                           "ruleset draft. Neither is adopted everywhere: check your tournament's rules.",
                           "dim", True))
        self.legal_lbl = label("", wrap=True)
        self.legal_lbl.setTextFormat(Qt.RichText)
        cl.addWidget(self.legal_lbl)
        cl.addWidget(self.tourney_button())
        lay.addWidget(c)
        c, cl = card("Latency (live)")
        self.lat = label("")
        self.lat.setStyleSheet("font-family:Consolas; font-size:10pt;")
        self.lat.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # long monospace lines must not widen the page
        self.lat.setWordWrap(True)
        cl.addWidget(self.lat)
        cl.addWidget(label("Keep spinning the stick so the controller interval is measured. Wired is "
                           "usually 1-4 ms; dongle / Bluetooth higher.", "dim", True))
        lay.addWidget(c)
        c, cl = card("Background")
        row = QHBoxLayout()
        row.addWidget(label("Close button (X):"))
        self.close_pick = QComboBox()
        for txt, key in (("Minimize to taskbar (recommended)", "minimize"),
                         ("Hide to tray icon", "tray"), ("Quit the app", "quit")):
            self.close_pick.addItem(txt, key)
        self.close_pick.setCurrentIndex(self.close_pick.findData(self.close_mode()))
        self.close_pick.currentIndexChanged.connect(
            lambda _i: (self.cfg.__setitem__("close_mode", self.close_pick.currentData()), self.save_appcfg()))
        row.addWidget(self.close_pick)
        self.close_pick.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.close_pick.setMinimumContentsLength(12)
        row.setStretch(1, 1)
        cl.addLayout(row)
        cl.addWidget(button("Quit Melee Tuner", self.quit_app))
        cl.addWidget(label("Minimize keeps the engine running and the window on the taskbar. "
                           "Opening Melee Tuner again always brings this window back.", "dim", True))
        self.cb_auto = WrapCheck("Start with Windows (minimized, engine on)")
        self.cb_auto.setChecked(autostart.enabled())
        self.cb_auto.clicked.connect(self.set_autostart)
        cl.addWidget(self.cb_auto)
        lay.addWidget(c)
        c, cl = card("Stream & overlay")
        self.cb_obs = WrapCheck(f"Input display for OBS (Browser Source: http://127.0.0.1:{OBS_PORT}/ , 520×260)")
        self.cb_obs.clicked.connect(self.toggle_obs)
        cl.addWidget(self.cb_obs)
        row = QHBoxLayout()
        row.addWidget(button("Copy OBS URL", lambda: (QApplication.clipboard().setText(f"http://127.0.0.1:{OBS_PORT}/"),
                                                      self.add_log("info", "OBS URL copied."))))
        row.addWidget(button("Preview", lambda: os.startfile(f"http://127.0.0.1:{OBS_PORT}/")))
        cl.addLayout(row)
        self.cb_overlay = WrapCheck("In-game overlay (always on top; drag to move; Back+Start toggles)")
        self.cb_overlay.clicked.connect(self.toggle_overlay)
        cl.addWidget(self.cb_overlay)
        cl.addWidget(label("The overlay shows over Dolphin in windowed or borderless fullscreen, not exclusive "
                           "fullscreen.", "dim", True))
        lay.addWidget(c)
        lay.addWidget(self.backup_card())
        c, cl = card("Folders")
        row = QHBoxLayout()
        for txt, path in (("Project", ROOT), ("Logs", LOGDIR), ("Exports", EXPORTS)):
            row.addWidget(button(txt, lambda _=False, p=path: os.startfile(p)))
        cl.addLayout(row)
        lay.addWidget(c)
        lay.addStretch()
        return w

    def build_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip("Melee Tuner")
        self.tray.setIcon(app_icon())
        m = QMenu()
        m.addAction("Show", self.show_window)
        self.tray_run = m.addAction("Stop engine", self.toggle_engine)
        self.tray_chars = m.addMenu("Profile")
        m.addSeparator()
        m.addAction("Quit", self.quit_app)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda r: self.show_window() if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()
        self.refresh_tray_chars()

    # ---------- settings logic ----------
    def S(self, k):
        return self.settings[SKEYS.index(k)]

    def set(self, k, v):
        lo, hi = SETTINGS[k][1], SETTINGS[k][2]
        v = max(lo, min(hi, float(v)))
        st = step_of(k)
        v = round(round(v / st) * st, 6) if st != 1 else round(v)
        if st == 0.01:
            v = round(v, 2)
        self.settings[SKEYS.index(k)] = v
        if k in self.vals:
            self.vals[k].setText(fmt(k, v))

    def sync_ui(self):
        for k, sl in self.sliders.items():
            lo, st = SETTINGS[k][1], step_of(k)
            sl.blockSignals(True)
            sl.setValue(round((self.S(k) - lo) / st))
            sl.blockSignals(False)
            self.vals[k].setText(fmt(k, self.S(k)))
        for k, cb in self.checks.items():
            cb.setChecked(self.S(k) >= 0.5)
        b = self.gate_group.button(int(self.S("gate_mode")))
        if b:
            b.setChecked(True)
        self.sync_quick()
        self.sync_light_shield()

    def snapshot(self):
        return tuple(self.settings[i] for i in range(len(SKEYS)))

    def push_undo(self):
        s = self.snapshot()
        if not self.undo_stack or self.undo_stack[-1] != s:
            self.undo_stack.append(s)
            del self.undo_stack[:-100]

    def undo(self):
        cur = self.snapshot()
        while self.undo_stack and self.undo_stack[-1] == cur:
            self.undo_stack.pop()
        if not self.undo_stack:
            self.add_log("info", "Nothing to undo.")
            return
        snap = self.undo_stack.pop()
        changed = [SETTINGS[k][3] for i, k in enumerate(SKEYS) if snap[i] != cur[i]]
        for i, v in enumerate(snap):
            self.settings[i] = v
        self.sync_ui()
        self.logged_snap = self.snapshot()
        self.add_log("change", "Undo: " + ", ".join(changed))

    def on_toggle(self, k, on):
        self.settings[SKEYS.index(k)] = 0.0 if on else 1.0
        self.push_undo()
        self.set(k, 1 if on else 0)

    def reset_one(self, k):
        if self.S(k) == SETTINGS[k][0]:
            return
        self.push_undo()
        self.set(k, SETTINGS[k][0])
        self.sync_ui()
        self.add_log("info", f"{SETTINGS[k][3]} reset to default ({SETTINGS[k][0]:g}).")

    def apply_notch_preset(self, name):
        self.push_undo()
        if name == "Off":
            self.set("notch_on", 0)
        else:
            d, wd, sd, ff, cu, ang, md, ffs = NOTCH_PRESETS[name]
            for k, v in (("notch_on", 1), ("notch_diag", d), ("notch_wd", wd), ("notch_sd", sd),
                         ("notch_ff", ff), ("notch_cust", cu), ("notch_md", md),
                         ("notch_ffs", ffs)):
                self.set(k, v)
            if ang is not None:
                self.set("notch_ang", ang)
        self.sync_ui()
        self.add_log("change", f"Notch preset: {name}")

    def reset_default(self):
        self.push_undo()
        for i, k in enumerate(SKEYS):
            self.settings[i] = SETTINGS[k][0]
        self.sync_ui()
        self.add_log("info", "Settings reset to defaults.")

    def track_changes(self):
        cur = self.snapshot()
        if self.logged_snap is None:
            self.logged_snap = cur
            return
        if cur != self.logged_snap:
            if self.change_pending != cur:
                self.change_pending, self.change_t = cur, time.time()
            elif time.time() - self.change_t > 0.6:
                for i, k in enumerate(SKEYS):
                    if cur[i] != self.logged_snap[i]:
                        old, new = self.logged_snap[i], cur[i]
                        if k == "gate_mode":
                            old, new = GATE_NAMES[int(old)], GATE_NAMES[int(new)]
                        elif SETTINGS[k][1] == 0 and SETTINGS[k][2] == 1 and isinstance(SETTINGS[k][0], int):
                            old, new = ("on" if old else "off"), ("on" if new else "off")
                        else:
                            old, new = f"{old:g}", f"{new:g}"
                        self.add_log("change", f"{SETTINGS[k][3]}: {old} -> {new}")
                self.logged_snap, self.change_pending = cur, None

    # ---------- profile file ----------
    def settings_dict(self):
        return {k: self.settings[i] for i, k in enumerate(SKEYS)}

    def apply_settings_dict(self, data):
        for i, k in enumerate(SKEYS):
            if k in data:
                self.settings[i] = float(data[k])
            elif k in ("laser_on", "laser_side", "notch_ffs", "ffs_x", "ls_btn", "ls_level"):   # older profile: never inherit these from the previous character
                self.settings[i] = float(SETTINGS[k][0])

    def save_profile(self):
        data = self.settings_dict()
        data["remap"] = list(self.remap)
        with open(PROFILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        if self.active_char:
            self.chars.save(self.active_char, self.settings_dict(), list(self.remap))
        self.add_log("info", "Profile saved" + (f" (and {self.active_char})" if self.active_char else "") + ".")

    def load_profile(self, silent=False, apply_ui=False):
        if not os.path.exists(PROFILE):
            if not silent:
                self.add_log("warn", "No saved profile yet.")
            return
        with open(PROFILE, encoding="utf-8") as f:
            data = json.load(f)
        if apply_ui:
            self.push_undo()
        self.apply_settings_dict(data)
        if len(data.get("remap", [])) == REMAP_LEN:
            for i, v in enumerate(data["remap"]):
                self.remap[i] = int(v)
        if apply_ui:
            self.sync_ui()
            self.sync_remap()
            self.add_log("info", "Profile loaded.")

    # ---------- characters ----------
    def refresh_chars(self):
        self.char_list.clear()
        for n in self.chars.names():
            it = QListWidgetItem(n)
            if n == self.active_char:
                it.setForeground(QColor(OUT))
            self.char_list.addItem(it)
        if hasattr(self, "tray_chars"):
            self.refresh_tray_chars()
        self.char_badge.setText(f"Profile: {self.active_char}" if self.active_char else "")
        self.char_badge.setVisible(bool(self.active_char))

    def refresh_tray_chars(self):
        self.tray_chars.clear()
        for n in self.chars.names():
            a = self.tray_chars.addAction(n, lambda n=n: self.activate_char(n))
            a.setCheckable(True)
            a.setChecked(n == self.active_char)

    def create_char(self):
        name = self.char_pick.currentText()
        data = self.settings_dict()
        data.update(starter_overrides(name))
        self.chars.save(name, data, list(self.remap))
        self.add_log("change", f"Character profile created: {name}")
        self.activate_char(name)

    def overwrite_char(self):
        it = self.char_list.currentItem()
        if not it:
            return
        self.chars.save(it.text(), self.settings_dict(), list(self.remap))
        self.add_log("change", f"Character profile updated: {it.text()}")

    def delete_char(self):
        it = self.char_list.currentItem()
        if not it:
            return
        if QMessageBox.question(self, "Delete profile", f"Delete the {it.text()} profile?") != QMessageBox.Yes:
            return
        self.chars.delete(it.text())
        if self.active_char == it.text():
            self.active_char = None
        self.refresh_chars()

    def activate_char(self, name):
        try:
            data = self.chars.load(name)
        except OSError:
            return
        tourney = self.tourney_on()
        if tourney:                       # store the real settings in the old profile, not the safe ones
            self.set_tourney(False, quiet=True)
        if self.active_char and self.active_char != name:
            self.chars.save(self.active_char, self.settings_dict(), list(self.remap))
        self.push_undo()
        self.apply_settings_dict(data["settings"])
        if tourney:
            self.set_tourney(True, quiet=True)
        if len(data.get("remap", [])) == REMAP_LEN:
            for i, v in enumerate(data["remap"]):
                self.remap[i] = int(v)
        self.active_char = name
        self.cfg["active_char"] = name
        self.save_appcfg()
        self.sync_ui()
        self.sync_remap()
        self.logged_snap = self.snapshot()
        self.refresh_chars()
        self.add_log("ok", f"Profile active: {name}")

    # ---------- trainer ----------
    def ff_toggle(self):
        t = self.trainer
        if t.ff_target is None:
            t.new_target()
            if not t.active:
                self.trainer_toggle()
        else:
            t.ff_target = None
        self.ff_btn.setText("Show target" if t.ff_target is None else "Hide target")
        self.update_trainer_ui()

    def trainer_toggle(self):
        on = not self.trainer.active
        self.trainer.set_active(on)
        self.practice_btn.setText("Stop practice" if on else "Start practice")
        if not on:
            self.commit_history()
        self.add_log("info", "Practice started: inputs are being graded." if on else
                     "Practice stopped: results saved.")
        self.update_trainer_ui()

    def trainer_reset(self):
        self.commit_history()
        self.trainer.reset()
        self.history.reset_marks()
        self.update_trainer_ui()

    def update_trainer_ui(self):
        for name, (rate, info, dots) in self.drill_ui.items():
            d = self.trainer.drills[name]
            rate.setText(f"{d.rate:.0f}%" if d.total else "–")
            if name == "Firefox angle" and self.trainer.ff_target is not None and self.trainer.active:
                info.setText(("Let go of the stick…   " if self.trainer.ff_wait else
                              f"TARGET: {show_angle(self.trainer.ff_target)}   ") + d.last)
            elif name == "Tilt / smash" and self.trainer.want_smash is None and d.last:
                n = self.trainer.tally
                rate.setText("–")
                info.setText(f"{n['tilt']} tilt · {n['smash']} smash   last: {d.last}   (not graded)")
            else:
                info.setText(f"{d.ok}/{d.total}   last: {d.last}" if d.total else
                             "No attempts yet." if self.trainer.active else "Paused: press Start practice.")
            dots.setText("".join(f"<span style='color:{OK if ok else WARN}'>●</span>" for ok in d.history))

    # ---------- calibration ----------
    def calib_start(self, kind, secs):
        self.calib = {"kind": kind, "end": time.time() + secs, "samples": []}
        self.polar.live = []
        lbl = self.cal_center if kind == "center" else self.cal_spin
        lbl.setText("Measuring… " + ("hands off!" if kind == "center" else "spin along the rim!"))

    def calib_step(self):
        c = self.calib
        s = self.state
        xy = (s[SI["rlx"]], s[SI["rly"]])
        c["samples"].append(xy)
        if c["kind"] == "spin":
            self.polar.live.append(xy)
        if time.time() < c["end"]:
            return
        self.calib = None
        if c["kind"] == "center":
            r = analyze_center(c["samples"])
            self.cal_result["center_dz"] = r["center_dz"]
            self.cal_center.setText(f"Offset {r['offset'][0]:+.3f}, {r['offset'][1]:+.3f}   noise {r['noise']:.3f}\n"
                                    f"Suggested center deadzone: {r['center_dz']:.2f} (now {self.S('center_dz'):.2f})")
        else:
            r = analyze_spin(c["samples"])
            self.polar.data = r["per_angle"]
            self.polar.update()
            if r["reach"] is None:
                self.cal_spin.setText(f"Only {r['coverage'] * 100:.0f}% of directions covered. Spin more laps and retry.")
                return
            self.cal_result["reach"] = r["reach"]
            self.cal_spin.setText(f"Weakest direction {r['weakest']:.3f}, strongest {r['strongest']:.3f}\n"
                                  f"Suggested full-reach radius: {r['reach']:.2f} (now {self.S('reach'):.2f})")
        self.cal_apply.setEnabled(bool(self.cal_result))

    def calib_apply(self):
        self.push_undo()
        for k, v in self.cal_result.items():
            self.set(k, v)
        self.sync_ui()
        self.add_log("change", "Calibration applied: " + ", ".join(f"{k}={v:g}" for k, v in self.cal_result.items()))

    # ---------- remap ----------
    def set_remap(self, slot, bit):
        self.remap[slot] = int(bit)

    def reset_remap(self):
        for i, v in enumerate(default_remap()):
            self.remap[i] = v
        self.sync_remap()

    def sync_remap(self):
        for slot, cb in self.combos.items():
            cb.setCurrentIndex(max(0, cb.findData(int(self.remap[slot]))))

    # ---------- dolphin ----------
    def dol_path(self):
        i = self.dol_target.currentIndex()
        return self.dol_cfgs[i][1] if self.dol_cfgs and i >= 0 else None

    def dol_msg(self, text, col):
        for l in (self.dol_status, self.remap_status):      # bottom and top of the page
            l.setText(text)
            l.setStyleSheet(f"color:{col};")

    def apply_dolphin(self):
        self.save_profile()          # the remap is already live in the engine; make it stick
        path = self.dol_path()
        if not path:
            return self.dol_msg("No Dolphin config found.", WARN)
        if dolphin.dolphin_running():
            return self.dol_msg("Remap saved and active. Dolphin config not written: Slippi Dolphin is "
                                "running, so close it and press Apply again.", WARN)
        vslot = int(self.state[SI["vslot"]])
        if vslot < 0:
            return self.dol_msg("Remap saved. Start the engine first, then press Apply again.", WARN)
        v = {k: s.value() for k, s in self.dol_sl.items()}
        vals = dolphin.ideal_values(vslot, v["radius"], v["c_radius"], v["trig"],
                                    self.dol_walk.isChecked(), self.dol_std.isChecked())
        try:
            bk = dolphin.apply(path, self.dol_port.currentText(), vals, os.path.join(DATA, "backups"))
        except OSError as e:
            return self.dol_msg(f"Failed: {e}", WARN)
        msg = (f"Applied to port {self.dol_port.currentText()}: XInput/{vslot}, radius {v['radius']}/"
               f"{v['c_radius']}, dead zone 0, trigger {v['trig']}%.")
        self.dol_msg(msg + "\nBackup: data/backups/" + os.path.basename(bk or "-"), OK)
        self.add_log("change", "Dolphin config " + msg)

    def restore_dolphin(self):
        path = self.dol_path()
        bdir = os.path.join(DATA, "backups")
        bks = sorted(f for f in os.listdir(bdir) if f.startswith("GCPadNew_")) if os.path.isdir(bdir) else []
        if not path or not bks:
            return self.dol_msg("No backup to restore.", WARN)
        if dolphin.dolphin_running():
            return self.dol_msg("Close Slippi Dolphin first.", WARN)
        dolphin.restore(path, os.path.join(bdir, bks[-1]))
        self.dol_msg(f"Restored {bks[-1]}.", OK)
        self.add_log("change", f"Dolphin config restored from {bks[-1]}")

    # ---------- replays ----------
    def build_replays(self):
        w, lay, _ = self.page("Slippi replays",
                              "Reads your .slp files: wavedash angles, flat (missed) wavedashes, wavelands, "
                              "L-cancel rate and stick usage per player.")
        c, cl = card("Folder")
        row = QHBoxLayout()
        self.rep_folder = label(self.cfg.get("replay_dir", slp.default_folder()), "dim", True)
        row.addWidget(self.rep_folder, 1)
        row.addWidget(button("Browse…", self.replay_browse))
        cl.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(button("Refresh list", self.replay_refresh))
        row.addWidget(button("Analyze selected", self.replay_analyze, "primary"))
        row.addWidget(button("Analyze last 10", lambda: self.replay_analyze(last=10)))
        cl.addLayout(row)
        self.rep_list = QListWidget()
        self.rep_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.rep_list.setMinimumHeight(160)
        cl.addWidget(self.rep_list)
        lay.addWidget(c)
        c, cl = card("Results")
        self.rep_table = QTableWidget(0, 7)
        self.rep_table.setHorizontalHeaderLabels(["Port · char", "Games", "Wavedash", "Avg angle",
                                                  "Flat", "Waveland", "L-cancel"])
        self.rep_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.rep_table.verticalHeader().hide()
        self.rep_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.rep_table.setStyleSheet(f"QTableWidget{{background:{BG}; border:none; gridline-color:{LINE};}}"
                                     f"QHeaderView::section{{background:{CARD}; color:{DIM}; border:none; padding:4px;}}")
        self.rep_table.setMinimumHeight(170)
        cl.addWidget(self.rep_table)
        self.rep_note = label("", "dim", True)
        cl.addWidget(self.rep_note)
        lay.addWidget(c)
        lay.addStretch()
        self.replay_refresh()
        return w

    def replay_browse(self):
        d = QFileDialog.getExistingDirectory(self, "Slippi replay folder", self.rep_folder.text())
        if d:
            self.cfg["replay_dir"] = d
            self.save_appcfg()
            self.rep_folder.setText(d)
            self.replay_refresh()

    def replay_refresh(self):
        self.rep_list.clear()
        folder = self.rep_folder.text()
        if not os.path.isdir(folder):
            self.rep_note.setText("Folder not found. In Slippi Launcher → Settings → Replays, check the replay "
                                  "folder and that saving replays is on, then Browse to it.")
            self.rep_files = []
            return
        self.rep_files = slp.recent_replays(folder, 200)
        for f in self.rep_files:
            self.rep_list.addItem(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(f)))}   "
                                  f"{os.path.basename(f)}")
        self.rep_note.setText(f"{len(self.rep_files)} replays found." if self.rep_files else "No .slp files here yet.")

    def replay_analyze(self, last=None):
        if last:
            files = self.rep_files[:last]
        else:
            files = [self.rep_files[self.rep_list.row(it)] for it in self.rep_list.selectedItems()]
        if not files:
            self.rep_note.setText("Select one or more replays first.")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        agg, errors = {}, 0
        try:
            for f in files:
                try:
                    res = slp.analyze(f)
                except (OSError, ValueError, struct_error):
                    errors += 1
                    continue
                for port, r in res.items():
                    key = f"P{port} · {r['character']}"
                    a = agg.setdefault(key, {"games": 0, "wd": 0, "ang": 0.0, "flat": 0, "wl": 0, "lok": 0, "ltot": 0})
                    a["games"] += 1
                    a["wd"] += r["wavedashes"]
                    a["ang"] += (r["wavedash_avg_angle"] or 0) * r["wavedashes"]
                    a["flat"] += r["flat_airdodges"]
                    a["wl"] += r["wavelands"]
                    a["lok"] += r["lcancel_ok"]
                    a["ltot"] += r["lcancel_total"]
        finally:
            QApplication.restoreOverrideCursor()
        self.rep_table.setRowCount(len(agg))
        for row, (key, a) in enumerate(sorted(agg.items())):
            vals = [key, a["games"], a["wd"], f"{a['ang'] / a['wd']:.1f}°" if a["wd"] else "–",
                    f"{a['flat']} ({100 * a['flat'] / (a['wd'] + a['flat']):.0f}%)" if a["wd"] + a["flat"] else "0",
                    a["wl"], f"{100 * a['lok'] / a['ltot']:.0f}% ({a['lok']}/{a['ltot']})" if a["ltot"] else "–"]
            for col, v in enumerate(vals):
                self.rep_table.setItem(row, col, QTableWidgetItem(str(v)))
        self.rep_note.setText(f"{len(files) - errors} replay(s) analyzed" + (f", {errors} unreadable." if errors else ".") +
                              " Avg angle: under 21° = max-length wavedash. Flat = airdodge from jumpsquat that "
                              "went into the air (stick Y inside the deadzone).")
        self.add_log("info", f"Analyzed {len(files) - errors} replay(s).")

    # ---------- snapback tuner ----------
    def tuner_start(self):
        self.tuner = {"measures": [], "armed": False, "due": None}
        self.tune_lbl.setText("Recording… 0/20 releases")

    def tuner_step(self):
        t = self.tuner
        s = self.state
        mag = math.hypot(s[SI["rlx"]], s[SI["rly"]])
        now = time.time()
        if t["due"] is None:
            if mag >= 0.6:
                t["armed"] = True
            elif t["armed"] and mag < 0.16:
                t["armed"] = False
                t["due"] = now + 0.25        # let it ring out, then read the 1 ms history
            return
        if now < t["due"]:
            return
        t["due"] = None
        n = 400
        i0 = self.hidx.value
        h = self.hist
        best = None
        for idx in (0, 2):                    # raw lx, raw ly
            tr = [h[((i0 - n + j) % HIST) * 4 + idx] for j in range(n)]
            m = snaptune.measure(tr)
            if m and (best is None or m["rebound_peak"] > best["rebound_peak"]):
                best = m
        if best:
            t["measures"].append(best)
        k = len(t["measures"])
        self.tune_lbl.setText(f"Recording… {k}/20 releases (last rebound {best['rebound_peak']:.2f})" if best
                              else f"Recording… {k}/20 releases")
        if k >= 20:
            self.tuner = None
            sug = snaptune.suggest(t["measures"])
            if not sug:
                self.tune_lbl.setText("Not enough clean releases. Try again.")
                return
            for key in ("fast_ms", "window_ms", "intent"):
                self.cal_result[key] = sug[key]
            self.tune_lbl.setText(
                f"Worst release {sug['worst_release_ms']} ms · worst rebound {sug['worst_peak']:.2f} lasting "
                f"{sug['worst_rebound_ms']} ms\nSuggested: fast-release {sug['fast_ms']} ms (now {self.S('fast_ms'):g}), "
                f"window {sug['window_ms']} ms (now {self.S('window_ms'):g}), intent {sug['intent']} "
                f"(now {self.S('intent'):g})")
            self.cal_apply.setEnabled(True)

    # ---------- share ----------
    def share_profile(self):
        return share.pack(self.active_char or "My setup", self.settings_dict(), list(self.remap))

    def share_apply(self, prof):
        self.push_undo()
        self.apply_settings_dict(prof["settings"])
        if len(prof.get("remap", [])) == REMAP_LEN:
            for i, v in enumerate(prof["remap"]):
                self.remap[i] = int(v)
        self.sync_ui()
        self.sync_remap()
        self.add_log("change", f"Imported profile: {prof.get('name', '?')}")

    def share_export_file(self):
        prof = self.share_profile()
        fn, _ = QFileDialog.getSaveFileName(self, "Export profile", os.path.join(EXPORTS, prof["name"] + ".mtprofile"),
                                            "Melee Tuner profile (*.mtprofile)")
        if fn:
            share.save_file(fn, prof)
            self.add_log("ok", f"Profile exported: {os.path.basename(fn)}")

    def share_import_file(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Import profile", EXPORTS, "Melee Tuner profile (*.mtprofile *.json)")
        if fn:
            try:
                self.share_apply(share.load_file(fn))
            except (OSError, ValueError) as e:
                self.add_log("warn", f"Import failed: {e}")

    def share_copy_code(self):
        QApplication.clipboard().setText(share.to_code(self.share_profile()))
        self.add_log("info", "Share code copied to clipboard.")

    def share_paste_code(self):
        code, ok = QInputDialog.getText(self, "Paste share code", "Code (starts with MT1:):",
                                        text=QApplication.clipboard().text())
        if ok and code:
            try:
                self.share_apply(share.from_code(code))
            except Exception as e:  # noqa: BLE001
                self.add_log("warn", f"Invalid share code: {e}")

    # ---------- obs / overlay ----------
    def obs_state(self):
        s = self.state
        gm, gd = int(round(self.S("gate_mode"))), self.S("oct_diag")
        gate = [[round(gate_radius(math.radians(i * 10), gm, gd) * math.cos(math.radians(i * 10)), 3),
                 round(gate_radius(math.radians(i * 10), gm, gd) * math.sin(math.radians(i * 10)), 3)]
                for i in range(36)]
        return {"raw": [s[SI["rlx"]], s[SI["rly"]]], "out": [s[SI["olx"]], s[SI["oly"]]],
                "craw": [s[SI["rrx"]], s[SI["rry"]]], "cout": [s[SI["orx"]], s[SI["ory"]]],
                "lt": s[SI["olt"]], "rt": s[SI["ort"]], "b": to_gc(int(s[SI["obuttons"]])), "gate": gate}

    def toggle_obs(self, on):
        try:
            if on and not self.obs.running:
                self.obs.start()
                self.add_log("ok", f"OBS input display on: http://127.0.0.1:{OBS_PORT}/")
            elif not on and self.obs.running:
                self.obs.stop()
                self.add_log("info", "OBS input display off.")
        except OSError as e:
            on = False
            self.add_log("warn", f"Could not start OBS display (port {OBS_PORT} busy?): {e}")
        self.cb_obs.setChecked(self.obs.running)
        self.cfg["obs_on"] = self.obs.running
        self.save_appcfg()

    def toggle_overlay(self, on=None):
        on = (not self.overlay.isVisible()) if on is None else on
        if on:
            pos = self.cfg.get("overlay_pos")
            if pos:
                self.overlay.move(*pos)
            self.overlay.show()
        else:
            self.overlay.hide()
        self.cb_overlay.setChecked(on)
        self.cfg["overlay_on"] = on
        self.save_appcfg()

    def current_preset_name(self):
        cur = tuple(int(self.S(k) >= 0.5) for k in ("notch_diag", "notch_wd", "notch_sd", "notch_ff", "notch_cust",
                                                     "notch_md", "notch_ffs"))
        for name, (d, wd, sd, ff, cu, _a, md, ffs) in NOTCH_PRESETS.items():
            if (d, wd, sd, ff, cu, md, ffs) == cur:
                return name
        return "custom"

    # ---------- hotkeys ----------
    # ---------- trainer history ----------
    def commit_history(self):
        self.history.commit(self.trainer, time.strftime("%Y-%m-%d"))
        self.refresh_history_chart()

    def refresh_history_chart(self):
        self.hist_chart.series = {n: self.history.series(n) for n in HistoryChart.COLORS}
        self.hist_chart.update()

    # ---------- reconnect watchdog ----------
    PROBE = ("import ctypes\n"
             "class G(ctypes.Structure):_fields_=[('a',ctypes.c_uint),('b',ctypes.c_ubyte*12)]\n"
             "x=ctypes.windll.xinput1_4\n"
             "print(','.join(str(i) for i in range(4) if x.XInputGetState(i,ctypes.byref(G()))==0))")

    def check_reconnect(self):
        """XInput inside a long-running process can miss a re-plugged pad. While disconnected,
        probe from a fresh process every 2 s; if a physical pad is there, restart the engine."""
        s = self.state
        alive = self.proc is not None and self.proc.is_alive()
        if not alive or not s[SI["running"]] or s[SI["connected"]]:
            self.disc_since = None
            return
        now = time.time()
        if self.disc_since is None:
            self.disc_since = now
            return
        if self.probe is not None:
            if self.probe.poll() is None:
                return
            out = (self.probe.stdout.read() or b"").decode().strip()
            self.probe = None
            slots = {int(x) for x in out.split(",") if x.strip().isdigit()}
            real = slots - {int(s[SI["vslot"]])}
            if real:
                self.add_log("ok", f"Controller found again on XInput/{min(real)}: restarting engine.")
                self.disc_since = None
                self.toggle_engine()          # stop
                self.start_engine()
            return
        if now - self.disc_since >= 2 and now >= self.probe_next:
            self.probe_next = now + 2
            try:
                self.probe = subprocess.Popen([sys.executable, "-c", self.PROBE], stdout=subprocess.PIPE,
                                              stderr=subprocess.DEVNULL, creationflags=0x08000000)
            except OSError:
                self.probe = None

    # ---------- dolphin auto sync ----------
    def check_dolphin_sync(self):
        vs = int(self.state[SI["vslot"]])
        if not (self.proc and self.proc.is_alive()) or vs < 0:
            return
        if not self.state[SI["running"]] or vs == self.last_vslot:
            return
        self.last_vslot = vs
        if not self.cfg.get("auto_sync", True):
            return
        path = self.dol_path()
        if not path:
            return
        res = dolphin.sync_device(path, self.dol_port.currentText(), vs, os.path.join(DATA, "backups"))
        if res == "updated":
            self.add_log("change", f"Auto sync: Dolphin port {self.dol_port.currentText()} → XInput/{vs} (backup saved)")
        elif res == "dolphin_running":
            self.add_log("warn", f"Virtual pad is XInput/{vs} but Dolphin points elsewhere. Close Dolphin to auto-fix, "
                                 f"or select XInput/{vs} in Dolphin.")

    # ---------- ruleset ----------
    def update_legal(self):
        n = len(notches_from(self.S)) if self.S("notch_on") >= 0.5 else 0
        res = legality.check(self.S, n)
        key = tuple(res)
        if key == getattr(self, "_legal_key", None):
            return
        self._legal_key = key
        col = {legality.OK: OK, legality.WARN: GOLD, legality.BAD: WARN}
        icon = {legality.OK: "✔", legality.WARN: "!", legality.BAD: "✖"}
        self.legal_lbl.setText("<br>".join(
            f"<span style='color:{col[st]}; font-weight:700'>{icon[st]} {item}</span>"
            f"<span style='color:{DIM}'> — {note}</span>" for st, item, note in res))
        bad = sum(st == legality.BAD for st, _, _ in res)
        self.legal_badge.setText(f"✖ Ruleset: {bad} issue{'s' * (bad != 1)}" if bad else "✔ Ruleset OK")
        self.legal_badge.setStyleSheet(f"color:{WARN if bad else OK};")

    # ---------- system ----------
    def set_autostart(self, on):
        try:
            autostart.set_enabled(on)
            self.add_log("change", f"Start with Windows: {'on' if on else 'off'}")
        except Exception as e:  # noqa: BLE001
            self.cb_auto.setChecked(autostart.enabled())
            self.add_log("warn", f"Could not change autostart: {e}")

    # ---------- export ----------
    def export_report(self):
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        fn = os.path.join(EXPORTS, "report_" + time.strftime("%Y-%m-%d_%H-%M-%S") + ".txt")
        on = {k: cb.isChecked() for k, cb in self.exp.items()}
        if on["alltime"] and os.path.exists(LOGFILE):
            with open(LOGFILE, encoding="utf-8") as f:
                lines = f.read().splitlines()
        else:
            lines = list(self.session_log)
        out = ["Melee Controller Tuner report", f"Generated: {now}",
               f"Character profile: {self.active_char or '-'}", ""]
        if on["settings"]:
            out += ["== Current settings =="]
            out += [f"  {SETTINGS[k][3]:<45} {self.settings[i]:g}   (default {SETTINGS[k][0]:g})"
                    for i, k in enumerate(SKEYS)]
            out += [f"  remap: {list(self.remap)}", ""]
        if on["latency"]:
            s = self.state
            out += ["== Latency & filter stats ==",
                    f"  engine processing  : {s[SI['lat_proc']]:.0f} us",
                    f"  virtual round-trip : {s[SI['lat_vig']]:.0f} us (max {s[SI['lat_vig_max']]:.0f})",
                    f"  controller interval: {s[SI['ctl_int']]:.2f} ms (min {s[SI['ctl_int_min']]:.2f})",
                    f"  engine loop        : {int(s[SI['loop_hz']])} Hz",
                    f"  snapbacks blocked  : {int(s[SI['blocked']])}, leaked: {int(s[SI['leaks']])}", ""]
        if on["trainer"]:
            out += ["== Trainer =="] + [f"  {d.name:<14} {d.ok}/{d.total} ({d.rate:.0f}%)  last: {d.last}"
                                       for d in self.trainer.drills.values()] + [""]
        if on["changes"]:
            out += ["== Setting changes =="] + ["  " + l for l in lines if "[change]" in l] + [""]
        if on["log"]:
            out += ["== Event log =="] + ["  " + l for l in lines if "[change]" not in l] + [""]
        with open(fn, "w", encoding="utf-8") as f:
            f.write("\n".join(out))
        self.add_log("ok", f"Report exported: exports/{os.path.basename(fn)}")
        os.startfile(EXPORTS)

    # ---------- engine ----------
    def start_engine(self):
        if self.proc and self.proc.is_alive():
            return
        self.stop_ev.clear()
        self.proc = mp.Process(target=engine_main, daemon=True,
                               args=(self.settings, self.state, self.hist, self.hidx, self.events,
                                     self.stop_ev, self.remap))
        self.proc.start()
        self.btn_run.setText("■  Stop")
        self.btn_run.setObjectName("danger")
        self.btn_run.style().unpolish(self.btn_run); self.btn_run.style().polish(self.btn_run)
        if hasattr(self, "tray_run"):
            self.tray_run.setText("Stop engine")
        self.add_log("info", "Engine started.")

    def toggle_engine(self):
        if self.proc and self.proc.is_alive():
            self.stop_ev.set()
            self.proc.join(2)
            self.btn_run.setText("▶  Start")
            self.btn_run.setObjectName("primary")
            self.btn_run.style().unpolish(self.btn_run); self.btn_run.style().polish(self.btn_run)
            self.tray_run.setText("Start engine")
            self.add_log("info", "Engine stopped. Virtual controller released.")
        else:
            self.start_engine()

    # ---------- log / banner ----------
    def add_log(self, kind, text):
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        line = f"{ts} [{kind}] {text}"
        self.session_log.append(line)
        try:
            with open(LOGFILE, "a", encoding="utf-8") as lf:
                lf.write(line + "\n")
        except OSError:
            pass
        if not hasattr(self, "log"):
            return
        it = QListWidgetItem(f"{ts}  {text}")
        it.setForeground(QColor({"warn": WARN, "error": WARN, "leak": RAW, "ok": OK,
                                 "change": "#a99dff"}.get(kind, FG)))
        self.log.insertItem(0, it)
        if self.log.count() > 400:
            self.log.takeItem(400)
        if kind in ("warn", "error"):
            self.banner.setText("⚠  " + text)
            self.banner.show()
            toast("Melee Controller Tuner", text)
        elif kind == "ok":
            self.banner.hide()
            if not self.isVisible() or "Profile active" in text:
                toast("Melee Controller Tuner", text)

    # ---------- timers ----------
    def fast_tick(self):
        s = self.state
        if s[SI["connected"]]:
            self.health.update(s[SI["rlx"]], s[SI["rly"]])
        self.trainer.jumpsquat = int(self.S("jumpsquat"))
        self.trainer.frame(s[SI["olx"]], s[SI["oly"]], s[SI["olt"]], s[SI["ort"]],
                           to_gc(int(s[SI["obuttons"]])), s[SI["rlx"]])
        step = self.combo.update(s[SI["buttons"]])
        if self.listen_step(int(s[SI["buttons"]])):
            return                     # waiting for a button to remap: do not run hotkeys
        if self.combo.last_hotkey:
            self.on_hotkey(self.combo.last_hotkey)
        if self.tuner:
            self.tuner_step()
        if step and self.S("hotkeys") >= 0.5:
            n = self.chars.neighbor(self.active_char, step)
            if n:
                self.activate_char(n)
        if self.calib:
            self.calib_step()

    def tick(self):
        try:
            while True:
                self.add_log(*self.events.get_nowait())
        except queue.Empty:
            pass
        self.track_changes()
        self.history_tick()
        self.session_tick()
        self.health_tick()
        self.update_legal()
        self.check_dolphin_sync()
        self.check_reconnect()
        if self.overlay.isVisible():
            self.overlay.update()
        if not self.isVisible() or self.isMinimized():
            return
        s = self.state
        alive = self.proc is not None and self.proc.is_alive()
        if alive and s[SI["running"]]:
            conn = s[SI["connected"]]
            mode = BAT_TYPES.get(int(s[SI["bat_type"]]), "?") if conn else "—"
            self.status.setStyleSheet(f"color:{OK if conn else WARN};")
            self.status.setText(f"{'CONNECTED' if conn else 'DISCONNECTED'}  ·  XInput/{int(s[SI['slot']])} → "
                                f"virtual XInput/{int(s[SI['vslot']])}  ·  {mode}  ·  "
                                f"{int(s[SI['in_hz']])} reports/s  ·  engine {int(s[SI['loop_hz']])} Hz")
        else:
            self.status.setStyleSheet(f"color:{DIM};")
            self.status.setText("Engine stopped")
        b, l = int(s[SI["blocked"]]), int(s[SI["leaks"]])
        self.stats.setText(f"Snapbacks blocked: {b}     Leaked: {l}  ({100 * l / b:.1f}%)" if b else
                           "Snapbacks blocked: 0     Leaked: 0")
        ci = s[SI["ctl_int"]]
        self.lat.setText(f"Engine processing  : {s[SI['lat_proc']]:7.0f} us\n"
                         f"Virtual round-trip : {s[SI['lat_vig']]:7.0f} us (max {s[SI['lat_vig_max']]:.0f})\n"
                         f"Controller interval: {ci:7.2f} ms (min {s[SI['ctl_int_min']]:.2f})  "
                         f"≈ {(1000 / ci if ci else 0):.0f} Hz\n"
                         f"Engine loop        : {int(s[SI['loop_hz']])} Hz")
        self.update_trainer_ui()
        self.update_buttons()
        self.update_home()
        self.pad.update()
        if self.notch_editor.isVisible():
            self.notch_editor.update()
        self.graph.update()
        if self.calib:
            self.polar.update()

    # ---------- window ----------
    def build_activation_server(self):
        """A second launch connects here (named pipe) and asks this window to come forward."""
        from PySide6.QtNetwork import QLocalServer
        self.act_server = QLocalServer(self)
        self.act_server.newConnection.connect(self.on_activate_request)
        if not self.act_server.listen(ACTIVATE_PIPE):
            self.add_log("warn", f"Activation pipe unavailable: {self.act_server.errorString()}")

    def on_activate_request(self):
        while self.act_server.hasPendingConnections():
            c = self.act_server.nextPendingConnection()
            c.disconnected.connect(c.deleteLater)
            c.disconnectFromServer()
        self.show_window()

    def show_window(self):
        self.showMaximized()
        self.raise_()
        self.activateWindow()
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.SetForegroundWindow(int(self.winId()))

    def closeEvent(self, e):
        mode = self.close_mode()
        if mode == "minimize":
            e.ignore()
            self.showMinimized()
            self.save_profile()
            return
        if mode == "tray" and self.tray.isVisible():
            e.ignore()
            self.hide()
            self.save_profile()
            if not self.cfg.get("tray_hint_shown"):
                self.tray.showMessage("Melee Tuner", "Still running in the tray. Right-click the icon to quit.")
                self.cfg["tray_hint_shown"] = True
                self.save_appcfg()
            return
        self.quit_app()

    def quit_app(self):
        self.commit_history()
        self.obs.stop()
        self.overlay.hide()
        self.save_profile()
        self.health.commit(time.strftime("%Y-%m-%d"))
        self.stop_ev.set()
        if self.proc:
            self.proc.join(2)
        self.tray.hide()
        QApplication.quit()


ACTIVATE_PIPE = "MeleeTuner.Activate"   # \\.\pipe\MeleeTuner.Activate


def main(start_hidden=False):
    mp.freeze_support()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(QSS)
    app.setWindowIcon(app_icon())
    w = Main(start_hidden=start_hidden)
    app._main = w
    sys.exit(app.exec())


if __name__ == "__main__":
    main("--tray" in sys.argv)
