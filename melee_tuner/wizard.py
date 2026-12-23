"""First-run setup wizard: connect & driver -> center -> spin -> snapback -> style -> Dolphin -> done.

Each measuring step reads live state from the main window (works even in Live Preview mode before
ViGEmBus is installed). Nothing is applied until Finish, and Ctrl+Z undoes the whole batch.
"""
import math
import os
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from . import dolphin, driver, icons, snaptune, theme as T
from .calibration import analyze_center, analyze_spin
from .characters import JUMPSQUAT, starter_overrides
from .engine import HIST, SI
from .widgets import PolarView

STEPS = ["Connect", "Center", "Spin", "Snapback", "Style", "Dolphin", "Done"]


class SetupWizard(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.m = main
        self.setWindowTitle("Melee Tuner · Setup")
        self.setMinimumSize(620, 460)
        self.resize(760, 620)
        self.setStyleSheet(f"QDialog{{background:{T.BG};}}")
        self.result = {}
        self.sampling = None
        self.tune = None

        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(icons.shine_pixmap(28))
        head.addWidget(logo)
        t = QLabel("Guided setup")
        t.setObjectName("h1")
        head.addWidget(t)
        head.addStretch()
        v.addLayout(head)

        self.dots = QHBoxLayout()
        self.dots.setSpacing(6)
        self.dot_lbls = []
        for name in STEPS:
            l = QLabel(name)
            l.setAlignment(Qt.AlignCenter)
            self.dot_lbls.append(l)
            self.dots.addWidget(l)
        v.addLayout(self.dots)

        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.polar = PolarView()
        self.pages = [self.p_connect(), self.p_center(), self.p_spin(), self.p_snap(),
                      self.p_style(), self.p_dolphin(), self.p_done()]
        for p in self.pages:
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setFrameShape(QFrame.NoFrame)
            sa.setWidget(p)
            self.stack.addWidget(sa)

        nav = QHBoxLayout()
        nav.setSpacing(8)
        self.btn_skip = self.mkbtn("Skip for now", self.reject)
        nav.addWidget(self.btn_skip)
        nav.addStretch()
        self.btn_back = self.mkbtn("Back", lambda: self.go(-1))
        self.btn_next = self.mkbtn("Next", lambda: self.go(1), "primary")
        nav.addWidget(self.btn_back)
        nav.addWidget(self.btn_next)
        v.addLayout(nav)

        self.timer = QTimer(self, timeout=self.tick, interval=16)
        self.timer.start()
        self.show_step(0)

    # ---------- helpers ----------
    def mkbtn(self, text, cb, kind=None):
        b = QPushButton(text)
        if kind:
            b.setObjectName(kind)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(cb)
        return b

    def page(self, title, text):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 12, 4, 8)
        lay.setSpacing(12)
        h = QLabel(title)
        h.setObjectName("h1")
        lay.addWidget(h)
        d = QLabel(text)
        d.setObjectName("dim")
        d.setWordWrap(True)
        lay.addWidget(d)
        return w, lay

    def big(self, text=""):
        l = QLabel(text)
        l.setWordWrap(True)
        l.setStyleSheet(f"font-size:10.5pt; color:{T.FG};")
        return l

    def S(self, k):
        return self.m.S(k)

    def show_step(self, i):
        self.step = i
        self.stack.setCurrentIndex(i)
        for j, l in enumerate(self.dot_lbls):
            col = T.ACCENT if j == i else (T.OK if j < i else T.DIM)
            line = col if j <= i else T.LINE
            l.setStyleSheet(f"color:{col}; font-weight:{'600' if j == i else '400'}; font-size:9pt;"
                            f"border-bottom: 2px solid {line}; padding:6px 2px;")
        self.btn_back.setVisible(0 < i < len(STEPS) - 1)
        self.btn_next.setText("Finish and apply" if i == len(STEPS) - 1 else "Next")
        self.btn_skip.setVisible(i < len(STEPS) - 1)
        if i == len(STEPS) - 1:
            names = {"center_dz": "Center deadzone", "reach": "Full-reach radius", "window_ms": "Snapback window (ms)",
                     "intent": "Intent threshold", "fast_ms": "Fast-release threshold (ms)"}
            lines = [f"· {names.get(k, k)}: {v:g}" for k, v in self.result.items()] or ["· Keep current / recommended defaults"]
            ch = self.char_cb.currentText()
            lines.append(f"· Interface mode: {'Pro' if self.mode_grp.checkedId() == 1 else 'Simple'}")
            if ch != "(none)":
                lines.append(f"· Character profile: {ch}")
            self.done_lbl.setText("\n".join(lines))

    def go(self, d):
        if self.step == len(STEPS) - 1 and d > 0:
            self.finish()
            return
        self.sampling = None
        self.tune = None
        self.show_step(max(0, min(len(STEPS) - 1, self.step + d)))

    # ---------- pages ----------
    def p_connect(self):
        w, lay = self.page(
            "Driver and controller",
            "Takes about two minutes. We check your virtual driver, measure resting center and reach, "
            "dial in snapback protection, and point Slippi Dolphin to the virtual pad."
        )
        self.drv_lbl = self.big()
        lay.addWidget(self.drv_lbl)
        self.drv_btn = self.mkbtn("Install virtual controller driver (ViGEmBus)", self.m.start_vigem_install, "primary")
        lay.addWidget(self.drv_btn)
        self.conn_lbl = self.big()
        lay.addWidget(self.conn_lbl)
        tip = QLabel("Tip: a wired USB cable plugged straight into the motherboard gives the steadiest polling rate.")
        tip.setObjectName("dim")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        lay.addStretch()
        return w

    def p_center(self):
        w, lay = self.page("Stick center", "Let go of the main stick completely, then click Measure and keep hands off for 2 seconds")
        lay.addWidget(self.mkbtn("Measure center (2 s)", lambda: self.sample("center", 2.0), "primary"))
        self.center_lbl = self.big()
        lay.addWidget(self.center_lbl)
        lay.addStretch()
        return w

    def p_spin(self):
        w, lay = self.page("Outer reach", "Click Measure, then roll the main stick slowly around the outer rim for 6 seconds (at least 3 full laps)")
        lay.addWidget(self.mkbtn("Measure reach (6 s)", lambda: self.sample("spin", 6.0), "primary"))
        lay.addWidget(self.polar, 1)
        self.spin_lbl = self.big()
        lay.addWidget(self.spin_lbl)
        return w

    def p_snap(self):
        w, lay = self.page(
            "Snapback measurement",
            "Click Start, then 10 times: push the main stick fully in any direction and let it snap back on its own. "
            "Pause half a second between flicks, or skip to keep your current preset."
        )
        lay.addWidget(self.mkbtn("Start 10-flick test", self.snap_start, "primary"))
        self.snap_lbl = self.big()
        lay.addWidget(self.snap_lbl)
        lay.addStretch()
        return w

    def p_style(self):
        w, lay = self.page("Interface mode and main character", "You can switch between Simple and Pro any time in the top bar")
        self.mode_grp = QButtonGroup(self)
        row = QHBoxLayout()
        row.setSpacing(10)
        for i, (t, d) in enumerate((("Simple", "Goal-oriented presets and visual notch editor"),
                                    ("Pro", "Every 1/80 Melee unit slider, angles, and macros"))):
            b = QPushButton(f"{t}\n{d}")
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setMinimumHeight(72)
            self.mode_grp.addButton(b, i)
            row.addWidget(b)
        self.mode_grp.button(1 if self.m.cfg.get("mode") == "advanced" else 0).setChecked(True)
        lay.addLayout(row)
        lbl = QLabel("Main character (configures jumpsquat frames and starter notches)")
        lbl.setObjectName("dim")
        lay.addWidget(lbl)
        self.char_cb = QComboBox()
        self.char_cb.addItems(["(none)"] + sorted(JUMPSQUAT))
        if self.m.active_char in JUMPSQUAT:
            self.char_cb.setCurrentText(self.m.active_char)
        lay.addWidget(self.char_cb)
        lay.addStretch()
        return w

    def p_dolphin(self):
        w, lay = self.page(
            "Slippi Dolphin",
            "Close Slippi Dolphin first, then click Apply. This sets Port 1 to the virtual controller with radius 63 "
            "and dead zone 0 so Melee units match 1:1. Your previous config is backed up automatically."
        )
        lay.addWidget(self.mkbtn("Apply to Slippi Dolphin", self.apply_dolphin, "primary"))
        self.dol_lbl = self.big()
        lay.addWidget(self.dol_lbl)
        lay.addStretch()
        return w

    def p_done(self):
        w, lay = self.page("Summary", "Click Finish and apply to save these measurements. Ctrl+Z reverts everything in one step.")
        self.done_lbl = self.big()
        lay.addWidget(self.done_lbl)
        lay.addStretch()
        return w

    # ---------- measuring ----------
    def sample(self, kind, secs):
        self.sampling = {"kind": kind, "end": time.time() + secs, "pts": []}
        self.polar.live, self.polar.data = [], None
        (self.center_lbl if kind == "center" else self.spin_lbl).setText(
            "Measuring — hands off the stick…" if kind == "center" else "Measuring — roll slowly around the rim…"
        )

    def snap_start(self):
        self.tune = {"m": [], "armed": False, "due": None}
        self.snap_lbl.setText("Flick and release… 0 / 10")

    def tick(self):
        s = self.m.state
        if self.step == 0:
            vigem = bool(s[SI["vigem_ok"]]) or driver.vigem_installed()
            broken = (not vigem) and driver.vigem_service_broken()
            self.drv_btn.setVisible(not vigem)
            self.drv_btn.setText("Repair / upgrade ViGEmBus to v1.22.0" if broken else "Install virtual controller driver (ViGEmBus)")
            if vigem:
                self.drv_lbl.setText(f"<span style='color:{T.OK}; font-weight:600'>Virtual driver (ViGEmBus) ready</span>")
            elif broken:
                self.drv_lbl.setText(
                    f"<span style='color:{T.GOLD}; font-weight:600'>ViGEmBus driver needs repair (bus device missing)</span><br>"
                    f"<span style='color:{T.FG_SEC}'>An older or broken ViGEmBus service was found without a working virtual bus. Click below to upgrade to v1.22.0.</span>"
                )
            else:
                self.drv_lbl.setText(
                    f"<span style='color:{T.GOLD}; font-weight:600'>Virtual driver (ViGEmBus) not installed yet</span><br>"
                    f"<span style='color:{T.FG_SEC}'>You can install it in one click below, or keep going to calibrate in Live Preview mode.</span>"
                )
            conn = bool(s[SI["running"]] and s[SI["connected"]])
            vslot = int(s[SI["vslot"]])
            vtxt = f"virtual XInput/{vslot}" if vslot >= 0 else "Live Preview (virtual pad pending driver)"
            self.conn_lbl.setText(
                f"<span style='color:{T.OK if conn else T.WARN}; font-weight:600'>"
                f"{'Physical controller connected' if conn else 'No controller detected — plug in your XInput pad'}</span><br>"
                f"<span style='color:{T.DIM}'>XInput/{int(s[SI['slot']])} → {vtxt}</span>"
            )
        if self.sampling:
            sp = self.sampling
            xy = (s[SI["rlx"]], s[SI["rly"]])
            sp["pts"].append(xy)
            if sp["kind"] == "spin":
                self.polar.live.append(xy)
                self.polar.update()
            if time.time() >= sp["end"]:
                self.sampling = None
                if sp["kind"] == "center":
                    r = analyze_center(sp["pts"])
                    self.result["center_dz"] = r["center_dz"]
                    self.center_lbl.setText(
                        f"Resting drift {r['drift']:.3f} · noise {r['noise']:.3f} → center deadzone {r['center_dz']:.2f}"
                    )
                else:
                    r = analyze_spin(sp["pts"])
                    self.polar.data = r["per_angle"]
                    self.polar.update()
                    if r["reach"] is None:
                        self.spin_lbl.setText(f"Only {r['coverage'] * 100:.0f}% of directions covered — click Measure and roll a few more laps")
                    else:
                        self.result["reach"] = r["reach"]
                        self.spin_lbl.setText(f"Weakest direction {r['weakest']:.2f} → full-reach radius {r['reach']:.2f}")
        if self.tune:
            self.snap_tick()

    def snap_tick(self):
        t, s = self.tune, self.m.state
        mag = math.hypot(s[SI["rlx"]], s[SI["rly"]])
        now = time.time()
        if t["due"] is None:
            if mag >= 0.6:
                t["armed"] = True
            elif t["armed"] and mag < 0.16:
                t["armed"], t["due"] = False, now + 0.25
            return
        if now < t["due"]:
            return
        t["due"] = None
        n, i0, h = 400, self.m.hidx.value, self.m.hist
        best = None
        for idx in (0, 2):
            tr = [h[((i0 - n + j) % HIST) * 4 + idx] for j in range(n)]
            mm = snaptune.measure(tr)
            if mm and (best is None or mm["rebound_peak"] > best["rebound_peak"]):
                best = mm
        if best:
            t["m"].append(best)
        k = len(t["m"])
        self.snap_lbl.setText(f"Flick and release… {k} / 10")
        if k >= 10:
            self.tune = None
            sug = snaptune.suggest(t["m"])
            if sug:
                self.result.update({k2: sug[k2] for k2 in ("fast_ms", "window_ms", "intent")})
                self.snap_lbl.setText(
                    f"Peak rebound {sug['worst_peak']:.2f} lasting {sug['worst_rebound_ms']} ms → "
                    f"window {sug['window_ms']} ms, intent {sug['intent']}, fast-release {sug['fast_ms']} ms"
                )
            else:
                self.snap_lbl.setText("Not enough clean flicks — click Start to try again")

    def apply_dolphin(self):
        cfgs = dolphin.found_configs(self.m.cfg.get("custom_dolphin_dir"))
        if not cfgs:
            self.dol_lbl.setText("Slippi Dolphin config not found. Open Slippi Launcher once or select a custom folder in Profiles → Remap & Dolphin.")
            return
        if dolphin.dolphin_running():
            self.dol_lbl.setText("Slippi Dolphin is currently running. Close it and click Apply again.")
            return
        vs = int(self.m.state[SI["vslot"]])
        if vs < 0:
            self.dol_lbl.setText("Virtual controller is not active yet. Install ViGEmBus in Step 1 first, then apply to Dolphin.")
            return
        bk = dolphin.apply(cfgs[0][1], 1, dolphin.ideal_values(vs), os.path.join(self.m_data(), "backups"))
        self.dol_lbl.setText(
            f"Port 1 synced to XInput/{vs} (radius {dolphin.IDEAL_RADIUS}, dead zone 0). "
            f"Backup saved: {os.path.basename(bk) if bk else '-'}"
        )
        self.m.add_log("change", f"Setup wizard: Dolphin Port 1 synced to XInput/{vs}")

    def m_data(self):
        from .gui_qt import DATA
        return DATA

    # ---------- finish ----------
    def finish(self):
        self.timer.stop()
        m = self.m
        if not m.guard_unlocked("apply setup wizard measurements"):
            self.reject()
            return
        m.push_undo()
        # Preserve previous character profile BEFORE applying new character overrides
        ch = self.char_cb.currentText()
        if ch != "(none)" and m.active_char and m.active_char != ch:
            m.chars.save(m.active_char, m.settings_dict(), list(m.remap))
        for k, v in self.result.items():
            m.set(k, v)
        if "window_ms" in self.result:
            m.set("filter_on", 1)
        mode = "advanced" if self.mode_grp.checkedId() == 1 else "beginner"
        m.set_mode(mode)
        if ch != "(none)":
            for k, v in starter_overrides(ch).items():
                m.set(k, v)
            m.chars.save(ch, m.settings_dict(), list(m.remap))
            m.active_char = ch
            m.cfg["active_char"] = ch
            m.refresh_chars()
        m.sync_ui()
        m.cfg["wizard_done"] = True
        m.save_appcfg()
        m.save_profile()
        m.add_log("ok", "Setup complete: " + (", ".join(f"{k}={v:g}" for k, v in self.result.items()) or "defaults kept"))
        self.accept()

    def closeEvent(self, e):
        self.timer.stop()
        self.m.cfg["wizard_done"] = True
        self.m.save_appcfg()
        super().closeEvent(e)

    def reject(self):
        self.timer.stop()
        self.m.cfg["wizard_done"] = True
        self.m.save_appcfg()
        super().reject()
