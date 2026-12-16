"""Main window parts: configurable hotkeys, press-to-remap, light shield button, button test."""
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QSlider

from . import gui_qt as g
from .characters import DEFAULT_ACTIONS
from .engine import SI
from .remap_macro import BIT_NAMES

ACTIONS = {"none": "Nothing", "laser": "Laser assist on / off", "filter": "Snapback filter on / off",
           "notch": "Notches on / off", "notch_next": "Next notch preset", "tourney": "Tournament mode on / off",
           "practice": "Start / stop practice", "char_next": "Next character profile", "overlay": "Overlay show / hide",
           "undo": "Undo last change"}
KEY_LABEL = {"START": "Start", "UP": "D-pad up", "DOWN": "D-pad down"}


def bit_name(b):
    return BIT_NAMES.get(b, "?").replace("RB (Z)", "RB")


class ControllerMixin:
    # ---------- hotkeys ----------
    def hotkey_map(self):
        return {**DEFAULT_ACTIONS, **self.cfg.get("hotkey_map", {})}

    def hotkey_card(self):
        c, cl = g.card("Hotkeys (hold Back, then press)")
        grid = QGridLayout()
        self.hk_combos = {}
        for r, key in enumerate(DEFAULT_ACTIONS):
            grid.addWidget(g.label(KEY_LABEL.get(key, key)), r, 0)
            cb = QComboBox()
            for a, t in ACTIONS.items():
                cb.addItem(t, a)
            cb.setCurrentIndex(cb.findData(self.hotkey_map()[key]))
            cb.activated.connect(lambda _i, key=key, cb=cb: self.set_hotkey(key, cb.currentData()))
            grid.addWidget(cb, r, 1)
            self.hk_combos[key] = cb
        cl.addLayout(grid)
        cl.addWidget(g.label("Back + D-pad left / right always switches character profile. While Back is held these "
                             "buttons are not sent to the game.", "dim", True))
        return c

    def set_hotkey(self, key, action):
        self.cfg.setdefault("hotkey_map", {})[key] = action
        self.save_appcfg()

    def on_hotkey(self, key):
        if self.S("hotkeys") < 0.5:
            return
        a = self.hotkey_map().get(key, "none")

        def flip(k, name):
            self.push_undo()
            self.set(k, 0 if self.S(k) >= 0.5 else 1)
            return f"{name} " + ("ON" if self.S(k) >= 0.5 else "OFF")

        if a == "filter":
            msg = flip("filter_on", "Snapback filter")
        elif a == "notch":
            msg = flip("notch_on", "Notches")
        elif a == "notch_next":
            cyc = g.PRESET_CYCLE
            cur = self.current_preset_name() if self.S("notch_on") >= 0.5 else "Off"
            nxt = cyc[(cyc.index(cur) + 1) % len(cyc)] if cur in cyc else cyc[0]
            self.apply_notch_preset(nxt)
            msg = f"Notches: {nxt}"
        elif a == "undo":
            self.undo()
            msg = "Undo"
        elif a == "laser":
            self.set_laser(self.S("laser_on") < 0.5)
            msg = "Laser assist " + ("ON" if self.S("laser_on") >= 0.5 else "OFF")
        elif a == "tourney":
            self.set_tourney(not self.tourney_on())
            msg = "Tournament mode " + ("ON" if self.tourney_on() else "OFF")
        elif a == "practice":
            self.trainer_toggle()
            msg = "Practice " + ("ON" if self.trainer.active else "OFF")
        elif a == "char_next":
            n = self.chars.neighbor(self.active_char, 1)
            if n:
                self.activate_char(n)
            return
        elif a == "overlay":
            return self.toggle_overlay()
        else:
            return
        self.sync_ui()
        self.overlay.show_flash(msg)
        self.add_log("change", f"Hotkey: {msg}")
        if not self.overlay.isVisible() and not self.isActiveWindow():
            g.toast("Melee Tuner", msg)

    # ---------- press-to-remap ----------
    listen = None

    def listen_button(self, slot):
        b = g.button("Press…", lambda: self.listen_start(slot, b), "chip")
        b.setToolTip("Click, then press the button on your controller")
        return b

    def listen_start(self, slot, btn):
        self.listen_stop()
        self.listen = {"slot": slot, "btn": btn, "until": time.time() + 6, "held": int(self.state[SI["buttons"]])}
        btn.setText("Waiting…")

    def listen_stop(self):
        if self.listen:
            self.listen["btn"].setText("Press…")
        self.listen = None

    def listen_step(self, buttons):
        """True while a remap row is waiting for a press."""
        if not self.listen:
            return False
        if time.time() > self.listen["until"]:
            self.listen_stop()
            return False
        fresh = buttons & ~self.listen["held"]
        self.listen["held"] &= buttons            # a button held since the click counts once released
        if fresh:
            bit = (fresh & -fresh).bit_length() - 1
            slot = self.listen["slot"]
            if slot == "ls":
                self.push_undo()
                self.set("ls_btn", bit)
            else:
                self.set_remap(slot, bit)
            self.sync_remap()
            self.sync_light_shield()
            self.combo.prev = buttons             # this press is not a hotkey
            self.listen_stop()
        return True

    # ---------- light shield ----------
    def light_shield_card(self):
        c, cl = g.card("Light shield button")
        row = QHBoxLayout()
        self.ls_combo = QComboBox()
        for n, b in self.remap_choices:
            self.ls_combo.addItem(n, b)
        self.ls_combo.activated.connect(lambda _i: (self.push_undo(), self.set("ls_btn", self.ls_combo.currentData())))
        row.addWidget(self.ls_combo, 1)
        row.addWidget(self.listen_button("ls"))
        cl.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(g.label("Strength"))
        row.addStretch()
        self.ls_val = g.label("", "val")
        row.addWidget(self.ls_val)
        cl.addLayout(row)
        self.ls_slider = QSlider(Qt.Horizontal)
        self.ls_slider.setRange(17, 54)
        self.ls_slider.sliderPressed.connect(self.push_undo)
        self.ls_slider.valueChanged.connect(lambda v: (self.set("ls_level", v / 100), self.ls_text()))
        cl.addWidget(self.ls_slider)
        cl.addWidget(g.label("While held, the game gets a fixed light trigger press. The button stops doing its normal "
                             "job. Lower = bigger, weaker shield.", "dim", True))
        self.sync_light_shield()
        return c

    def ls_text(self):
        v = self.S("ls_level")
        self.ls_val.setText(f"{v * 255:.0f} of 140 units")

    def sync_light_shield(self):
        if not hasattr(self, "ls_slider"):
            return
        self.ls_combo.setCurrentIndex(max(0, self.ls_combo.findData(int(self.S("ls_btn")))))
        self.ls_slider.blockSignals(True)
        self.ls_slider.setValue(round(self.S("ls_level") * 100))
        self.ls_slider.blockSignals(False)
        self.ls_text()

    # ---------- button test ----------
    def build_buttons(self):
        w, lay, head = self.page("Button test", "Press every button a few times. It lights up while held. A double "
                                                "click you did not make means the switch is worn.")
        head.addWidget(g.button("Reset counts", self.buttons_reset))
        c, cl = g.card("Buttons")
        grid = QGridLayout()
        grid.setSpacing(8)
        self.bt = {}
        for i, bit in enumerate([b for b in BIT_NAMES]):
            l = g.label("")
            l.setAlignment(Qt.AlignCenter)
            l.setMinimumHeight(52)
            grid.addWidget(l, i // 3, i % 3)
            self.bt[bit] = l
        cl.addLayout(grid)
        lay.addWidget(c)
        c, cl = g.card("Triggers")
        self.bt_trig = g.label("", wrap=True)
        cl.addWidget(self.bt_trig)
        lay.addWidget(c)
        self.bt_note = g.label("", wrap=True)
        lay.addWidget(self.bt_note)
        lay.addStretch()
        self.buttons_reset()
        return w

    def buttons_reset(self):
        self.bt_base = {b: (self.state[SI["p0"] + b], self.state[SI["d0"] + b]) for b in self.bt}
        self.bt_max = [0.0, 0.0]

    def update_buttons(self):
        s = self.state
        held = int(s[SI["buttons"]])
        bad, sheet = [], {}
        for b, l in self.bt.items():
            p0, d0 = self.bt_base[b]
            p, d = s[SI["p0"] + b] - p0, s[SI["d0"] + b] - d0
            if p < 0 or d < 0:                       # engine restarted: counters began again
                self.bt_base[b] = (0, 0)
                continue
            if d:
                bad.append(f"{bit_name(b)} ({d:.0f}x)")
            txt = f"{bit_name(b)}\n{p:.0f} presses" + (f" · {d:.0f} double" if d else "")
            col = g.ACCENT if held >> b & 1 else "#5a2630" if d else g.BG
            if l.text() != txt or l.property("col") != col:
                l.setText(txt)
                l.setProperty("col", col)
                l.setStyleSheet(f"background:{col}; border-radius:8px; padding:6px;")
        for i, k in enumerate(("rlt", "rrt")):
            self.bt_max[i] = max(self.bt_max[i], s[SI[k]])
        self.bt_trig.setText(f"L now {s[SI['rlt']] * 100:.0f}%, highest {self.bt_max[0] * 100:.0f}%      "
                             f"R now {s[SI['rrt']] * 100:.0f}%, highest {self.bt_max[1] * 100:.0f}%")
        self.bt_note.setText("Possible double clicking: " + ", ".join(bad) if bad else "No double clicks seen.")
