"""Melee Tuner — PySide6 Hardware Instrument GUI.

The input engine runs in its own high-priority process (engine.py); this window displays live
telemetry and edits shared settings so UI painting never sits in the input path.
"""
import json
import math
import multiprocessing as mp
import os
import queue
import subprocess
import sys
import threading
import time
import webbrowser
from struct import error as struct_error

from PySide6.QtCore import QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QComboBox, QFileDialog,
                               QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QProgressBar, QPushButton, QRadioButton, QScrollArea, QSizePolicy,
                               QSlider, QStackedWidget, QSystemTrayIcon, QTabWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import audio, autostart, controllers, dolphin, driver, icons, legality, share, slp, snaptune, theme as T
from .calibration import analyze_center, analyze_spin
from .characters import JUMPSQUAT, CharacterStore, ComboWatcher, starter_overrides
from .engine import BAT_TYPES, HIST, SETTINGS, SI, SKEYS, engine_main
from .gate import GATE_NAMES, NOTCH_PRESETS, gate_radius, notches_from
from .obs_server import InputDisplayServer, PORT as OBS_PORT
from .remap_macro import (BITS, GC_FACE, LT_FULL, MACRO_SH, MACRO_WD, REMAP_LEN, RT_FULL,
                          default_remap, to_gc)
from .trainer import DEFAULT_TARGETS, DRILL_ORDER, Trainer, TrainerHistory, show_angle
from .widgets import (BTN, ElidedLabel, GraphView, HistoryChart, PadView, PolarView, ValueSlider,
                      WheelGuard, WrapCheck, button, card, fmt, keycap, label, reflow, step_of)

# Re-export theme & icon symbols for mixins, tools/build_exe.py, and tools/release_icon.py
BG, PANEL, CARD, LINE = T.BG, T.PANEL, T.CARD, T.LINE
FG, DIM, ACCENT = T.FG, T.DIM, T.ACCENT
DZ_MELEE = T.DZ_MELEE
RAW, OUT, WARN, OK, GOLD = T.RAW, T.OUT, T.WARN, T.OK, T.GOLD
QSS = T.QSS
shine_pixmap = icons.shine_pixmap
app_icon = icons.app_icon

# Portable zip & source keep data/ next to the exe; Program Files installs automatically store data in %APPDATA%\Melee Tuner
ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _resolve_base(root):
    if os.path.exists(os.path.join(root, "portable.flag")):
        return root
    try:
        probe = os.path.join(root, "data")
        os.makedirs(probe, exist_ok=True)
        tf = os.path.join(probe, ".write_test")
        with open(tf, "w", encoding="utf-8") as f:
            f.write("")
        os.remove(tf)
        return root
    except OSError:
        appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(appdata, "Melee Tuner")


BASE = _resolve_base(ROOT)
DATA = os.path.join(BASE, "data")
LOGDIR = os.path.join(DATA, "logs")
EXPORTS = os.path.join(BASE, "exports")
PROFILE = os.path.join(DATA, "profile.json")
APPCFG = os.path.join(DATA, "app.json")
LOGFILE = os.path.join(LOGDIR, "tuner.log")
for _d in (DATA, LOGDIR, EXPORTS):
    os.makedirs(_d, exist_ok=True)

GROUPS = [
    ("Snapback filter", ["filter_on", "window_ms", "intent", "fast_ms", "cfilter_on"]),
    ("Stick shaping", ["center_dz", "snap_deg", "csnap_deg", "reach"]),
    ("Gate", ["gate_mode", "oct_diag"]),
    ("Notches", ["notch_on", "_presets", "notch_snap", "notch_diag", "notch_wd", "wd_y",
                 "notch_md", "md_x", "notch_sd", "sd_y", "notch_ff", "ff_ang", "notch_ffs", "ffs_x", "notch_cust", "notch_ang"]),
    ("Triggers & rumble", ["trig_full", "trig_dead", "rumble"]),
    ("Laser assist (Falco / Fox · casual only)", ["laser_on", "laser_side"]),
    ("Controller hotkeys", ["hotkeys", "_hotkey_help"]),
    ("Macros (banned in tournament & ranked)", ["macro_on", "jumpsquat"]),
]
PRESET_CYCLE = list(NOTCH_PRESETS) + ["Off"]

DRILL_HINTS = {
    "Wavedash": "Press digital trigger with the stick down-sideways. Y must clear the 23u deadzone or the airdodge goes flat.",
    "Shield drop": "Hold shield, then roll down. First frame past -53u must land at or above -55u (vanilla window).",
    "Dashback": "Dash one way, then the other. Spending a frame in the opposite tilt zone (23u–64u) turns into a turnaround.",
    "L-cancel": "Jump, throw an aerial (A, Z, or C-stick), then light-press L/R or tap Z before landing to avoid 40f tech lockout.",
    "Ledgedash": "Drop from neutral (stick back or down), double-jump within 3 frames, then airdodge down-forward past 23u.",
    "Pivot laser": "Dash, snap opposite, jump, then press B after jumpsquat with |X| under 48u (0.60) so side B does not fire.",
    "Firefox angle": "Click Show target, hold the stick steady at that rim angle for 8 frames (3° tolerance), then release for the next.",
    "Tilt / smash": "From neutral: reaching 0.80 (64u) within 2 frames registers as smash, otherwise tilt. Pick a target to grade.",
}


def toast(title, text):
    """Lightweight native notification via Qt tray icon (no PowerShell subprocess spawning)."""
    app = QApplication.instance()
    win = getattr(app, "_main", None) if app else None
    if win is not None and hasattr(win, "notify"):
        win.notify(title, text)


# ---------------------------------------------------------------- main window
from .ui_safety import SafetyMixin  # noqa: E402
from .ui_controller import ControllerMixin  # noqa: E402
from .ui_stick import StickMixin  # noqa: E402
from .ui_game import GameMixin  # noqa: E402
from .overlay import Overlay  # noqa: E402


