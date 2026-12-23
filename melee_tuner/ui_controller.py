"""Main window parts: configurable hotkeys, press-to-remap, light shield button, button test."""
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QSlider

from . import audio, gui_qt as g, theme as T
from .characters import DEFAULT_ACTIONS
from .engine import SI
from .remap_macro import BIT_NAMES

ACTIONS = {
    "none": "Nothing",
    "laser": "Laser assist on / off",
    "filter": "Snapback filter on / off",
    "notch": "Notches on / off",
    "notch_next": "Next notch preset",
    "tourney": "Tournament mode on / off",
    "lock": "Settings lock on / off",
    "practice": "Start / stop practice",
    "char_next": "Next character profile",
    "overlay": "Overlay show / hide",
    "undo": "Undo last change",
}
KEY_LABEL = {"START": "Start", "UP": "D-pad up", "DOWN": "D-pad down"}

_MUTATING_HOTKEYS = {"filter", "notch", "notch_next", "undo", "laser", "tourney"}


def bit_name(b):
    return BIT_NAMES.get(b, "?").replace("RB (Z)", "RB")


class ControllerMixin:
    # ---------- hotkeys ----------
    def hotkey_map(self):
        return {**DEFAULT_ACTIONS, **self.cfg.get("hotkey_map", {})}

    def hotkey_card(self):
        c, cl = g.card("Controller hotkeys", "Hold Back / Select and press a button — inputs stay hidden from Melee while Back is held")
        grid = QGridLayout()
        grid.setSpacing(8)
        self.hk_combos = {}
        for r, key in enumerate(DEFAULT_ACTIONS):
            grid.addWidget(g.label(KEY_LABEL.get(key, key)), r, 0)
            cb = QComboBox()
            for a, t in ACTIONS.items():
                cb.addItem(t, a)
            cb.setCurrentIndex(max(0, cb.findData(self.hotkey_map()[key])))
            cb.activated.connect(lambda _i, key=key, cb=cb: self.set_hotkey(key, cb.currentData()))
            grid.addWidget(cb, r, 1)
            self.hk_combos[key] = cb
        grid.setColumnStretch(1, 1)
        cl.addLayout(grid)

        self.cb_sound = g.WrapCheck("Play subtle audio cues on hotkeys, lock toggles, and profile switches")
        self.cb_sound.setChecked(self.cfg.get("sound_cues", True))
        self.cb_sound.clicked.connect(lambda on: (self.cfg.__setitem__("sound_cues", on), self.save_appcfg(),
                                                  audio.play_cue("toggle_on" if on else "toggle_off", on)))
        cl.addWidget(self.cb_sound)
        cl.addWidget(g.label("Back + D-pad left / right always cycles character profiles", "muted", True))
        return c

    def sync_hotkeys(self):
        if not hasattr(self, "hk_combos"):
            return
        hmap = self.hotkey_map()
        for key, cb in self.hk_combos.items():
            cb.setCurrentIndex(max(0, cb.findData(hmap.get(key, "none"))))
        if hasattr(self, "cb_sound"):
            self.cb_sound.setChecked(self.cfg.get("sound_cues", True))

    def set_hotkey(self, key, action):
        if not self.guard_unlocked("edit hotkeys"):
            self.sync_hotkeys()
            return
        self.cfg.setdefault("hotkey_map", {})[key] = action
        self.save_appcfg()

    def on_hotkey(self, key):
        if self.S("hotkeys") < 0.5:
            return
        a = self.hotkey_map().get(key, "none")
        if a == "none":
            return
        if a in _MUTATING_HOTKEYS and not self.guard_unlocked("change settings via hotkey"):
            return
        sound_on = self.cfg.get("sound_cues", True)

        def flip(k, name):
            self.push_undo()
            nxt = 0 if self.S(k) >= 0.5 else 1
            self.set(k, nxt)
            audio.play_cue("toggle_on" if nxt else "toggle_off", sound_on)
            return f"{name} {'on' if nxt else 'off'}"

        if a == "filter":
            msg = flip("filter_on", "Snapback filter")
        elif a == "notch":
            msg = flip("notch_on", "Notches")
        elif a == "notch_next":
            cyc = g.PRESET_CYCLE
            cur = self.current_preset_name() if self.S("notch_on") >= 0.5 else "Off"
            nxt = cyc[(cyc.index(cur) + 1) % len(cyc)] if cur in cyc else cyc[0]
            self.apply_notch_preset(nxt)
            audio.play_cue("toggle_on", sound_on)
            msg = f"Notches: {nxt}"
        elif a == "undo":
            self.undo()
            audio.play_cue("toggle_off", sound_on)
            msg = "Undo"
        elif a == "laser":
            want = self.S("laser_on") < 0.5
            self.set_laser(want)
            is_on = self.S("laser_on") >= 0.5
            audio.play_cue("toggle_on" if is_on else "toggle_off", sound_on)
            msg = f"Laser assist {'on' if is_on else 'off'}"
        elif a == "tourney":
            self.set_tourney(not self.tourney_on())
            msg = f"Tournament mode {'on' if self.tourney_on() else 'off'}"
        elif a == "lock":
            self.set_locked(not self.locked())
            msg = "Settings locked" if self.locked() else "Settings unlocked"
        elif a == "practice":
            self.trainer_toggle()
            audio.play_cue("toggle_on" if self.trainer.active else "toggle_off", sound_on)
            msg = f"Practice {'started' if self.trainer.active else 'stopped'}"
        elif a == "char_next":
            n = self.chars.neighbor(self.active_char, 1)
            if not n:
                return
            self.activate_char(n)
            msg = f"Profile: {n}"
        elif a == "overlay":
            self.toggle_overlay()
            audio.play_cue("toggle_on" if self.overlay.isVisible() else "toggle_off", sound_on)
            msg = f"Overlay {'shown' if self.overlay.isVisible() else 'hidden'}"
        else:
            return
        self.sync_ui()
        self.overlay.show_flash(msg)
        self.add_log("change", f"Hotkey: {msg}")
        if not self.overlay.isVisible() and not self.isActiveWindow():
            self.notify("Melee Tuner", msg)

    # ---------- press-to-remap ----------
    listen = None

    def listen_button(self, slot):
        b = g.button("Press", lambda: self.listen_start(slot, b), "chip")
        b.setToolTip("Click, then press the button on your physical controller")
        return b

    def listen_start(self, slot, btn):
        if not self.guard_unlocked("remap buttons"):
            return
        self.listen_stop()
        self.listen = {"slot": slot, "btn": btn, "until": time.time() + 6, "held": int(self.state[SI["buttons"]])}
        btn.setText("Waiting…")

    def listen_stop(self):
        if self.listen:
            self.listen["btn"].setText("Press")
        self.listen = None

    def listen_step(self, buttons):
        """True while a remap row is waiting for a press."""
        if not self.listen:
            return False
        if time.time() > self.listen["until"]:
            self.listen_stop()
            return False
        fresh = buttons & ~self.listen["held"]
        self.listen["held"] &= buttons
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
            self.combo.prev = buttons
            self.listen_stop()
        return True

    # ---------- light shield ----------
    def light_shield_card(self):
        c, cl = g.card("Light shield button",
                       "Sends a fixed light analog trigger value while held — lower values give a larger, weaker shield")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.ls_combo = QComboBox()
        for n, b in self.remap_choices:
            self.ls_combo.addItem(n, b)
        self.ls_combo.activated.connect(lambda _i: (self.push_undo(), self.set("ls_btn", self.ls_combo.currentData())))
        row.addWidget(self.ls_combo, 1)
        row.addWidget(self.listen_button("ls"))
        cl.addLayout(row)

        row = QHBoxLayout()
        lbl = g.label("Strength")
        lbl.setToolTip(T.GLOSSARY["ls_level"])
        row.addWidget(lbl)
        row.addStretch()
        self.ls_val = g.label("", "val")
        row.addWidget(self.ls_val)
        cl.addLayout(row)

        self.ls_slider = QSlider(Qt.Horizontal)
        self.ls_slider.setRange(17, 54)
        self.ls_slider.sliderPressed.connect(self.push_undo)
        self.ls_slider.valueChanged.connect(lambda v: (self.set("ls_level", v / 100), self.ls_text()))
        cl.addWidget(self.ls_slider)
        self.sync_light_shield()
        return c

    def ls_text(self):
        v = self.S("ls_level")
        self.ls_val.setText(f"{v * 255:.0f} / 140u")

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
        w, lay, head = self.page("Button test", "Press every switch a few times — unexpected double clicks point to worn contacts")
        head.addWidget(g.button("Reset counts", self.buttons_reset))
        c, cl = g.card("Switches")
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
        c, cl = g.card("Analog triggers")
        self.bt_trig = g.label("", "val")
        cl.addWidget(self.bt_trig)
        lay.addWidget(c)
        self.bt_note = g.label("", "dim", True)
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
        bad = []
        for b, l in self.bt.items():
            p0, d0 = self.bt_base[b]
            p, d = s[SI["p0"] + b] - p0, s[SI["d0"] + b] - d0
            if p < 0 or d < 0:
                self.bt_base[b] = (0, 0)
                continue
            if d:
                bad.append(f"{bit_name(b)} ({d:.0f}x)")
            txt = f"{bit_name(b)}\n{p:.0f}" + (f" · {d:.0f} dbl" if d else "")
            active = bool(held >> b & 1)
            key = (active, bool(d))
            if l.text() != txt or l.property("st") != key:
                l.setText(txt)
                l.setProperty("st", key)
                if active:
                    st = f"background:{T.RAISED}; color:{T.FG}; border:1px solid {T.ACCENT}; border-radius:8px; padding:6px; font-weight:600;"
                elif d:
                    st = f"background:#2a1719; color:#f2a2a6; border:1px solid #59262a; border-radius:8px; padding:6px;"
                else:
                    st = f"background:{T.DEEP}; color:{T.FG_SEC}; border:1px solid {T.LINE}; border-radius:8px; padding:6px;"
                l.setStyleSheet(st)
        for i, k in enumerate(("rlt", "rrt")):
            self.bt_max[i] = max(self.bt_max[i], s[SI[k]])
        self.bt_trig.setText(f"L {s[SI['rlt']] * 100:3.0f}% (peak {self.bt_max[0] * 100:3.0f}%)   ·   "
                             f"R {s[SI['rrt']] * 100:3.0f}% (peak {self.bt_max[1] * 100:3.0f}%)")
        self.bt_note.setText("Possible double clicking: " + ", ".join(bad) if bad else "No double clicks detected")
