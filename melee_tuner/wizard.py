"""First-run setup wizard: connect → center → spin → snapback → style → Dolphin → done.

Each measuring step reads the live engine state from the main window; nothing is applied
until the final step, and one Ctrl+Z restores the previous settings.
"""
import math
import os
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from . import dolphin, snaptune
from .calibration import analyze_center, analyze_spin
from .characters import JUMPSQUAT, starter_overrides
from .engine import HIST, SI

STEPS = ["Connect", "Center", "Spin", "Snapback", "Style", "Dolphin", "Done"]


class SetupWizard(QDialog):
    def __init__(self, main):
        super().__init__(main)
        from .gui_qt import ACCENT, BG, CARD, DIM, LINE, OK, OUT, PANEL, WARN, PolarView, shine_pixmap
        self.c = dict(ACCENT=ACCENT, BG=BG, CARD=CARD, DIM=DIM, LINE=LINE, OK=OK, OUT=OUT, WARN=WARN)
        self.m = main
        self.setWindowTitle("Melee Tuner · Setup")
        self.setMinimumSize(600, 420)
        self.resize(760, 600)
        self.setStyleSheet(f"QDialog{{background:{PANEL};}}")
        self.result = {}
        self.sampling = None
        self.tune = None

        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(12)
        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(shine_pixmap(36))
        head.addWidget(logo)
        t = QLabel("Setup")
        t.setObjectName("h1")
        head.addWidget(t)
        head.addStretch()
        v.addLayout(head)
        self.dots = QHBoxLayout()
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
            sa = QScrollArea()               # small windows scroll instead of clipping
            sa.setWidgetResizable(True)
            sa.setFrameShape(QFrame.NoFrame)
            sa.setWidget(p)
            self.stack.addWidget(sa)

        nav = QHBoxLayout()
        self.btn_skip = self.mkbtn("Skip setup", self.reject)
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
        lay.setContentsMargins(4, 8, 4, 8)
        lay.setSpacing(10)
        h = QLabel(title)
        h.setStyleSheet("font-size:18pt; font-weight:800; color:white;")
        lay.addWidget(h)
        d = QLabel(text)
        d.setWordWrap(True)
        d.setStyleSheet(f"color:{self.c['DIM']}; font-size:11pt;")
        lay.addWidget(d)
        return w, lay

    def big(self, text=""):
        l = QLabel(text)
        l.setWordWrap(True)
        l.setStyleSheet("font-size:12pt;")
        return l

    def S(self, k):
        return self.m.S(k)

    def show_step(self, i):
        self.step = i
        self.stack.setCurrentIndex(i)
        for j, l in enumerate(self.dot_lbls):
            col = self.c["ACCENT"] if j == i else (self.c["OK"] if j < i else self.c["DIM"])
            l.setStyleSheet(f"color:{col}; font-weight:{'800' if j == i else '600'};"
                            f"border-bottom: 3px solid {col if j <= i else self.c['LINE']}; padding:4px;")
        self.btn_back.setVisible(0 < i < len(STEPS) - 1)
        self.btn_next.setText("Finish" if i == len(STEPS) - 1 else "Next")
        self.btn_skip.setVisible(i < len(STEPS) - 1)
        if i == len(STEPS) - 1:
            names = {"center_dz": "Center deadzone", "reach": "Full-reach radius", "window_ms": "Snapback window",
                     "intent": "Intent threshold", "fast_ms": "Fast-release threshold"}
            lines = [f"• {names.get(k, k)}: {v:g}" for k, v in self.result.items()] or ["• Recommended defaults"]
            ch = self.char_cb.currentText()
            lines.append(f"• Mode: {'Advanced' if self.mode_grp.checkedId() == 1 else 'Beginner'}")
            if ch != "(none)":
                lines.append(f"• Character profile: {ch}")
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
        w, lay = self.page("Welcome", "This takes about two minutes. We'll check your controller, measure the stick, "
                                      "fix snapback, and set up Slippi Dolphin. You can redo it any time from the "
                                      "header.")
        self.conn_lbl = self.big()
        lay.addWidget(self.conn_lbl)
        lay.addWidget(self.big("Tip: a USB cable plugged straight into the motherboard gives the lowest, steadiest "
                               "latency."))
        lay.addStretch()
        return w

    def p_center(self):
        w, lay = self.page("Center", "Let go of the main stick completely, then press Measure. Keep hands off for "
                                     "2 seconds.")
        lay.addWidget(self.mkbtn("Measure", lambda: self.sample("center", 2.0), "primary"))
        self.center_lbl = self.big()
        lay.addWidget(self.center_lbl)
        lay.addStretch()
        return w

    def p_spin(self):
        w, lay = self.page("Spin", "Press Measure, then roll the main stick slowly along the outer edge for "
                                   "6 seconds, at least three full laps.")
        lay.addWidget(self.mkbtn("Measure", lambda: self.sample("spin", 6.0), "primary"))
        lay.addWidget(self.polar, 1)
        self.spin_lbl = self.big()
        lay.addWidget(self.spin_lbl)
        return w

    def p_snap(self):
        w, lay = self.page("Snapback", "Press Start, then 10 times: push the main stick all the way in any "
                                       "direction and let go so it snaps back by itself. Pause half a second "
                                       "between flicks. Optional: skip to keep the Normal preset.")
        lay.addWidget(self.mkbtn("Start", self.snap_start, "primary"))
        self.snap_lbl = self.big()
        lay.addWidget(self.snap_lbl)
        lay.addStretch()
        return w

    def p_style(self):
        w, lay = self.page("Your style", "Pick how much control you want. You can switch any time in the header.")
        self.mode_grp = QButtonGroup(self)
        row = QHBoxLayout()
        for i, (t, d) in enumerate((("Beginner", "One-click presets.\nRecommended."),
                                    ("Advanced", "Every slider,\nmacros and details."))):
            b = QPushButton(f"{t}\n{d}")
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setMinimumHeight(70)
            self.mode_grp.addButton(b, i)
            row.addWidget(b)
        self.mode_grp.button(1 if self.m.cfg.get("mode") == "advanced" else 0).setChecked(True)
        lay.addLayout(row)
        lay.addWidget(self.big("Main character (sets jumpsquat and suggested notches):"))
        self.char_cb = QComboBox()
        self.char_cb.addItems(["(none)"] + sorted(JUMPSQUAT))
        if self.m.active_char in JUMPSQUAT:
            self.char_cb.setCurrentText(self.m.active_char)
        lay.addWidget(self.char_cb)
        lay.addStretch()
        return w

    def p_dolphin(self):
        w, lay = self.page("Slippi Dolphin", "Close Slippi Dolphin, then press Apply. Dolphin will use the "
                                             "virtual pad with the ideal radius and no double deadzone. Your old "
                                             "config is backed up.")
        lay.addWidget(self.mkbtn("Apply to Dolphin", self.apply_dolphin, "primary"))
        self.dol_lbl = self.big()
        lay.addWidget(self.dol_lbl)
        lay.addStretch()
        return w

    def p_done(self):
        w, lay = self.page("All set", "Press Finish to apply. Play a few games, then check Home: if snapbacks "
                                      "still leak, rerun the snapback step or pick Strong in Tuning.")
        self.done_lbl = self.big()
        lay.addWidget(self.done_lbl)
        lay.addStretch()
        return w

    # ---------- measuring ----------
    def sample(self, kind, secs):
        self.sampling = {"kind": kind, "end": time.time() + secs, "pts": []}
        self.polar.live, self.polar.data = [], None
        (self.center_lbl if kind == "center" else self.spin_lbl).setText("Measuring…")

    def snap_start(self):
        self.tune = {"m": [], "armed": False, "due": None}
        self.snap_lbl.setText("Flick and release… 0/10")

    def tick(self):
        s = self.m.state
        if self.step == 0:
            conn = s[SI["running"]] and s[SI["connected"]]
            self.conn_lbl.setText(
                f"<span style='color:{self.c['OK'] if conn else self.c['WARN']}; font-weight:800'>"
                f"{'● Controller connected' if conn else '● No controller found: plug it in'}</span><br>"
                f"<span style='color:{self.c['DIM']}'>Physical XInput/{int(s[SI['slot']])} → virtual "
                f"XInput/{int(s[SI['vslot']])}</span>")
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
                    self.center_lbl.setText(f"✔ Drift {r['drift']:.3f}, noise {r['noise']:.3f} → center deadzone "
                                            f"{r['center_dz']:.2f}")
                else:
                    r = analyze_spin(sp["pts"])
                    self.polar.data = r["per_angle"]
                    self.polar.update()
                    if r["reach"] is None:
                        self.spin_lbl.setText(f"Only {r['coverage'] * 100:.0f}% of directions covered. Measure again "
                                              f"and do more laps.")
                    else:
                        self.result["reach"] = r["reach"]
                        self.spin_lbl.setText(f"✔ Weakest direction {r['weakest']:.2f} → full-reach radius "
                                              f"{r['reach']:.2f}")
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
        self.snap_lbl.setText(f"Flick and release… {k}/10")
        if k >= 10:
            self.tune = None
            sug = snaptune.suggest(t["m"])
            if sug:
                self.result.update({k2: sug[k2] for k2 in ("fast_ms", "window_ms", "intent")})
                self.snap_lbl.setText(f"✔ Worst rebound {sug['worst_peak']:.2f} lasting {sug['worst_rebound_ms']} ms "
                                      f"→ window {sug['window_ms']} ms, intent {sug['intent']}, fast-release "
                                      f"{sug['fast_ms']} ms")
            else:
                self.snap_lbl.setText("Not enough clean flicks. Press Start to try again.")

    def apply_dolphin(self):
        cfgs = dolphin.found_configs()
        if not cfgs:
            self.dol_lbl.setText("Dolphin config not found. Open Slippi Launcher once, then retry.")
            return
        if dolphin.dolphin_running():
            self.dol_lbl.setText("Slippi Dolphin is still open. Close it and press Apply again.")
            return
        vs = int(self.m.state[SI["vslot"]])
        bk = dolphin.apply(cfgs[0][1], 1, dolphin.ideal_values(vs), os.path.join(self.m_data(), "backups"))
        self.dol_lbl.setText(f"✔ Port 1 → virtual XInput/{vs}, radius {dolphin.IDEAL_RADIUS}, dead zone 0. "
                             f"Backup: {os.path.basename(bk) if bk else '-'}")
        self.m.add_log("change", f"Wizard: Dolphin config applied (XInput/{vs})")

    def m_data(self):
        from .gui_qt import DATA
        return DATA

    def showEvent(self, e):
        super().showEvent(e)

    # ---------- finish ----------
    def finish(self):
        m = self.m
        m.push_undo()
        for k, v in self.result.items():
            m.set(k, v)
        if "window_ms" in self.result:
            m.set("filter_on", 1)
        elif not self.result.get("fast_ms"):
            m.set_snap_level("Normal")
        mode = "advanced" if self.mode_grp.checkedId() == 1 else "beginner"
        m.set_mode(mode)
        ch = self.char_cb.currentText()
        if ch != "(none)":
            for k, v in starter_overrides(ch).items():
                m.set(k, v)
            m.chars.save(ch, m.settings_dict(), list(m.remap))
            m.activate_char(ch)
        m.sync_ui()
        m.cfg["wizard_done"] = True
        m.save_appcfg()
        m.save_profile()
        m.add_log("ok", "Setup complete: " + (", ".join(f"{k}={v:g}" for k, v in self.result.items()) or "defaults"))
        self.accept()

    def closeEvent(self, e):
        self.m.cfg["wizard_done"] = True
        self.m.save_appcfg()
        super().closeEvent(e)

    def reject(self):
        self.m.cfg["wizard_done"] = True
        self.m.save_appcfg()
        super().reject()

    def done_text(self):
        return ""