class Main(GameMixin, StickMixin, ControllerMixin, SafetyMixin, QMainWindow):
    driverProgress = Signal(int, str)
    driverFinished = Signal(bool, str)

    def __init__(self, start_hidden=False):
        super().__init__()
        self.setWindowTitle("Melee Tuner")
        self.setWindowIcon(app_icon())
        self.resize(1420, 880)
        self.setMinimumSize(640, 420)
        self.layout_mode = None

        self.settings = mp.Array("d", [SETTINGS[k][0] for k in SKEYS], lock=False)
        self.settings_gen = mp.Value("i", 1, lock=False)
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
        self._bg_div = 0
        self._last_pad_sig = None
        self._last_hist_idx = -1
        self._hw_next = 0.0
        self.detected_pads = []
        self._drv_installing = False
        self._vigem_cached = driver.vigem_installed()
        self._hidhide_cached = driver.hidhide_installed()

        self.obs = InputDisplayServer(self.obs_state)
        self.overlay = Overlay(self)
        self.load_profile(silent=True)
        self.init_history()
        self.init_sessions()
        self.init_health()
        self.init_game()

        self.driverProgress.connect(self._on_driver_progress)
        self.driverFinished.connect(self._on_driver_finished)

        self.build()
        self.build_tray()
        self.build_activation_server()
        QShortcut(QKeySequence.Undo, self).activated.connect(self.undo)
        QShortcut(QKeySequence("Ctrl+Q"), self).activated.connect(self.quit_app)
        self.start_engine()

        self.ui_timer = QTimer(self, timeout=self.tick, interval=33)
        self.ui_timer.start()
        self.fast_timer = QTimer(self, timeout=self.fast_tick, interval=16)
        self.fast_timer.start()
        self.hist_timer = QTimer(self, timeout=self.commit_history, interval=60000)
        self.hist_timer.start()

        if self.cfg.get("obs_on"):
            self.toggle_obs(True)
        if self.cfg.get("overlay_on"):
            self.toggle_overlay(True)
        if start_hidden and self.close_mode() != "tray":
            self.showMinimized()
        elif not start_hidden:
            self.showMaximized()
            if not self.cfg.get("wizard_done"):
                QTimer.singleShot(500, self.open_wizard)

    # ---------- notifications ----------
    def notify(self, title, text):
        if hasattr(self, "tray") and self.tray.isVisible():
            try:
                self.tray.showMessage(title, text, QSystemTrayIcon.Information, 3000)
            except Exception:
                pass

    # ---------- config ----------
    def load_appcfg(self):
        try:
            with open(APPCFG, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def close_mode(self):
        m = self.cfg.get("close_mode", "minimize")
        return m if m in ("minimize", "tray", "quit") else "minimize"

    def save_appcfg(self):
        with open(APPCFG, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=2)

    # ---------- build ----------
    def build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- Top Header Bar (52px, quiet Graphite chrome) ---
        header = QWidget(objectName="header")
        header.setFixedHeight(52)
        top = QHBoxLayout(header)
        top.setContentsMargins(16, 0, 16, 0)
        top.setSpacing(8)

        logo = QLabel()
        logo.setPixmap(shine_pixmap(24))
        top.addWidget(logo)
        self.brand = label("Melee Tuner", "brand")
        top.addWidget(self.brand)
        top.addSpacing(8)

        self.mode_group = QButtonGroup(self)
        seg = QFrame(objectName="mode_wrap")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(2)
        for i, t in enumerate(("Simple", "Pro")):
            b = QPushButton(t)
            b.setObjectName("mode")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip("Simple: goal-oriented Melee presets" if i == 0 else "Pro: full 1/80 unit sliders, angles, and macros")
            self.mode_group.addButton(b, i)
            sl.addWidget(b)
        self.mode_group.idClicked.connect(lambda i: self.set_mode("advanced" if i else "beginner"))
        seg.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        top.addWidget(seg)
        top.addSpacing(8)

        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet(f"color:{DIM}; font-size:9pt; background:transparent;")
        top.addWidget(self.status_dot)
        self.status = ElidedLabel("Starting engine…")
        self.status.setStyleSheet(f"color:{T.FG_SEC}; font-size:9.5pt; background:transparent;")
        top.addWidget(self.status, 1)

        self.live_btn = QPushButton("Live")
        self.live_btn.setObjectName("chip")
        self.live_btn.setIcon(icons.make_icon("live", 14, T.FG_SEC, T.FG))
        self.live_btn.setCheckable(True)
        self.live_btn.setCursor(Qt.PointingHandCursor)
        self.live_btn.toggled.connect(lambda _on: self.apply_layout(force=True))
        self.live_btn.hide()
        top.addWidget(self.live_btn)

        self.hdr_lock_btn = self.lock_button(compact=True)
        top.addWidget(self.hdr_lock_btn)

        self.legal_badge = QPushButton("Ruleset")
        self.legal_badge.setObjectName("chip")
        self.legal_badge.setCursor(Qt.PointingHandCursor)
        top.addWidget(self.legal_badge)

        self.char_badge = label("", "val")
        top.addWidget(self.char_badge)

        self.wiz_btn = button("Wizard", self.open_wizard, icon_name="setup")
        self.wiz_btn.setToolTip("Run guided setup wizard")
        top.addWidget(self.wiz_btn)
        self.btn_run = button("Stop", self.toggle_engine, "danger", "stop")
        top.addWidget(self.btn_run)
        outer.addWidget(header)

        # Subtle dismissible notification bar (never screams raw stacktraces)
        self.banner = label("", "banner")
        self.banner.hide()
        banner_wrap = QWidget()
        bw_lay = QVBoxLayout(banner_wrap)
        bw_lay.setContentsMargins(16, 8, 16, 0)
        bw_lay.setSpacing(0)
        bw_lay.addWidget(self.banner)
        self.banner_wrap = banner_wrap
        self.banner_wrap.hide()
        outer.addWidget(banner_wrap)

        # --- Main Workspace: Sidebar | Page Content | Live Hardware Instrument ---
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 16, 16)
        body.setSpacing(16)
        outer.addLayout(body, 1)

        self.nav = QListWidget(objectName="nav")
        self.nav.setFixedWidth(204)
        self.nav.setIconSize(QSize(16, 16))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        self.pages = {}
        self.nav_items = []

        def add_page(name, icon_key, widget):
            it = QListWidgetItem(icons.make_icon(icon_key, 16, T.FG_SEC, T.FG), f"  {name}")
            it.setToolTip(name)
            self.nav.addItem(it)
            self.nav_items.append((icon_key, name))
            self.stack.addWidget(widget)
            self.pages[name] = self.stack.count() - 1

        add_page("Home", "home", self.scroll(self.build_home()))
        add_page("Setup", "setup", self.inner_tabs([
            ("Hardware", self.build_hardware()),
            ("Calibrate", self.build_calibration()),
            ("Buttons", self.build_buttons()),
            ("Stick health", self.build_health()),
        ], key="setup_tabs"))
        add_page("Tuning", "tuning", self.scroll(self.build_tuning()))
        add_page("Profiles", "profiles", self.inner_tabs([
            ("Characters", self.build_profiles()),
            ("Remap && Dolphin", self.build_remap()),
            ("History", self.build_versions()),
        ], key="profiles_tabs"))
        add_page("Practice", "practice", self.inner_tabs([
            ("Trainer", self.build_trainer()),
            ("Replays", self.build_replays()),
        ], key="practice_tabs"))
        add_page("System", "system", self.scroll(self.build_system()))

        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.currentRowChanged.connect(lambda _i: self.live_btn.setChecked(False))
        self.nav.itemClicked.connect(lambda _i: self.live_btn.setChecked(False))
        self.nav.setCurrentRow(0)
        self.legal_badge.clicked.connect(lambda: self.goto("System"))
        body.addWidget(self.nav)

        self.stack.setMinimumWidth(320)
        self.stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        body.addWidget(self.stack, 6)

        # --- Right Pane: Live Hardware Instrument + Dual-Channel Oscilloscope ---
        self.pad = PadView(self)
        self.graph = GraphView(self)
        fr = QFrame(objectName="live_shell")
        fl = QVBoxLayout(fr)
        fl.setContentsMargins(12, 12, 12, 12)
        fl.setSpacing(8)

        legend = QHBoxLayout()
        legend.setSpacing(10)
        legend.addWidget(label("Live instrument", "h2"))
        self.live_mode_tag = label("Virtual pad", "keycap")
        legend.addWidget(self.live_mode_tag)
        legend.addStretch()
        for txt, col in (("● Output", OUT), ("○ Raw", RAW)):
            l = QLabel(txt)
            l.setStyleSheet(f"color:{col}; font-size:8.5pt; font-weight:500; background:transparent;")
            legend.addWidget(l)
        fl.addLayout(legend)
        fl.addWidget(self.pad, 5)
        fl.addWidget(self.graph, 3)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.stats = label("Snapbacks blocked: 0 · Leaked: 0", "dim")
        self.stats.setStyleSheet(f"font-family:'Cascadia Mono','Consolas',monospace; font-size:9pt; color:{T.FG_SEC}; background:transparent;")
        foot.addWidget(self.stats, 1)
        fl.addLayout(foot)

        self.live_frame = fr
        self.body = body
        # Add top margin cleanly via wrapper or direct stretch
        live_wrap = QWidget()
        lw_lay = QVBoxLayout(live_wrap)
        lw_lay.setContentsMargins(0, 16, 0, 0)
        lw_lay.addWidget(fr)
        self.live_wrap = live_wrap
        body.addWidget(live_wrap, 5)

        self.set_mode(self.cfg.get("mode", "beginner"), save=False)
        self.sync_lock()
        self.apply_layout(force=True)
        self.wheel_guard = WheelGuard(self)
        self.wheel_guard.protect(self)

    # ---------- responsive layout ----------
    def layout_name(self):
        w = self.width()
        return "wide" if w >= 1220 else ("medium" if w >= 880 else "compact")

    def apply_layout(self, force=False):
        m = self.layout_name()
        if m == self.layout_mode and not force:
            self.fit_live()
            return
        self.layout_mode = m
        wide, compact = m == "wide", m == "compact"
        for i, (_ic, name) in enumerate(self.nav_items):
            it = self.nav.item(i)
            it.setText(f"  {name}" if wide else "")
            it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter if wide else Qt.AlignCenter)
        self.nav.setFixedWidth(204 if wide else 56)
        self.nav.setStyleSheet("" if wide else "QListWidget#nav::item { padding: 0px 14px; }")
        self.brand.setVisible(wide)
        self.wiz_btn.setVisible(wide)
        self.char_badge.setVisible(not compact and bool(self.active_char))
        self.live_btn.setVisible(compact)
        if not compact:
            self.live_btn.blockSignals(True)
            self.live_btn.setChecked(False)
            self.live_btn.blockSignals(False)
        show_live = (not compact) or self.live_btn.isChecked()
        self.live_wrap.setVisible(show_live)
        self.stack.setVisible(not (compact and show_live))
        self.live_wrap.setMinimumWidth(0)
        self.live_wrap.setMaximumWidth(360 if m == "medium" else 16777215)
        self.body.setStretch(1, 7)
        self.body.setStretch(2, 5)
        self.fit_live()
        self._reflow_grids()

    def _reflow_grids(self):
        w = self.stack.width()
        if hasattr(self, "home_grid"):
            reflow(self.home_grid, self.home_widgets, 1 if w < 460 else (4 if w >= 860 else 2))
            reflow(self.qa_grid, self.qa_widgets, 1 if w < 460 else (3 if w >= 780 else 2))
        if hasattr(self, "ready_grid"):
            reflow(self.ready_grid, self.ready_tiles, 1 if w < 720 else 3)

    def fit_live(self):
        self.graph.setVisible(self.height() >= 560 or (self.layout_mode == "compact" and self.height() >= 480))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.apply_layout()
        self._reflow_grids()

    def goto(self, name):
        self.nav.setCurrentRow(self.pages[name])

    def inner_tabs(self, items, key=None):
        t = QTabWidget()
        t.tabBar().setUsesScrollButtons(False)
        t.setContentsMargins(0, 8, 0, 0)
        for name, wdg in items:
            t.addTab(self.scroll(wdg), name)
        if key:
            setattr(self, key, t)
        return t

    # ---------- 1-Click Readiness Flow + ViGEmBus Installer ----------
    def build_readiness(self):
        f = QFrame(objectName="readiness")
        f.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        self.ready_title = label("Setup checklist", "h2")
        hdr.addWidget(self.ready_title)
        self.ready_summary = label("", "dim", True)
        hdr.addWidget(self.ready_summary)
        lay.addLayout(hdr)

        self.ready_body = QWidget()
        rb_lay = QVBoxLayout(self.ready_body)
        rb_lay.setContentsMargins(0, 0, 0, 0)
        rb_lay.setSpacing(8)

        grid = QGridLayout()
        grid.setSpacing(8)
        self.ready_grid = grid
        self.ready_tiles = []

        def mk_tile(step_num, title):
            tile = QFrame(objectName="step_tile")
            tl = QVBoxLayout(tile)
            tl.setContentsMargins(12, 10, 12, 10)
            tl.setSpacing(4)
            top_r = QHBoxLayout()
            top_r.setSpacing(6)
            dot = QLabel("●")
            dot.setStyleSheet(f"color:{DIM}; font-size:8pt;")
            top_r.addWidget(dot)
            top_r.addWidget(label(f"{step_num}. {title}", "h2"))
            top_r.addStretch()
            tl.addLayout(top_r)
            st = label("", "dim", True)
            tl.addWidget(st)
            self.ready_tiles.append(tile)
            return tile, tl, dot, st

        t1, l1, self.rd_drv_dot, self.rd_drv_lbl = mk_tile("1", "Virtual driver")
        self.rd_drv_btn = button("Install ViGEmBus", self.start_vigem_install, "primary", "download")
        l1.addWidget(self.rd_drv_btn)
        self.rd_drv_prog = QProgressBar()
        self.rd_drv_prog.setRange(0, 100)
        self.rd_drv_prog.hide()
        l1.addWidget(self.rd_drv_prog)
        l1.addStretch()

        t2, l2, self.rd_pad_dot, self.rd_pad_lbl = mk_tile("2", "Controller")
        self.rd_pad_btn = button("Hardware presets", lambda: (self.goto("Setup"), self.setup_tabs.setCurrentIndex(0)))
        l2.addWidget(self.rd_pad_btn)
        l2.addStretch()

        t3, l3, self.rd_dol_dot, self.rd_dol_lbl = mk_tile("3", "Slippi Dolphin")
        self.rd_dol_btn = button("Sync Dolphin", self.quick_sync_dolphin, "primary")
        l3.addWidget(self.rd_dol_btn)
        l3.addStretch()

        for i, tile in enumerate((t1, t2, t3)):
            grid.addWidget(tile, i, 0)
        rb_lay.addLayout(grid)
        lay.addWidget(self.ready_body)
        return f

    def start_vigem_install(self):
        if self._drv_installing:
            return
        self._drv_installing = True
        self.rd_drv_btn.setEnabled(False)
        self.rd_drv_btn.setText("Installing…")
        self.rd_drv_prog.setValue(0)
        self.rd_drv_prog.show()
        if hasattr(self, "hw_drv_btn"):
            self.hw_drv_btn.setEnabled(False)
            self.hw_drv_btn.setText("Installing…")

        cache_dir = os.path.join(DATA, "drivers")

        def worker():
            ok, msg = driver.install_vigem(
                ROOT, cache_dir,
                progress_cb=lambda pct, txt: self.driverProgress.emit(pct, txt),
                force=True,
            )
            self.driverFinished.emit(ok, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _on_driver_progress(self, pct, txt):
        self.rd_drv_prog.setValue(max(0, min(100, pct)))
        self.rd_drv_lbl.setText(txt)
        if hasattr(self, "hw_drv_lbl"):
            self.hw_drv_lbl.setText(txt)

    def _on_driver_finished(self, ok, msg):
        self._drv_installing = False
        self._vigem_cached = driver.vigem_installed()
        self.rd_drv_prog.hide()
        self.rd_drv_btn.setEnabled(True)
        self.rd_drv_btn.setText("Install ViGEmBus")
        if hasattr(self, "hw_drv_btn"):
            self.hw_drv_btn.setEnabled(True)
            self.hw_drv_btn.setText("Reinstall ViGEmBus" if self._vigem_cached else "Install ViGEmBus")
        if ok:
            self.add_log("ok", msg)
            audio.play_cue("ready", self.cfg.get("sound_cues", True))
            # Hot-restart engine so virtual Xbox 360 controller comes online immediately without app restart
            if self.proc and self.proc.is_alive():
                self.stop_ev.set()
                self.proc.join(2)
            self.start_engine()
        else:
            self.add_log("warn", msg)
            self.rd_drv_lbl.setText(msg)

    def quick_sync_dolphin(self):
        self.refresh_dolphin_list()
        if not self.dol_cfgs:
            self.goto("Profiles")
            self.profiles_tabs.setCurrentIndex(1)
            self.add_log("info", "Select your Slippi or Dolphin folder in Remap & Dolphin")
            return
        self.apply_dolphin()

    def update_readiness(self):
        if not hasattr(self, "ready_title"):
            return
        s = self.state
        vigem_ok = bool(s[SI["vigem_ok"]]) or self._vigem_cached
        conn = bool(s[SI["running"]] and s[SI["connected"]])
        vslot = int(s[SI["vslot"]])

        # Step 1: Driver
        if self._drv_installing:
            self.rd_drv_dot.setStyleSheet(f"color:{ACCENT}; font-size:8pt;")
        elif vigem_ok:
            self.rd_drv_dot.setStyleSheet(f"color:{OK}; font-size:8pt;")
            self.rd_drv_lbl.setText(f"ViGEmBus ready · Virtual XInput/{vslot}" if vslot >= 0 else "ViGEmBus installed · Starting virtual pad")
            self.rd_drv_btn.hide()
        else:
            broken = driver.vigem_service_broken()
            self.rd_drv_dot.setStyleSheet(f"color:{GOLD}; font-size:8pt;")
            self.rd_drv_lbl.setText(
                "Old or broken ViGEmBus detected (bus device missing) — click below to repair/upgrade to v1.22.0"
                if broken else
                "Not installed yet — Live Preview is active, click below to enable Slippi output"
            )
            self.rd_drv_btn.setText("Repair ViGEmBus" if broken else "Install ViGEmBus")
            self.rd_drv_btn.show()

        # Step 2: Controller
        pad_name = self.detected_pads[0]["name"] if self.detected_pads else f"XInput/{int(s[SI['slot']])}"
        if conn:
            mode = BAT_TYPES.get(int(s[SI["bat_type"]]), "connected")
            self.rd_pad_dot.setStyleSheet(f"color:{OK}; font-size:8pt;")
            self.rd_pad_lbl.setText(f"{pad_name} · {mode} · {int(s[SI['in_hz']])} Hz")
            self.rd_pad_btn.hide()
        else:
            self.rd_pad_dot.setStyleSheet(f"color:{WARN}; font-size:8pt;")
            self.rd_pad_lbl.setText("Plug in any XInput controller (8BitDo, Xbox, or XInput bridge)")
            self.rd_pad_btn.show()

        # Step 3: Dolphin
        dol_path = self.dol_path()
        port = self.dol_port.currentText() if hasattr(self, "dol_port") else "1"
        dcode, dcur = dolphin.port_status(dol_path, port, vslot)
        dol_ready = dcode == "ready"
        if dol_ready:
            self.rd_dol_dot.setStyleSheet(f"color:{OK}; font-size:8pt;")
            self.rd_dol_lbl.setText(f"Port {port} points to XInput/{vslot}/Gamepad")
            self.rd_dol_btn.hide()
        elif dcode == "no_virtual_pad":
            self.rd_dol_dot.setStyleSheet(f"color:{DIM}; font-size:8pt;")
            self.rd_dol_lbl.setText("Install ViGEmBus first to assign the virtual slot")
            self.rd_dol_btn.hide()
        elif dcode == "missing_config":
            self.rd_dol_dot.setStyleSheet(f"color:{GOLD}; font-size:8pt;")
            self.rd_dol_lbl.setText("Slippi config not found yet — open Slippi once or browse folder")
            self.rd_dol_btn.setText("Locate Dolphin")
            self.rd_dol_btn.show()
        elif dcode == "needs_tuning":
            self.rd_dol_dot.setStyleSheet(f"color:{GOLD}; font-size:8pt;")
            self.rd_dol_lbl.setText(f"Port {port} uses XInput/{vslot}, but Dolphin still has {dcur} (want Radius 63, DZ 0) — close Dolphin and click below")
            self.rd_dol_btn.setText("Apply ideal values")
            self.rd_dol_btn.show()
        else:
            self.rd_dol_dot.setStyleSheet(f"color:{GOLD}; font-size:8pt;")
            self.rd_dol_lbl.setText(f"Port {port} currently uses {dcur or 'none'} — sync to XInput/{vslot}")
            self.rd_dol_btn.setText("Sync Dolphin")
            self.rd_dol_btn.show()

        all_ok = vigem_ok and conn and dol_ready
        self.ready_body.setVisible(not all_ok)
        if all_ok:
            self.ready_title.setText("Ready for Slippi")
            self.ready_summary.setText(f"{pad_name} → virtual XInput/{vslot} · Dolphin Port {port} synced")
            self.ready_summary.setStyleSheet(f"color:{OK}; font-size:9pt; background:transparent;")
            self.ready_title.parentWidget().updateGeometry()
        else:
            self.ready_title.setText("Setup checklist")
            self.ready_summary.setText("Complete these steps once on a new PC — no Python or manual driver hunting needed")
            self.ready_summary.setStyleSheet(f"color:{T.FG_SEC}; font-size:9pt; background:transparent;")
            self.ready_title.parentWidget().updateGeometry()

    # ---------- home ----------
    def build_home(self):
        w, lay, _ = self.page("Home", "Live status, one-click setup readiness, and recent Slippi sessions")
        lay.addWidget(self.build_readiness())

        grid = QGridLayout()
        grid.setSpacing(12)
        self.home_cards = {}
        self.home_widgets, self.qa_widgets = [], []
        for i, (key, title) in enumerate((("conn", "Controller"), ("profile", "Active profile"),
                                          ("snap", "Snapback filter"), ("rules", "Ruleset"))):
            f = QFrame(objectName="stat")
            fl = QVBoxLayout(f)
            fl.setContentsMargins(16, 14, 16, 14)
            fl.setSpacing(4)
            fl.addWidget(label(title, "section_cap"))
            big = label("–", "big")
            sub = label("", "muted", True)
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
        acts = [
            ("Run setup wizard", self.open_wizard, "primary", "setup"),
            ("Apply to Dolphin", lambda: (self.goto("Profiles"), self.profiles_tabs.setCurrentIndex(1), self.apply_dolphin()), None, "gamepad"),
            ("Practice", lambda: self.goto("Practice"), None, "practice"),
            ("Toggle overlay", lambda: self.toggle_overlay(), None, "overlay"),
            ("Export report", self.export_report, None, "export"),
            (None, None, None, None),
        ]
        for i, (t, cb, kind, ic) in enumerate(acts):
            b = button(t, cb, kind, ic) if t else self.tourney_button()
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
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
        self.log.setMinimumHeight(200)
        cl.addWidget(self.log)
        lay.addWidget(c)
        lay.addStretch()
        return w

    def update_home(self):
        s = self.state
        running = bool(s[SI["running"]])
        conn = bool(running and s[SI["connected"]])
        vigem = bool(s[SI["vigem_ok"]])

        big, sub = self.home_cards["conn"]
        if conn and vigem:
            big.setText("Connected")
            big.setStyleSheet(f"color:{OK};")
        elif conn:
            big.setText("Preview")
            big.setStyleSheet(f"color:{GOLD};")
        elif running:
            big.setText("Waiting")
            big.setStyleSheet(f"color:{WARN};")
        else:
            big.setText("Stopped")
            big.setStyleSheet(f"color:{DIM};")
        vtxt = f"virtual XInput/{int(s[SI['vslot']])}" if vigem else "preview mode"
        sub.setText(f"{BAT_TYPES.get(int(s[SI['bat_type']]), 'idle') if conn else 'no controller'} · {vtxt} · {int(s[SI['in_hz']])} Hz")

        big, sub = self.home_cards["profile"]
        big.setText(self.active_char or "Default")
        sub.setText("Back + D-pad ←/→ to cycle" if self.chars.names() else "Create per-character setups in Profiles")

        big, sub = self.home_cards["snap"]
        b, l = int(s[SI["blocked"]]), int(s[SI["leaks"]])
        on = self.S("filter_on") >= 0.5
        big.setText(f"{self.snap_level_name()}" if on else "Off")
        sub.setText(f"{b} blocked · {l} leaked" + (f" ({100 * l / b:.1f}%)" if b else ""))

        big, sub = self.home_cards["rules"]
        bad = sum(st == legality.BAD for st, _, _ in getattr(self, "_legal_key", ()) or ())
        big.setText("Legal" if not bad else f"{bad} issue{'s' * (bad != 1)}")
        big.setStyleSheet(f"color:{OK if not bad else WARN};")
        sub.setText("2024 proposal & Conch drafts")

        self.update_readiness()

    # ---------- hardware & driver tab (Setup -> Controller & driver) ----------
    def build_hardware(self):
        w, lay, _ = self.page(
            "Controller & driver",
            "Auto-detects connected XInput hardware, applies starting presets, and manages the virtual controller driver"
        )
        c, cl = card("Connected hardware", "Starting presets dial in snapback, center deadzone, reach, and GameCube octagon gate per controller family")
        self.hw_detected_lbl = label("Scanning connected HID gamepads…", "dim", True)
        cl.addWidget(self.hw_detected_lbl)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.hw_preset_cb = QComboBox()
        self.hw_preset_cb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        for name in controllers.CONTROLLER_PRESETS:
            self.hw_preset_cb.addItem(name)
        self.hw_preset_cb.currentTextChanged.connect(self._update_hw_preset_note)
        row.addWidget(self.hw_preset_cb, 1)
        row.addWidget(button("Apply preset", self.apply_controller_preset, "primary"))
        cl.addLayout(row)
        self.hw_preset_note = label("", "muted", True)
        cl.addWidget(self.hw_preset_note)
        self._update_hw_preset_note(self.hw_preset_cb.currentText())
        lay.addWidget(c)

        c, cl = card("Virtual controller driver (ViGEmBus)",
                     "Creates a virtual Xbox 360 pad so Slippi Dolphin receives filtered, notch-shaped Melee coordinates")
        self.hw_drv_lbl = label("", "dim", True)
        cl.addWidget(self.hw_drv_lbl)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.hw_drv_btn = button("Install ViGEmBus", self.start_vigem_install, "primary", "download")
        row.addWidget(self.hw_drv_btn)
        row.addWidget(button("Release page", lambda: webbrowser.open(driver.VIGEM_RELEASES_PAGE)))
        cl.addLayout(row)
        lay.addWidget(c)

        c, cl = card("Double-input protection (HidHide & Dolphin port)",
                     "Prevents Slippi Dolphin from reading both your physical pad and the virtual pad at once")
        self.hw_hid_lbl = label("", "dim", True)
        cl.addWidget(self.hw_hid_lbl)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(button("HidHide releases", lambda: webbrowser.open(driver.HIDHIDE_RELEASES_PAGE)))
        row.addWidget(button("Remap && Dolphin", lambda: (self.goto("Profiles"), self.profiles_tabs.setCurrentIndex(1))))
        cl.addLayout(row)
        lay.addWidget(c)
        lay.addStretch()
        self.refresh_hardware_info()
        return w

    def _update_hw_preset_note(self, name):
        info = controllers.CONTROLLER_PRESETS.get(name)
        if info and hasattr(self, "hw_preset_note"):
            self.hw_preset_note.setText(info["note"])

    def apply_controller_preset(self):
        if not self.guard_unlocked("apply a controller preset"):
            return
        name = self.hw_preset_cb.currentText()
        info = controllers.CONTROLLER_PRESETS.get(name)
        if not info:
            return
        self.push_undo()
        for k, v in info["settings"].items():
            self.set(k, v)
        self.sync_ui()
        self.add_log("change", f"Controller preset applied: {name}")

    def refresh_hardware_info(self):
        self.detected_pads = controllers.detect_connected_controllers()
        self._vigem_cached = driver.vigem_installed()
        self._hidhide_cached = driver.hidhide_installed()
        if hasattr(self, "hw_detected_lbl"):
            if self.detected_pads:
                names = ", ".join(f"{p['name']} (recommended: {p['preset']})" for p in self.detected_pads)
                self.hw_detected_lbl.setText(f"Detected: {names}")
                rec_preset = self.detected_pads[0]["preset"]
                idx = self.hw_preset_cb.findText(rec_preset)
                if idx >= 0 and not self.cfg.get("hw_preset_picked"):
                    self.hw_preset_cb.setCurrentIndex(idx)
            else:
                self.hw_detected_lbl.setText("No USB/HID gamepad detected yet — plug in your controller or choose a preset manually")
        if hasattr(self, "hw_drv_lbl") and not self._drv_installing:
            if self._vigem_cached:
                self.hw_drv_lbl.setText(f"ViGEmBus bus driver is active and responding (target v{driver.VIGEM_VERSION})")
                self.hw_drv_btn.setText("Reinstall ViGEmBus")
            elif driver.vigem_service_broken():
                self.hw_drv_lbl.setText("ViGEmBus service exists, but its virtual bus device is missing or outdated (e.g. v1.17). Click Repair ViGEmBus to upgrade to v1.22.0.")
                self.hw_drv_btn.setText("Repair ViGEmBus")
            else:
                self.hw_drv_lbl.setText("ViGEmBus is not installed — click Install ViGEmBus for automatic verified download and setup")
                self.hw_drv_btn.setText("Install ViGEmBus")
        if hasattr(self, "hw_hid_lbl"):
            lvl, head, detail = controllers.double_input_status(int(self.state[SI["vslot"]]), self._hidhide_cached)
            col = OK if lvl == "ok" else (GOLD if lvl == "warn" else T.FG_SEC)
            self.hw_hid_lbl.setText(f"<span style='color:{col}; font-weight:600'>{head}</span><br>{detail}")

    # ---------- tuning ----------
    SNAP_LEVELS = {"Off": None, "Light": (70, 0.60, 45), "Normal": (100, 0.70, 55), "Strong": (140, 0.80, 65)}
    SHIELD_LEVELS = {"Light": 0.70, "Normal": 0.85, "Hard": 0.95}

    def build_tuning(self):
        w, lay, head = self.page("Tuning", "Changes apply live — hover any control for Melee unit explanations; double-click a slider to reset")
        head.addWidget(keycap("Ctrl+Z"))
        head.addWidget(button("Undo", self.undo, icon_name="undo"))
        head.addWidget(self.lock_button())

        c, cl = card("Quick tuning", "Goal-oriented Melee presets — switch to Pro in the top bar for every 1/80 unit slider")
        self.quick = {}

        def segrow(title, key, options, cb, tip_key=None, cols=3):
            lbl = label(title, "section_cap")
            if tip_key and tip_key in T.GLOSSARY:
                lbl.setToolTip(T.GLOSSARY[tip_key])
            cl.addWidget(lbl)
            row = QGridLayout()
            row.setSpacing(6)
            grp = QButtonGroup(self)
            for i, o in enumerate(options):
                b = QPushButton(o)
                b.setObjectName("seg")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                if tip_key and tip_key in T.GLOSSARY:
                    b.setToolTip(T.GLOSSARY[tip_key])
                grp.addButton(b, i)
                b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                row.addWidget(b, i // cols, i % cols)
            grp.idClicked.connect(lambda i, options=options: cb(options[i]))
            cl.addLayout(row)
            self.quick[key] = (grp, options)

        segrow("Snapback protection", "snap", list(self.SNAP_LEVELS), self.set_snap_level, "filter_on", cols=4)
        segrow("Stick gate", "gate", ["Circle", "GC octagon", "Square"],
               lambda o: self._quick_set("gate_mode", ["Circle", "GC octagon", "Square"].index(o)), "gate_mode", cols=3)
        segrow("Melee virtual notches", "notch", PRESET_CYCLE, self.apply_notch_preset, "notch_on", cols=3)
        segrow("Shield trigger feel", "shield", list(self.SHIELD_LEVELS),
               lambda o: self._quick_set("trig_full", self.SHIELD_LEVELS[o]), "trig_full", cols=3)
        segrow("Laser assist (Falco / Fox · not tournament legal)", "laser", ["Off", "On"],
               lambda o: self.set_laser(o == "On"), "laser_on", cols=2)
        cl.addWidget(label("Laser assist keeps |X| below 48u (0.60) for 50 ms around B so neutral lasers fire cleanly. "
                           "Hold full sideways for 0.3 s or hold LB + B for side B.", "muted", True))
        lay.addWidget(c)
        lay.addWidget(self.notch_card())
        lay.addWidget(self.advice_card())
        self.adv_box = self.build_settings()
        lay.addWidget(self.adv_box)
        lay.addStretch()
        return w

    def _quick_set(self, key, val):
        if not self.guard_unlocked("change tuning presets"):
            self.sync_ui()
            return
        if self.tourney_on() and key == "gate_mode" and val != 1:
            self.add_log("info", "Gate stays on GC octagon while Tournament mode is active")
            self.sync_ui()
            return
        self.push_undo()
        self.set(key, val)
        self.sync_ui()

    def snap_level_name(self):
        cur = (self.S("window_ms"), self.S("intent"), self.S("fast_ms"))
        if self.S("filter_on") < 0.5:
            return "Off"
        for n, v in self.SNAP_LEVELS.items():
            if v and all(abs(a - b) < 1e-6 for a, b in zip(v, cur)):
                return n
        return "Custom"

    def set_snap_level(self, name):
        if not self.guard_unlocked("change snapback level"):
            self.sync_ui()
            return
        self.push_undo()
        v = self.SNAP_LEVELS[name]
        if v is None:
            self.set("filter_on", 0)
        else:
            self.set("filter_on", 1)
            for k, x in zip(("window_ms", "intent", "fast_ms"), v):
                self.set(k, x)
        self.sync_ui()
        self.add_log("change", f"Snapback protection: {name}")

    def set_laser(self, on):
        if not self.guard_unlocked("toggle laser assist"):
            self.sync_ui()
            return
        if on and self.tourney_on():
            self.add_log("info", "Laser assist stays off while Tournament mode is active")
            on = False
        self.push_undo()
        self.set("laser_on", int(on))
        self.sync_ui()

    def sync_quick(self):
        if not hasattr(self, "quick"):
            return
        sel = {
            "snap": self.snap_level_name(),
            "laser": "On" if self.S("laser_on") >= 0.5 else "Off",
            "gate": ["Circle", "GC octagon", "Square"][int(self.S("gate_mode"))],
            "notch": self.current_preset_name() if self.S("notch_on") >= 0.5 else "Off",
            "shield": next((n for n, v in self.SHIELD_LEVELS.items() if abs(v - self.S("trig_full")) < 1e-6), None),
        }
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
        if not self.guard_unlocked("run the setup wizard"):
            return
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
        w.setMinimumWidth(0)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(20, 16, 16, 16)
        lay.setSpacing(12)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label(title, "h1"))
        head.addStretch()
        lay.addLayout(head)
        if subtitle:
            lay.addWidget(label(subtitle, "dim", True))
        return w, lay, head

    # ----- Pro mode grouped settings -----
    def build_settings(self):
        w, lay, _ = self.page("Pro parameters", "Exact Melee coordinates (1 unit = 1/80), timing windows (ms), and angles (deg)")
        lay.setContentsMargins(0, 8, 0, 0)
        for title, keys in GROUPS:
            c, cl = card(title)
            for k in keys:
                self.build_setting(cl, k)
            lay.addWidget(c)
        c, cl = card("Diagnostic report")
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
        cl.addWidget(button("Export report", self.export_report, "primary", "export"))
        lay.addWidget(c)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(button("Save profile", self.save_profile, "primary"))
        row.addWidget(button("Reload saved", lambda: self.load_profile(apply_ui=True)))
        row.addWidget(button("Reset defaults", self.reset_default))
        lay.addLayout(row)
        lay.addStretch()
        return w

    def build_setting(self, lay, k):
        if k == "_hotkey_help":
            lay.addWidget(label("Customize bindings in Profiles → Remap & Dolphin", "muted", True))
            return
        if k == "_presets":
            lay.addWidget(label("Presets — click to load, then fine-tune below", "muted"))
            grid = QGridLayout()
            grid.setSpacing(6)
            for i, nm in enumerate(list(NOTCH_PRESETS) + ["Off"]):
                grid.addWidget(button(nm, lambda _=False, nm=nm: self.apply_notch_preset(nm), "chip"), i // 3, i % 3)
            lay.addLayout(grid)
            return
        d, lo, hi, text = SETTINGS[k]
        tip = T.GLOSSARY.get(k, "")
        i = SKEYS.index(k)
        if k == "gate_mode":
            row = QHBoxLayout()
            row.setSpacing(6)
            self.gate_group = QButtonGroup(self)
            for gi, gn in enumerate(GATE_NAMES):
                b = QPushButton(gn.replace("GameCube ", "GC "))
                b.setObjectName("seg")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                if tip:
                    b.setToolTip(tip)
                self.gate_group.addButton(b, gi)
                row.addWidget(b)
            self.gate_group.button(int(self.settings[i])).setChecked(True)
            self.gate_group.idClicked.connect(lambda gi: self._quick_set(k, gi))
            lay.addLayout(row)
            return
        if lo == 0 and hi == 1 and isinstance(d, int):
            cb = WrapCheck(text)
            if tip:
                cb.setToolTip(tip)
            cb.setChecked(self.settings[i] >= 0.5)
            cb.clicked.connect(lambda on, k=k: self.on_toggle(k, on))
            lay.addWidget(cb)
            self.checks[k] = cb
            return
        row = QHBoxLayout()
        lbl = label(text)
        if tip:
            lbl.setToolTip(tip)
        row.addWidget(lbl)
        row.addStretch()
        val = label("", "val")
        row.addWidget(val)
        lay.addLayout(row)
        st = step_of(k)
        sl = ValueSlider(Qt.Horizontal)
        if tip:
            sl.setToolTip(tip)
        sl.setRange(0, round((hi - lo) / st))
        sl.setValue(round((self.settings[i] - lo) / st))
        sl.valueChanged.connect(lambda n, k=k, lo=lo, st=st: self._on_slider(k, lo + n * st))
        sl.pressedBefore.connect(self.push_undo)
        sl.doubleClicked.connect(lambda k=k: self.reset_one(k))
        lay.addWidget(sl)
        self.sliders[k], self.vals[k] = sl, val
        val.setText(fmt(k, self.settings[i]))

    def _on_slider(self, k, v):
        if self.tourney_on() and k in ("snap_deg", "csnap_deg") and v > legality.SAFE_SNAP_DEG:
            v = math.floor(legality.SAFE_SNAP_DEG)
            self.set(k, v)
            self.sync_ui()
            return
        self.set(k, v)

    # ---------- profiles tab ----------
    def build_profiles(self):
        w, lay, _ = self.page("Character profiles", "Keep separate settings per character — hold Back + D-pad ←/→ in game to cycle")
        cb = WrapCheck("Switch automatically to the character I pick in Slippi (when a profile exists)")
        cb.setChecked(self.cfg.get("auto_char", True))
        cb.clicked.connect(lambda on: (self.cfg.__setitem__("auto_char", on), self.save_appcfg()))
        lay.addWidget(cb)

        c, cl = card("New profile", "Starts from your current settings with that character's jumpsquat frames and starter notches")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.char_pick = QComboBox()
        self.char_pick.addItems(sorted(JUMPSQUAT))
        row.addWidget(self.char_pick, 1)
        row.addWidget(button("Create from current", self.create_char, "primary"))
        cl.addLayout(row)
        lay.addWidget(c)

        c, cl = card("Saved profiles")
        self.char_list = QListWidget()
        self.char_list.setMinimumHeight(200)
        self.char_list.itemDoubleClicked.connect(lambda it: self.activate_char(it.text()))
        cl.addWidget(self.char_list)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(button("Activate", lambda: self.char_list.currentItem() and
                             self.activate_char(self.char_list.currentItem().text()), "primary"))
        row.addWidget(button("Save current into it", self.overwrite_char))
        row.addWidget(button("Delete", self.delete_char, "danger"))
        cl.addLayout(row)
        lay.addWidget(c)

        c, cl = card("Share profile", "Send your setup as a file or compact MT1 code — importing can be undone with Ctrl+Z")
        grid = QGridLayout()
        grid.setSpacing(8)
        grid.addWidget(button("Export file", self.share_export_file, icon_name="export"), 0, 0)
        grid.addWidget(button("Import file", self.share_import_file, icon_name="download"), 0, 1)
        grid.addWidget(button("Copy share code", self.share_copy_code, "primary"), 1, 0)
        grid.addWidget(button("Paste share code", self.share_paste_code), 1, 1)
        cl.addLayout(grid)
        lay.addWidget(c)
        lay.addStretch()
        self.refresh_chars()
        return w

    # ---------- trainer tab ----------
    def build_trainer(self):
        w, lay, head = self.page(
            "Input trainer",
            "Grades this app's output at 60 Hz (one Melee frame). Press Start practice so real matches stay out of your stats."
        )
        self.practice_btn = button("Start practice", self.trainer_toggle, "primary", "play")
        head.addWidget(self.practice_btn)
        head.addWidget(button("Reset", self.trainer_reset))

        # Daily practice targets card
        tc, tcl = card("Daily practice targets", "Clean successes today (saved + live session)")
        self.target_ui = {}
        tgrid = QGridLayout()
        tgrid.setSpacing(8)
        goals = self.daily_targets()
        for idx, (dname, goal) in enumerate(goals.items()):
            box = QFrame(objectName="step_tile")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 8, 10, 8)
            bl.setSpacing(4)
            r = QHBoxLayout()
            r.addWidget(label(dname, "section_cap"))
            r.addStretch()
            cnt = label(f"0 / {goal}", "muted")
            cnt.setStyleSheet(f"font-family:'Cascadia Mono','Consolas',monospace; font-size:8.5pt; color:{T.FG_SEC};")
            r.addWidget(cnt)
            bl.addLayout(r)
            bar = QProgressBar()
            bar.setRange(0, goal)
            bar.setValue(0)
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            bl.addWidget(bar)
            tgrid.addWidget(box, idx // 2, idx % 2)
            self.target_ui[dname] = (cnt, bar)
        for c_i in range(2):
            tgrid.setColumnStretch(c_i, 1)
        tcl.addLayout(tgrid)
        lay.addWidget(tc)

        self.drill_ui = {}
        for name in DRILL_ORDER:
            hint = DRILL_HINTS[name]
            c, cl = card(name, hint)
            row = QHBoxLayout()
            row.setSpacing(12)
            rate = label("–", "mono_big")
            rate.setMinimumWidth(68)
            row.addWidget(rate)
            info = label("", "dim", True)
            row.addWidget(info, 1)
            cl.addLayout(row)
            dots = label("")
            dots.setStyleSheet("font-size:11pt; letter-spacing:2px;")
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
                self.ts_group.idClicked.connect(lambda i: setattr(self.trainer, "want_smash", [None, False, True][i]))
                cl.addLayout(r)
            lay.addWidget(c)
            self.drill_ui[name] = (rate, info, dots)

        c, cl = card("Daily progress", "Success rate per day across drills")
        self.hist_chart = HistoryChart()
        cl.addWidget(self.hist_chart)
        legend = QGridLayout()
        legend.setSpacing(4)
        for li, (n, col) in enumerate(HistoryChart.COLORS.items()):
            l = QLabel(f"● {n}")
            l.setStyleSheet(f"color:{col}; font-size:8.5pt;")
            legend.addWidget(l, li // 4, li % 4)
        cl.addLayout(legend)
        lay.addWidget(c)
        self.refresh_history_chart()
        self.update_daily_targets()
        lay.addStretch()
        return w

    def daily_targets(self):
        saved = self.cfg.get("daily_targets")
        if isinstance(saved, dict) and saved:
            return {k: int(v) for k, v in saved.items() if k in DEFAULT_TARGETS}
        return dict(DEFAULT_TARGETS)

    def update_daily_targets(self):
        if not hasattr(self, "target_ui"):
            return
        rows = self.history.target_progress(time.strftime("%Y-%m-%d"), self.daily_targets(), self.trainer)
        for r in rows:
            pair = self.target_ui.get(r["name"])
            if not pair:
                continue
            cnt, bar = pair
            cnt.setText(f"{r['ok']} / {r['goal']}")
            cnt.setStyleSheet(f"font-family:'Cascadia Mono','Consolas',monospace; font-size:8.5pt; "
                              f"color:{OK if r['met'] else T.FG_SEC};")
            bar.setMaximum(r["goal"])
            bar.setValue(min(r["goal"], r["ok"]))

    # ---------- calibration tab ----------
    def build_calibration(self):
        w, lay, _ = self.page("Stick calibration",
                              "Measures your raw physical stick to compute ideal center deadzone, outer reach, and snapback margins")
        c, cl = card("Step 1 · Resting center", "Let go of the main stick completely, then click Start (2 seconds)")
        cl.addWidget(button("Start center test", lambda: self.calib_start("center", 2.0), "primary"))
        self.cal_center = label("", "dim", True)
        cl.addWidget(self.cal_center)
        lay.addWidget(c)

        c, cl = card("Step 2 · Outer spin", "Click Start, then roll the main stick slowly around the outer rim for 6 seconds (3+ full laps)")
        cl.addWidget(button("Start spin test", lambda: self.calib_start("spin", 6.0), "primary"))
        self.polar = PolarView()
        cl.addWidget(self.polar)
        self.cal_spin = label("", "dim", True)
        cl.addWidget(self.cal_spin)
        lay.addWidget(c)

        c, cl = card("Step 3 · Snapback tuner",
                     "Click Start, then 20 times: push the main stick fully in any direction and let it snap back on its own")
        cl.addWidget(button("Start snapback test", self.tuner_start, "primary"))
        self.tune_lbl = label("", "dim", True)
        cl.addWidget(self.tune_lbl)
        lay.addWidget(c)

        self.cal_apply = button("Apply measured values", self.calib_apply, "primary")
        self.cal_apply.setEnabled(False)
        lay.addWidget(self.cal_apply)
        self.cal_result = {}
        lay.addStretch()
        return w

    # ---------- remap & dolphin tab ----------
    def build_remap(self):
        w, lay, head = self.page("Remap & Dolphin",
                                 "Left: GameCube button Melee sees. Right: physical button you press. Apply saves and syncs Dolphin.")
        self.remap_choices = [("(none)", -1)] + [("RB" if n.startswith("RB") else n, b) for n, b in BITS.items()]
        head.addWidget(button("Reset", self.reset_remap))
        head.addWidget(button("Apply", self.apply_dolphin, "primary", "check"))
        self.remap_status = label("", "dim", True)
        lay.addWidget(self.remap_status)

        self.combos = {}
        c, cl = card("Buttons")
        grid = QGridLayout()
        grid.setSpacing(6)
        rows = [(bit, name) for name, bit in GC_FACE.items()] + [
            (BITS["RB (Z)"], "Z"), (BITS["Start"], "Start"),
            (LT_FULL, "L full press (extra button)"), (RT_FULL, "R full press (extra button)"),
            (BITS["D-Up"], "D-Up"), (BITS["D-Down"], "D-Down"), (BITS["D-Left"], "D-Left"),
            (BITS["D-Right"], "D-Right"), (BITS["LB"], "Walk modifier (when enabled below)")]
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

        c, cl = card("Macros", "Banned in tournaments and ranked — enable in Tuning → Pro parameters → Macros")
        self.adv_only = getattr(self, "adv_only", []) + [c]
        grid = QGridLayout()
        grid.setSpacing(6)
        for r, (slot, name) in enumerate(((MACRO_SH, "Short hop"), (MACRO_WD, "Wavedash (aim with stick)"))):
            grid.addWidget(label(name), r, 0)
            cb = QComboBox()
            for n, bit in self.remap_choices:
                cb.addItem(n, bit)
            cb.activated.connect(lambda _i, slot=slot, cb=cb: self.set_remap(slot, cb.currentData()))
            grid.addWidget(cb, r, 1)
            self.combos[slot] = cb
        grid.setColumnStretch(1, 1)
        cl.addLayout(grid)
        cl.addWidget(label("Jumpsquat frames: Fox/Sheik 3 · Marth/Falcon 4 · Falco/Puff/Peach 5 (auto-set by character profiles)",
                           "muted", True))
        lay.addWidget(c)
        lay.addStretch()
        self.sync_remap()
        return w

    def refresh_dolphin_list(self):
        self.dol_cfgs = dolphin.found_configs(self.cfg.get("custom_dolphin_dir"))
        if hasattr(self, "dol_target"):
            cur = self.dol_target.currentText()
            self.dol_target.clear()
            self.dol_target.addItems([n for n, _ in self.dol_cfgs] or ["(Dolphin config not found)"])
            idx = self.dol_target.findText(cur)
            if idx >= 0:
                self.dol_target.setCurrentIndex(idx)

    def browse_dolphin_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Select Slippi or Dolphin folder")
        if not d:
            return
        found = dolphin.find_config_in_dir(d)
        if not found:
            self.dol_msg("Could not locate GCPadNew.ini or User/Config inside that folder", WARN)
            return
        self.cfg["custom_dolphin_dir"] = d
        self.save_appcfg()
        self.refresh_dolphin_list()
        self.dol_msg(f"Found Dolphin config: {found}", OK)

    def add_dolphin_cards(self, lay):
        c, cl = card("Slippi Dolphin target")
        grid = QGridLayout()
        grid.setSpacing(8)
        grid.addWidget(label("Config"), 0, 0)
        self.dol_target = QComboBox()
        grid.addWidget(self.dol_target, 0, 1)
        grid.addWidget(button("Browse folder", self.browse_dolphin_folder), 0, 2)
        grid.addWidget(label("Port"), 1, 0)
        self.dol_port = QComboBox()
        self.dol_port.addItems(["1", "2", "3", "4"])
        grid.addWidget(self.dol_port, 1, 1)
        grid.addWidget(button("Refresh", self.refresh_dolphin_list), 1, 2)
        grid.setColumnStretch(1, 1)
        cl.addLayout(grid)
        self.refresh_dolphin_list()
        lay.addWidget(c)

        c, cl = card("Dolphin calibration values",
                     "Dead zone is always 0 (Melee Tuner handles it). Radius 63 maps 1.00 directly to Melee's full 80 units.")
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
        self.dol_std = WrapCheck("Standard button mapping (required for remap above)")
        self.dol_std.setChecked(True)
        self.dol_walk = WrapCheck("LB = walk modifier (50% stick)")
        self.dol_walk.setChecked(True)
        cl.addWidget(self.dol_std)
        cl.addWidget(self.dol_walk)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(button("Apply remap & Dolphin", self.apply_dolphin, "primary", "check"), 1)
        row.addWidget(button("Restore backup", self.restore_dolphin, icon_name="undo"))
        cl.addLayout(row)
        self.dol_status = label("Close Slippi Dolphin before applying", "muted", True)
        cl.addWidget(self.dol_status)
        lay.addWidget(c)

        c, cl = card("Auto sync")
        self.cb_sync = WrapCheck("Keep Dolphin pointed at the virtual pad automatically if XInput slot numbers shift")
        self.cb_sync.setChecked(self.cfg.get("auto_sync", True))
        self.cb_sync.clicked.connect(lambda on: (self.cfg.__setitem__("auto_sync", on), self.save_appcfg()))
        cl.addWidget(self.cb_sync)
        lay.addWidget(c)

    # ---------- system tab ----------
    def build_system(self):
        w, lay, _ = self.page("System", "Tournament compliance, live latency telemetry, background behavior, and streaming")

        c, cl = card("Ruleset check",
                     "Checked against the Melee Controller Ruleset Proposal 2024 (rev. 2025-08) and Conch draft — confirm with your TO")
        self.legal_lbl = label("", wrap=True)
        self.legal_lbl.setTextFormat(Qt.RichText)
        cl.addWidget(self.legal_lbl)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.tourney_button())
        row.addWidget(self.lock_button())
        cl.addLayout(row)
        lay.addWidget(c)

        c, cl = card("Live latency telemetry", "Roll the stick continuously to measure controller polling interval (wired is typically 1–4 ms)")
        self.lat = label("")
        self.lat.setStyleSheet("font-family:'Cascadia Mono','Consolas',monospace; font-size:9.5pt;")
        self.lat.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lat.setWordWrap(True)
        cl.addWidget(self.lat)
        lay.addWidget(c)

        c, cl = card("Background & startup")
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(label("Close button (X)"))
        self.close_pick = QComboBox()
        for txt, key in (("Minimize to taskbar (recommended)", "minimize"),
                         ("Hide to system tray", "tray"), ("Quit Melee Tuner", "quit")):
            self.close_pick.addItem(txt, key)
        self.close_pick.setCurrentIndex(self.close_pick.findData(self.close_mode()))
        self.close_pick.currentIndexChanged.connect(
            lambda _i: (self.cfg.__setitem__("close_mode", self.close_pick.currentData()), self.save_appcfg()))
        self.close_pick.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.close_pick.setMinimumContentsLength(12)
        row.addWidget(self.close_pick, 1)
        cl.addLayout(row)
        self.cb_auto = WrapCheck("Start with Windows (minimized, engine active)")
        self.cb_auto.setChecked(autostart.enabled())
        self.cb_auto.clicked.connect(self.set_autostart)
        cl.addWidget(self.cb_auto)
        cl.addWidget(button("Quit Melee Tuner", self.quit_app, "danger"))
        lay.addWidget(c)

        c, cl = card("Stream & overlay", "Overlay works over Dolphin in windowed or borderless fullscreen")
        self.cb_obs = WrapCheck(f"OBS input display (Browser Source: http://127.0.0.1:{OBS_PORT}/ · 520×260)")
        self.cb_obs.clicked.connect(self.toggle_obs)
        cl.addWidget(self.cb_obs)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(button("Copy OBS URL", lambda: (QApplication.clipboard().setText(f"http://127.0.0.1:{OBS_PORT}/"),
                                                      self.add_log("info", "OBS URL copied to clipboard"))))
        row.addWidget(button("Preview in browser", lambda: webbrowser.open(f"http://127.0.0.1:{OBS_PORT}/")))
        cl.addLayout(row)
        self.cb_overlay = WrapCheck("In-game overlay (always on top; drag to move; Back + Start toggles)")
        self.cb_overlay.clicked.connect(self.toggle_overlay)
        cl.addWidget(self.cb_overlay)
        lay.addWidget(c)

        lay.addWidget(self.overlay_card())
        lay.addWidget(self.backup_card())

        c, cl = card("Folders")
        row = QHBoxLayout()
        row.setSpacing(8)
        for txt, path in (("App folder", ROOT), ("Logs", LOGDIR), ("Exports", EXPORTS)):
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

    def _bump_gen(self):
        self.settings_gen.value = (self.settings_gen.value + 1) & 0x3FFFFFFF

    def set(self, k, v, force=False):
        if not force and self.locked():
            return
        lo, hi = SETTINGS[k][1], SETTINGS[k][2]
        v = max(lo, min(hi, float(v)))
        st = step_of(k)
        v = round(round(v / st) * st, 6) if st != 1 else round(v)
        if st == 0.01:
            v = round(v, 2)
        self.settings[SKEYS.index(k)] = v
        self._bump_gen()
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
        if not self.guard_unlocked("undo changes"):
            return
        cur = self.snapshot()
        while self.undo_stack and self.undo_stack[-1] == cur:
            self.undo_stack.pop()
        if not self.undo_stack:
            self.add_log("info", "Nothing to undo")
            return
        snap = self.undo_stack.pop()
        changed = [SETTINGS[k][3] for i, k in enumerate(SKEYS) if snap[i] != cur[i]]
        for i, v in enumerate(snap):
            self.settings[i] = v
        self._bump_gen()
        self.sync_ui()
        self.logged_snap = self.snapshot()
        self.add_log("change", "Undo: " + ", ".join(changed))

    def on_toggle(self, k, on):
        if not self.guard_unlocked("toggle settings"):
            self.sync_ui()
            return
        if on and self.tourney_on() and k in ("laser_on", "macro_on"):
            self.add_log("info", f"{SETTINGS[k][3].split(':')[0]} stays off while Tournament mode is active")
            self.sync_ui()
            return
        self.settings[SKEYS.index(k)] = 0.0 if on else 1.0
        self.push_undo()
        self.set(k, 1 if on else 0)

    def reset_one(self, k):
        if not self.guard_unlocked("reset a parameter"):
            return
        if self.S(k) == SETTINGS[k][0]:
            return
        self.push_undo()
        self.set(k, SETTINGS[k][0])
        self.sync_ui()
        self.add_log("info", f"{SETTINGS[k][3]} reset to default ({SETTINGS[k][0]:g})")

    def apply_notch_preset(self, name):
        if not self.guard_unlocked("change notch preset"):
            self.sync_ui()
            return
        self.push_undo()
        if name == "Off":
            self.set("notch_on", 0)
        else:
            d, wd, sd, ff, cu, ang, md, ffs = NOTCH_PRESETS[name]
            for k, v in (("notch_on", 1), ("notch_diag", d), ("notch_wd", wd), ("notch_sd", sd),
                         ("notch_ff", ff), ("notch_cust", cu), ("notch_md", md), ("notch_ffs", ffs)):
                self.set(k, v)
            if ang is not None:
                self.set("notch_ang", ang)
        self.sync_ui()
        self.add_log("change", f"Notch preset: {name}")

    def reset_default(self):
        if not self.guard_unlocked("reset settings to defaults"):
            return
        self.push_undo()
        for i, k in enumerate(SKEYS):
            self.settings[i] = SETTINGS[k][0]
        self._bump_gen()
        self.sync_ui()
        self.add_log("info", "Settings reset to defaults")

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
                        self.add_log("change", f"{SETTINGS[k][3]}: {old} → {new}")
                self.logged_snap, self.change_pending = cur, None

    # ---------- profile file ----------
    def settings_dict(self):
        return {k: self.settings[i] for i, k in enumerate(SKEYS)}

    def apply_settings_dict(self, data):
        for i, k in enumerate(SKEYS):
            if k in data:
                self.settings[i] = float(data[k])
            elif k in ("laser_on", "laser_side", "notch_ffs", "ffs_x", "ls_btn", "ls_level"):
                self.settings[i] = float(SETTINGS[k][0])
        self._bump_gen()

    def save_profile(self):
        data = self.settings_dict()
        data["remap"] = list(self.remap)
        with open(PROFILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        if self.active_char:
            self.chars.save(self.active_char, self.settings_dict(), list(self.remap))
        self.add_log("info", "Profile saved" + (f" ({self.active_char})" if self.active_char else ""))

    def load_profile(self, silent=False, apply_ui=False):
        if not os.path.exists(PROFILE):
            if not silent:
                self.add_log("warn", "No saved profile yet")
            return
        with open(PROFILE, encoding="utf-8") as f:
            data = json.load(f)
        if apply_ui:
            if not self.guard_unlocked("reload profile"):
                return
            self.push_undo()
        self.apply_settings_dict(data)
        if len(data.get("remap", [])) == REMAP_LEN:
            for i, v in enumerate(data["remap"]):
                self.remap[i] = int(v)
        if apply_ui:
            self.sync_ui()
            self.sync_remap()
            self.add_log("info", "Profile loaded")

    # ---------- characters ----------
    def refresh_chars(self):
        self.char_list.clear()
        for n in self.chars.names():
            it = QListWidgetItem(n)
            if n == self.active_char:
                it.setForeground(QColor(ACCENT))
            self.char_list.addItem(it)
        if hasattr(self, "tray_chars"):
            self.refresh_tray_chars()
        self.char_badge.setText(self.active_char if self.active_char else "")
        self.char_badge.setVisible(bool(self.active_char) and self.layout_mode != "compact")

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
        if not self.guard_unlocked("overwrite a character profile"):
            return
        it = self.char_list.currentItem()
        if not it:
            return
        self.chars.save(it.text(), self.settings_dict(), list(self.remap))
        self.add_log("change", f"Character profile updated: {it.text()}")

    def delete_char(self):
        if not self.guard_unlocked("delete a character profile"):
            return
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
        except (OSError, ValueError):
            return
        tourney = self.tourney_on()
        if tourney:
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
        self.sync_lock()
        self.logged_snap = self.snapshot()
        self.refresh_chars()
        audio.play_cue("profile", self.cfg.get("sound_cues", True))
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
        self.practice_btn.setObjectName("danger" if on else "primary")
        self.practice_btn.setIcon(icons.make_icon("stop" if on else "play", 15,
                                                  WARN if on else T.PRIMARY_FG, WARN if on else T.PRIMARY_FG))
        self.practice_btn.style().unpolish(self.practice_btn)
        self.practice_btn.style().polish(self.practice_btn)
        if not on:
            self.commit_history()
        self.add_log("info", "Practice started — grading live inputs" if on else "Practice stopped — results saved")
        self.update_trainer_ui()

    def trainer_reset(self):
        self.commit_history()
        self.trainer.reset()
        self.history.reset_marks()
        self.update_trainer_ui()
        self.update_daily_targets()

    def update_trainer_ui(self):
        for name, (rate, info, dots) in self.drill_ui.items():
            d = self.trainer.drills[name]
            rate.setText(f"{d.rate:.0f}%" if d.total else "–")
            if name == "Firefox angle" and self.trainer.ff_target is not None and self.trainer.active:
                info.setText(("Release stick to center…  " if self.trainer.ff_wait else
                              f"Target: {show_angle(self.trainer.ff_target)}  ") + d.last)
            elif name == "Tilt / smash" and self.trainer.want_smash is None and d.last:
                n = self.trainer.tally
                rate.setText("–")
                info.setText(f"{n['tilt']} tilt · {n['smash']} smash · last: {d.last}")
            else:
                info.setText(f"{d.ok}/{d.total}  ·  {d.last}" if d.total else
                             "Ready — waiting for attempts" if self.trainer.active else "Paused — click Start practice")
            dots.setText("".join(f"<span style='color:{OK if ok else WARN}'>●</span>" for ok in d.history))
        self.update_daily_targets()

    # ---------- calibration ----------
    def calib_start(self, kind, secs):
        self.calib = {"kind": kind, "end": time.time() + secs, "samples": []}
        self.polar.live = []
        lbl = self.cal_center if kind == "center" else self.cal_spin
        lbl.setText("Measuring — hands off the stick…" if kind == "center" else "Measuring — roll slowly around the rim…")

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
            self.cal_center.setText(f"Offset {r['offset'][0]:+.3f}, {r['offset'][1]:+.3f} · noise {r['noise']:.3f}\n"
                                    f"Suggested center deadzone: {r['center_dz']:.2f} (currently {self.S('center_dz'):.2f})")
        else:
            r = analyze_spin(c["samples"])
            self.polar.data = r["per_angle"]
            self.polar.update()
            if r["reach"] is None:
                self.cal_spin.setText(f"Only {r['coverage'] * 100:.0f}% of directions covered — spin a few more laps and retry")
                return
            self.cal_result["reach"] = r["reach"]
            self.cal_spin.setText(f"Weakest direction {r['weakest']:.3f} · strongest {r['strongest']:.3f}\n"
                                  f"Suggested full-reach radius: {r['reach']:.2f} (currently {self.S('reach'):.2f})")
        self.cal_apply.setEnabled(bool(self.cal_result) and not self.locked())

    def calib_apply(self):
        if not self.guard_unlocked("apply calibration"):
            return
        self.push_undo()
        for k, v in self.cal_result.items():
            self.set(k, v)
        self.sync_ui()
        self.add_log("change", "Calibration applied: " + ", ".join(f"{k}={v:g}" for k, v in self.cal_result.items()))

    # ---------- remap ----------
    def set_remap(self, slot, bit):
        if not self.guard_unlocked("change button remap"):
            self.sync_remap()
            return
        self.remap[slot] = int(bit)

    def reset_remap(self):
        if not self.guard_unlocked("reset button remap"):
            return
        for i, v in enumerate(default_remap()):
            self.remap[i] = v
        self.sync_remap()

    def sync_remap(self):
        for slot, cb in self.combos.items():
            cb.setCurrentIndex(max(0, cb.findData(int(self.remap[slot]))))

    # ---------- dolphin ----------
    def dol_path(self):
        i = self.dol_target.currentIndex() if hasattr(self, "dol_target") else -1
        return self.dol_cfgs[i][1] if getattr(self, "dol_cfgs", None) and 0 <= i < len(self.dol_cfgs) else None

    def dol_msg(self, text, col):
        for l in (self.dol_status, self.remap_status):
            l.setText(text)
            l.setStyleSheet(f"color:{col};")

    def apply_dolphin(self):
        self.save_profile()
        path = self.dol_path()
        if not path:
            return self.dol_msg("No Dolphin config found — click Browse folder to pick your Slippi directory", WARN)
        if dolphin.dolphin_running():
            msg = "Remap saved. Close Slippi Dolphin first, then click Apply again to update GCPadNew.ini"
            self.add_log("warn", msg)
            return self.dol_msg(msg, WARN)
        vslot = int(self.state[SI["vslot"]])
        if vslot < 0:
            return self.dol_msg("Remap saved. Install ViGEmBus and start the virtual controller first, then click Apply", WARN)
        v = {k: s.value() for k, s in self.dol_sl.items()}
        vals = dolphin.ideal_values(vslot, v["radius"], v["c_radius"], v["trig"],
                                    self.dol_walk.isChecked(), self.dol_std.isChecked())
        try:
            bk = dolphin.apply(path, self.dol_port.currentText(), vals, os.path.join(DATA, "backups"))
        except OSError as e:
            return self.dol_msg(f"Could not write Dolphin config: {e}", WARN)
        msg = f"Port {self.dol_port.currentText()} → XInput/{vslot}, radius {v['radius']}/{v['c_radius']}, dead zone 0, trigger {v['trig']}%"
        self.dol_msg(msg + f" (backup: {os.path.basename(bk or '-')})", OK)
        self.add_log("change", "Dolphin synced: " + msg)
        self.update_readiness()

    def restore_dolphin(self):
        path = self.dol_path()
        bdir = os.path.join(DATA, "backups")
        bks = sorted(f for f in os.listdir(bdir) if f.startswith("GCPadNew_")) if os.path.isdir(bdir) else []
        if not path or not bks:
            return self.dol_msg("No backup file available to restore", WARN)
        if dolphin.dolphin_running():
            return self.dol_msg("Close Slippi Dolphin before restoring its config", WARN)
        dolphin.restore(path, os.path.join(bdir, bks[-1]))
        self.dol_msg(f"Restored {bks[-1]}", OK)
        self.add_log("change", f"Dolphin config restored from {bks[-1]}")

    # ---------- replays ----------
    def build_replays(self):
        w, lay, _ = self.page(
            "Slippi replays",
            "Analyzes .slp files for wavedash angles, flat misses, shield drops, accidental side Bs, and L-cancels"
        )
        c, cl = card("Replay folder")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.rep_folder = label(self.replay_dir(), "dim", True)
        row.addWidget(self.rep_folder, 1)
        row.addWidget(button("Auto-detect", self.replay_auto))
        row.addWidget(button("Browse", self.replay_browse))
        cl.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(button("Refresh list", self.replay_refresh))
        row.addWidget(button("Analyze selected", self.replay_analyze, "primary"))
        row.addWidget(button("Analyze last 10", lambda: self.replay_analyze(last=10)))
        cl.addLayout(row)
        self.rep_list = QListWidget()
        self.rep_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.rep_list.setMinimumHeight(152)
        cl.addWidget(self.rep_list)
        lay.addWidget(c)

        c, cl = card("Analysis results")
        self.rep_table = QTableWidget(0, 8)
        self.rep_table.setHorizontalHeaderLabels(["Port · char", "Games", "Wavedash", "Avg angle",
                                                  "Flat", "Waveland", "L-cancel", "Acc. Side-B"])
        self.rep_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.rep_table.verticalHeader().hide()
        self.rep_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.rep_table.setMinimumHeight(160)
        cl.addWidget(self.rep_table)
        self.rep_note = label("", "muted", True)
        cl.addWidget(self.rep_note)
        lay.addWidget(c)

        lay.addWidget(self.replay_advisor_card())
        lay.addWidget(self.trend_card())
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
            self.rep_note.setText("Replay folder not found — check Slippi Launcher → Settings → Replays or click Browse")
            self.rep_files = []
            return
        self.rep_files = slp.recent_replays(folder, 200)
        for f in self.rep_files:
            self.rep_list.addItem(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(f)))}   "
                                  f"{os.path.basename(f)}")
        self.rep_note.setText(f"{len(self.rep_files)} replays found" if self.rep_files else "No .slp files in this folder yet")

    def replay_analyze(self, last=None):
        if last:
            files = self.rep_files[:last]
        else:
            files = [self.rep_files[self.rep_list.row(it)] for it in self.rep_list.selectedItems()]
        if not files:
            self.rep_note.setText("Select one or more replays first")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        agg, total_adv, errors = {}, {"games": 0, "wavedashes": 0, "flat_airdodges": 0, "sd_ok": 0, "sd_miss": 0,
                                      "lasers": 0, "side_bs": 0, "accidental_side_bs": 0, "lcancel_ok": 0,
                                      "lcancel_total": 0, "_ang_sum": 0.0}, 0
        try:
            for f in files:
                try:
                    res = slp.analyze(f)
                except (OSError, ValueError, struct_error):
                    errors += 1
                    continue
                for port, r in res.items():
                    key = f"P{port} · {r['character']}"
                    a = agg.setdefault(key, {"games": 0, "wd": 0, "ang": 0.0, "flat": 0, "wl": 0,
                                             "lok": 0, "ltot": 0, "asb": 0, "sb": 0})
                    a["games"] += 1
                    a["wd"] += r["wavedashes"]
                    a["ang"] += (r["wavedash_avg_angle"] or 0) * r["wavedashes"]
                    a["flat"] += r["flat_airdodges"]
                    a["wl"] += r["wavelands"]
                    a["lok"] += r["lcancel_ok"]
                    a["ltot"] += r["lcancel_total"]
                    a["asb"] += r.get("accidental_side_bs", 0)
                    a["sb"] += r.get("side_bs", 0)

                    total_adv["games"] += 1
                    total_adv["wavedashes"] += r["wavedashes"]
                    total_adv["_ang_sum"] += (r["wavedash_avg_angle"] or 0) * r["wavedashes"]
                    total_adv["flat_airdodges"] += r["flat_airdodges"]
                    total_adv["sd_ok"] += r.get("sd_ok", 0)
                    total_adv["sd_miss"] += r.get("sd_miss", 0)
                    total_adv["lasers"] += r.get("lasers", 0)
                    total_adv["side_bs"] += r.get("side_bs", 0)
                    total_adv["accidental_side_bs"] += r.get("accidental_side_bs", 0)
                    total_adv["lcancel_ok"] += r["lcancel_ok"]
                    total_adv["lcancel_total"] += r["lcancel_total"]
        finally:
            QApplication.restoreOverrideCursor()

        self.rep_table.setRowCount(len(agg))
        for row, (key, a) in enumerate(sorted(agg.items())):
            sb_cell = f"{a['asb']}/{a['sb']}" if a["sb"] else "–"
            vals = [key, a["games"], a["wd"], f"{a['ang'] / a['wd']:.1f}°" if a["wd"] else "–",
                    f"{a['flat']} ({100 * a['flat'] / (a['wd'] + a['flat']):.0f}%)" if a["wd"] + a["flat"] else "0",
                    a["wl"], f"{100 * a['lok'] / a['ltot']:.0f}% ({a['lok']}/{a['ltot']})" if a["ltot"] else "–",
                    sb_cell]
            for col, v in enumerate(vals):
                self.rep_table.setItem(row, col, QTableWidgetItem(str(v)))

        total_adv["wavedash_avg_angle"] = (total_adv["_ang_sum"] / total_adv["wavedashes"]) if total_adv["wavedashes"] else None
        self.update_replay_advisor(total_adv)
        self.rep_note.setText(f"{len(files) - errors} replay(s) analyzed" + (f", {errors} unreadable" if errors else "") +
                              " · Under 21° = max-length wavedash · Acc. Side-B tracks brief horizontal stick or flip right before B")
        self.add_log("info", f"Analyzed {len(files) - errors} replay(s)")

    # ---------- snapback tuner ----------
    def tuner_start(self):
        self.tuner = {"measures": [], "armed": False, "due": None}
        self.tune_lbl.setText("Recording… 0 / 20 releases")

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
                t["due"] = now + 0.25
            return
        if now < t["due"]:
            return
        t["due"] = None
        n = 400
        i0 = self.hidx.value
        h = self.hist
        best = None
        for idx in (0, 2):
            tr = [h[((i0 - n + j) % HIST) * 4 + idx] for j in range(n)]
            m = snaptune.measure(tr)
            if m and (best is None or m["rebound_peak"] > best["rebound_peak"]):
                best = m
        if best:
            t["measures"].append(best)
        k = len(t["measures"])
        self.tune_lbl.setText(f"Recording… {k} / 20 releases (last rebound {best['rebound_peak']:.2f})" if best
                              else f"Recording… {k} / 20 releases")
        if k >= 20:
            self.tuner = None
            sug = snaptune.suggest(t["measures"])
            if not sug:
                self.tune_lbl.setText("Not enough clean releases — click Start to try again")
                return
            for key in ("fast_ms", "window_ms", "intent"):
                self.cal_result[key] = sug[key]
            self.tune_lbl.setText(
                f"Worst release {sug['worst_release_ms']} ms · peak rebound {sug['worst_peak']:.2f} lasting "
                f"{sug['worst_rebound_ms']} ms\nSuggested: fast-release {sug['fast_ms']} ms, "
                f"window {sug['window_ms']} ms, intent {sug['intent']}"
            )
            self.cal_apply.setEnabled(not self.locked())

    # ---------- share ----------
    def share_profile(self):
        return share.pack(self.active_char or "My setup", self.settings_dict(), list(self.remap))

    def share_apply(self, prof):
        if not self.guard_unlocked("import a profile"):
            return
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
        self.add_log("info", "Share code copied to clipboard")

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
                self.add_log("ok", f"OBS input display active at http://127.0.0.1:{OBS_PORT}/")
            elif not on and self.obs.running:
                self.obs.stop()
                self.add_log("info", "OBS input display stopped")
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
            self.overlay.clamp_to_screens()
            self.overlay.show()
        else:
            self.overlay.hide()
        self.cb_overlay.setChecked(on)
        self.cfg["overlay_on"] = on
        self.save_appcfg()

    def current_preset_name(self):
        cur = tuple(int(self.S(k) >= 0.5) for k in ("notch_diag", "notch_wd", "notch_sd", "notch_ff", "notch_cust",
                                                     "notch_md", "notch_ffs"))
        for name, (d, wd, sd, ff, cu, ang, md, ffs) in NOTCH_PRESETS.items():
            if (d, wd, sd, ff, cu, md, ffs) == cur:
                if ang is None or abs(self.S("notch_ang") - ang) < 0.25:
                    return name
        return "Custom"

    # ---------- trainer history ----------
    def commit_history(self):
        self.history.commit(self.trainer, time.strftime("%Y-%m-%d"))
        self.refresh_history_chart()
        self.update_daily_targets()

    def refresh_history_chart(self):
        self.hist_chart.series = {n: self.history.series(n) for n in HistoryChart.COLORS}
        self.hist_chart.update()

    # ---------- reconnect watchdog ----------
    PROBE = ("import ctypes, os\n"
             "class G(ctypes.Structure):_fields_=[('a',ctypes.c_uint),('b',ctypes.c_ubyte*12)]\n"
             "x=ctypes.windll.xinput1_4\n"
             "os.write(1, ','.join(str(i) for i in range(4) if x.XInputGetState(i,ctypes.byref(G()))==0).encode())")

    def check_reconnect(self):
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
                self.add_log("ok", f"Controller reconnected on XInput/{min(real)} — restarting engine")
                self.disc_since = None
                self.toggle_engine()
                self.start_engine()
            return
        if now - self.disc_since >= 2 and now >= self.probe_next:
            self.probe_next = now + 2
            try:
                self.probe = subprocess.Popen(
                    ([sys.executable, "--xinput-probe"] if getattr(sys, "frozen", False) else [sys.executable, "-c", self.PROBE]),
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000,
                )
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
            self.add_log("change", f"Auto sync: Dolphin Port {self.dol_port.currentText()} → XInput/{vs} (backup saved)")
        elif res == "dolphin_running":
            self.add_log("warn", f"Virtual pad is XInput/{vs} while Dolphin points elsewhere — close Dolphin to auto-sync")

    # ---------- ruleset ----------
    def update_legal(self):
        n = len(notches_from(self.S)) if self.S("notch_on") >= 0.5 else 0
        res = legality.check(self.S, n)
        key = tuple(res)
        if key == getattr(self, "_legal_key", None):
            return
        self._legal_key = key
        col = {legality.OK: OK, legality.WARN: GOLD, legality.BAD: WARN}
        tag = {legality.OK: "OK", legality.WARN: "Check", legality.BAD: "Banned"}
        self.legal_lbl.setText("<br>".join(
            f"<span style='color:{col[st]}; font-weight:600'>[{tag[st]}] {item}</span>"
            f"<span style='color:{T.FG_SEC}'> — {note}</span>" for st, item, note in res))
        bad = sum(st == legality.BAD for st, _, _ in res)
        self.legal_badge.setText(f"Ruleset: {bad} issue{'s' * (bad != 1)}" if bad else "Ruleset OK")
        self.legal_badge.setIcon(icons.make_icon("alert" if bad else "check", 14, WARN if bad else OK, WARN if bad else OK))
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
        out = ["Melee Tuner diagnostic report", f"Generated: {now}",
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
                                     self.stop_ev, self.remap, self.settings_gen))
        self.proc.start()
        self.btn_run.setText("Stop")
        self.btn_run.setObjectName("danger")
        self.btn_run.setIcon(icons.make_icon("stop", 15, WARN, WARN))
        self.btn_run.style().unpolish(self.btn_run)
        self.btn_run.style().polish(self.btn_run)
        if hasattr(self, "tray_run"):
            self.tray_run.setText("Stop engine")
        self.add_log("info", "Engine started")

    def toggle_engine(self):
        if self.proc and self.proc.is_alive():
            self.stop_ev.set()
            self.proc.join(2)
            self.btn_run.setText("Start")
            self.btn_run.setObjectName("primary")
            self.btn_run.setIcon(icons.make_icon("play", 15, T.PRIMARY_FG, T.PRIMARY_FG))
            self.btn_run.style().unpolish(self.btn_run)
            self.btn_run.style().polish(self.btn_run)
            if hasattr(self, "tray_run"):
                self.tray_run.setText("Start engine")
            self.add_log("info", "Engine stopped — virtual controller released")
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
                                 "preview": GOLD, "change": ACCENT}.get(kind, T.FG_SEC)))
        self.log.insertItem(0, it)
        if self.log.count() > 400:
            self.log.takeItem(400)
        if kind in ("warn", "error"):
            self.banner.setObjectName("banner")
            self.banner.style().unpolish(self.banner)
            self.banner.style().polish(self.banner)
            self.banner.setText(text)
            self.banner.show()
            self.banner_wrap.show()
            self.notify("Melee Tuner", text)
        elif kind == "preview":
            # Calm informational state — never a screaming red error banner!
            self.banner.setObjectName("banner_info")
            self.banner.style().unpolish(self.banner)
            self.banner.style().polish(self.banner)
            self.banner.setText(text + " Use the Setup checklist on Home to install it in one click.")
            self.banner.show()
            self.banner_wrap.show()
        elif kind == "ok":
            self.banner.hide()
            self.banner_wrap.hide()
            if not self.isVisible() or "Profile active" in text:
                self.notify("Melee Tuner", text)

    # ---------- timers ----------
    def fast_tick(self):
        s = self.state
        if s[SI["connected"]]:
            self.health.update(s[SI["rlx"]], s[SI["rly"]])
        if self.overlay.isVisible():
            self.overlay_feed()
        self.trainer.jumpsquat = int(self.S("jumpsquat"))
        self.trainer.frame(s[SI["olx"]], s[SI["oly"]], s[SI["olt"]], s[SI["ort"]],
                           to_gc(int(s[SI["obuttons"]])), s[SI["rlx"]],
                           cx=s[SI["orx"]], cy=s[SI["ory"]])
        step = self.combo.update(s[SI["buttons"]])
        if self.listen_step(int(s[SI["buttons"]])):
            return
        if self.combo.last_hotkey:
            self.on_hotkey(self.combo.last_hotkey)
        if self.tuner:
            self.tuner_step()
        if step and self.S("hotkeys") >= 0.5:
            n = self.chars.neighbor(self.active_char, step)
            if n:
                self.activate_char(n)
                self.overlay.show_flash(f"Profile: {n}")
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
        self.auto_tick()
        self.update_legal()
        self.check_dolphin_sync()
        self.check_reconnect()

        now = time.time()
        if now >= self._hw_next:
            self._hw_next = now + 5.0
            self.refresh_hardware_info()

        if self.overlay.isVisible():
            self.overlay.update()
        if not self.isVisible() or self.isMinimized():
            return

        # Background CPU/GPU throttle: when Slippi Dolphin is in focus behind Melee Tuner, slow repaints to ~6 fps
        if self.playing and not self.isActiveWindow():
            self._bg_div = (self._bg_div + 1) % 5
            if self._bg_div != 0:
                return

        s = self.state
        alive = self.proc is not None and self.proc.is_alive()
        if alive and s[SI["running"]]:
            conn = bool(s[SI["connected"]])
            vigem = bool(s[SI["vigem_ok"]])
            mode = BAT_TYPES.get(int(s[SI["bat_type"]]), "–") if conn else "–"
            if conn and vigem:
                self.status_dot.setStyleSheet(f"color:{OK}; font-size:9pt; background:transparent;")
                self.status.setText(f"Connected · XInput/{int(s[SI['slot']])} → virtual XInput/{int(s[SI['vslot']])} · "
                                    f"{mode} · {int(s[SI['in_hz']])} Hz · {int(s[SI['loop_hz']])} Hz loop")
                self.live_mode_tag.setText(f"XInput/{int(s[SI['vslot']])}")
            elif conn:
                self.status_dot.setStyleSheet(f"color:{GOLD}; font-size:9pt; background:transparent;")
                self.status.setText(f"Live Preview · XInput/{int(s[SI['slot']])} · {mode} · "
                                    f"{int(s[SI['in_hz']])} Hz · driver pending")
                self.live_mode_tag.setText("Preview mode")
            else:
                self.status_dot.setStyleSheet(f"color:{WARN}; font-size:9pt; background:transparent;")
                vtxt = f"virtual XInput/{int(s[SI['vslot']])}" if vigem else "preview mode"
                self.status.setText(f"Waiting for controller · {vtxt}")
                self.live_mode_tag.setText(f"XInput/{int(s[SI['vslot']])}" if vigem else "Preview mode")
        else:
            self.status_dot.setStyleSheet(f"color:{DIM}; font-size:9pt; background:transparent;")
            self.status.setText("Engine stopped")
            self.live_mode_tag.setText("Stopped")

        b, l = int(s[SI["blocked"]]), int(s[SI["leaks"]])
        self.stats.setText(f"Snapbacks blocked: {b}  ·  Leaked: {l} ({100 * l / b:.1f}%)" if b else
                           "Snapbacks blocked: 0  ·  Leaked: 0")

        ci = s[SI["ctl_int"]]
        self.lat.setText(f"Engine processing  : {s[SI['lat_proc']]:7.0f} us\n"
                         f"Virtual round-trip : {s[SI['lat_vig']]:7.0f} us (max {s[SI['lat_vig_max']]:.0f})\n"
                         f"Controller interval: {ci:7.2f} ms (min {s[SI['ctl_int_min']]:.2f})  "
                         f"≈ {(1000 / ci if ci else 0):.0f} Hz\n"
                         f"Engine loop        : {int(s[SI['loop_hz']])} Hz")

        # Update only visible/relevant page widgets + dirty-gated PadView/GraphView repaints
        cur_page = self.stack.currentIndex()
        if cur_page == self.pages["Home"]:
            self.update_home()
        elif cur_page == self.pages["Practice"]:
            self.update_trainer_ui()
        elif cur_page == self.pages["Setup"]:
            self.update_buttons()

        pad_sig = (
            round(s[SI["rlx"]], 3), round(s[SI["rly"]], 3), round(s[SI["olx"]], 3), round(s[SI["oly"]], 3),
            round(s[SI["rrx"]], 3), round(s[SI["rry"]], 3), round(s[SI["orx"]], 3), round(s[SI["ory"]], 3),
            round(s[SI["rlt"]], 2), round(s[SI["rrt"]], 2), round(s[SI["olt"]], 2), round(s[SI["ort"]], 2),
            int(s[SI["obuttons"]]), self.settings_gen.value, self.trainer.ff_target,
        )
        if pad_sig != self._last_pad_sig:
            self._last_pad_sig = pad_sig
            self.pad.update()
            if self.notch_editor.isVisible():
                self.notch_editor.update()

        cur_hidx = self.hidx.value
        if cur_hidx != self._last_hist_idx:
            self._last_hist_idx = cur_hidx
            self.graph.update()

        if self.calib:
            self.polar.update()

    # ---------- window ----------
    def build_activation_server(self):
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
                self.notify("Melee Tuner", "Still running in the system tray. Right-click the icon to quit.")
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


ACTIVATE_PIPE = "MeleeTuner.Activate"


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
