"""Main window parts: tournament mode, settings lock, settings history, backup, play-session summary."""
import json
import os
import time

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QListWidget, QMessageBox

from . import audio, dolphin, gui_qt as g, icons, legality, theme as T
from .engine import SETTINGS, SI
from .remap_macro import REMAP_LEN
from .store import (SessionTracker, SettingsHistory, diff_settings, make_backup, restore_backup, session_text)


class SafetyMixin:
    # ---------- settings lock ----------
    def locked(self):
        return bool(self.cfg.get("locked", False))

    def guard_unlocked(self, action="change settings"):
        """Return True if unlocked; otherwise log, flash, play cue, and return False."""
        if not self.locked():
            return True
        msg = f"Settings are locked — unlock first to {action}"
        self.add_log("info", msg)
        if hasattr(self, "overlay"):
            self.overlay.show_flash("Settings locked")
        audio.play_cue("lock", self.cfg.get("sound_cues", True))
        return False

    def set_locked(self, on, quiet=False):
        on = bool(on)
        if on == self.locked():
            return
        self.cfg["locked"] = on
        self.save_appcfg()
        self.sync_lock()
        if not quiet:
            audio.play_cue("lock", self.cfg.get("sound_cues", True))
            self.add_log("change", "Settings locked for tournament play" if on else "Settings unlocked")
            if hasattr(self, "overlay"):
                self.overlay.show_flash("Settings locked" if on else "Settings unlocked")

    def sync_lock(self):
        on = self.locked()
        for b in getattr(self, "lock_btns", []):
            b.setText("Locked" if on else "Lock settings")
            col = T.GOLD if on else T.FG_SEC
            b.setIcon(icons.make_icon("lock" if on else "unlock", 16, col, col))
            b.setIconSize(QSize(15, 15))
            b.setProperty("checked", on)
            b.setStyleSheet(f"border-color:{T.GOLD}; color:{T.GOLD};" if on else "")

        enabled = not on
        for sl in getattr(self, "sliders", {}).values():
            sl.setEnabled(enabled)
        for cb in getattr(self, "checks", {}).values():
            cb.setEnabled(enabled)
        if hasattr(self, "gate_group"):
            for btn in self.gate_group.buttons():
                btn.setEnabled(enabled)
        for grp, _opts in getattr(self, "quick", {}).values():
            for btn in grp.buttons():
                btn.setEnabled(enabled)
        for cb in getattr(self, "combos", {}).values():
            cb.setEnabled(enabled)
        for attr in ("ls_combo", "ls_slider", "adv_apply", "cal_apply"):
            w = getattr(self, attr, None)
            if w is not None:
                if attr == "cal_apply":
                    w.setEnabled(enabled and bool(getattr(self, "cal_result", None)))
                else:
                    w.setEnabled(enabled)

    def lock_button(self, compact=False):
        b = g.button("Lock settings", lambda: self.set_locked(not self.locked()),
                     "chip" if compact else None, "unlock")
        self.lock_btns = getattr(self, "lock_btns", []) + [b]
        self.sync_lock()
        return b

    # ---------- tournament mode ----------
    def tourney_on(self):
        return self.cfg.get("tourney") is not None

    def set_tourney(self, on, quiet=False):
        if on == self.tourney_on():
            return
        if not quiet and not self.guard_unlocked("toggle tournament mode"):
            return
        self.push_undo()
        if on:
            vals = legality.tournament_safe_values(self.S)
            self.cfg["tourney"] = {k: self.S(k) for k in vals}
        else:
            vals = self.cfg.pop("tourney")
        for k, v in vals.items():
            self.set(k, v, force=True)
        self.save_appcfg()
        self.sync_ui()
        self.sync_tourney()
        if not quiet:
            audio.play_cue("tourney", self.cfg.get("sound_cues", True))
            self.add_log("change", "Tournament mode on: laser assist, macros, and excess cardinal snap disabled"
                         if on else "Tournament mode off: previous settings restored")

    def sync_tourney(self):
        on = self.tourney_on()
        for b in getattr(self, "tourney_btns", []):
            b.setText("Tournament mode on (click to restore)" if on else "Tournament mode")
            col = T.OK if on else T.FG_SEC
            b.setIcon(icons.make_icon("shield", 16, col, col))
            b.setIconSize(QSize(15, 15))
            b.setStyleSheet(f"border-color:{T.OK}; color:{T.OK};" if on else "")

    def tourney_button(self):
        b = g.button("", lambda: self.set_tourney(not self.tourney_on()), icon_name="shield")
        self.tourney_btns = getattr(self, "tourney_btns", []) + [b]
        self.sync_tourney()
        return b

    # ---------- settings history ----------
    def init_history(self):
        self.set_history = SettingsHistory(os.path.join(g.DATA, "settings_history.json"))
        self.record_history(force=True)
        self.hist_sig = (self.snapshot(), tuple(self.remap), self.active_char)
        self.hist_dirty = False

    def record_history(self, force=False):
        return self.set_history.add(self.settings_dict(), self.remap, self.active_char, force=force)

    def history_tick(self):
        sig = (self.snapshot(), tuple(self.remap), self.active_char)
        if sig != self.hist_sig:
            self.hist_sig, self.hist_t = sig, time.time()
            self.hist_dirty = True
        elif getattr(self, "hist_dirty", False) and time.time() - self.hist_t > 2:
            self.hist_dirty = False
            if self.record_history():
                self.refresh_versions()

    def build_versions(self):
        w, lay, _ = self.page("Settings history", "A snapshot is kept whenever your settings change — pick one to compare or restore")
        c, cl = g.card("Snapshots")
        self.ver_list = QListWidget()
        self.ver_list.setMinimumHeight(220)
        self.ver_list.currentRowChanged.connect(self.show_version)
        cl.addWidget(self.ver_list)
        self.ver_diff = g.label("", "dim", True)
        cl.addWidget(self.ver_diff)
        cl.addWidget(g.button("Restore this version", self.restore_version, "primary", "undo"))
        lay.addWidget(c)
        lay.addStretch()
        self.refresh_versions()
        return w

    def refresh_versions(self):
        if not hasattr(self, "ver_list"):
            return
        items = self.set_history.items
        self.ver_list.blockSignals(True)
        self.ver_list.clear()
        for i in range(len(items) - 1, -1, -1):
            e = items[i]
            prev = next((items[j] for j in range(i - 1, -1, -1) if items[j]["char"] == e["char"]), None)
            if prev is None:
                what = "initial snapshot"
            else:
                ch = [SETTINGS[k][3] for k, _a, _b in diff_settings(prev["settings"], e["settings"]) if k in SETTINGS]
                if prev["remap"] != e["remap"]:
                    ch.append("Remap")
                what = ", ".join(ch[:3]) + (f" +{len(ch) - 3}" if len(ch) > 3 else "") or "no change"
            self.ver_list.addItem(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(e['t']))}   "
                                  f"{e['char'] or 'Default'}   {what}")
        self.ver_list.blockSignals(False)
        self.ver_diff.setText("Select a version to inspect differences")

    def picked_version(self):
        r = self.ver_list.currentRow()
        return self.set_history.items[-1 - r] if 0 <= r < len(self.set_history.items) else None

    def show_version(self, _row=None):
        e = self.picked_version()
        if not e:
            return
        d = diff_settings(self.settings_dict(), e["settings"])
        txt = [f"{SETTINGS[k][3]}: {a:g} now → {b:g} then" for k, a, b in d]
        if list(self.remap) != e["remap"]:
            txt.append("Button remap differs")
        self.ver_diff.setText("\n".join(txt) or "Matches your current settings")

    def restore_version(self):
        if not self.guard_unlocked("restore a previous version"):
            return
        e = self.picked_version()
        if not e:
            return
        self.push_undo()
        self.apply_settings_dict(e["settings"])
        if len(e["remap"]) == REMAP_LEN:
            for i, v in enumerate(e["remap"]):
                self.remap[i] = int(v)
        self.sync_ui()
        self.sync_remap()
        self.show_version()
        self.add_log("change", "Settings restored from " + time.strftime("%Y-%m-%d %H:%M", time.localtime(e["t"])))

    # ---------- backup ----------
    def backup_card(self):
        c, cl = g.card("Backup", "Single zip file containing profiles, settings, history, and trainer results (logs excluded)")
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(g.button("Save backup", self.backup_save, "primary", "export"))
        row.addWidget(g.button("Restore backup", self.backup_restore, icon_name="download"))
        cl.addLayout(row)
        return c

    def backup_save(self):
        name = time.strftime("MeleeTuner_backup_%Y-%m-%d_%H-%M.zip")
        fn, _ = QFileDialog.getSaveFileName(self, "Save backup", os.path.join(g.EXPORTS, name), "Backup (*.zip)")
        if fn:
            self.save_profile()
            self.commit_history()
            n = make_backup(g.DATA, fn)
            self.add_log("ok", f"Backup saved ({n} files): {os.path.basename(fn)}")

    def backup_restore(self):
        if not self.guard_unlocked("restore a backup"):
            return
        fn, _ = QFileDialog.getOpenFileName(self, "Restore backup", g.EXPORTS, "Backup (*.zip)")
        if not fn or QMessageBox.question(
                self, "Restore backup", "Replace your current profiles and settings with this backup?\n"
                "Your current setup is saved to the exports folder first.") != QMessageBox.Yes:
            return
        self.do_restore(fn)

    def do_restore(self, fn):
        self.save_profile()
        make_backup(g.DATA, os.path.join(g.EXPORTS, time.strftime("before_restore_%Y-%m-%d_%H-%M-%S.zip")))
        try:
            n = restore_backup(fn, g.DATA)
        except (OSError, ValueError, KeyError) as e:
            return self.add_log("warn", f"Restore failed: {e}")
        except Exception as e:  # noqa: BLE001
            return self.add_log("warn", f"Restore failed, the file is damaged: {e}")
        self.cfg = self.load_appcfg()
        self.active_char = self.cfg.get("active_char")
        self.load_profile(silent=True)
        self.set_history = SettingsHistory(os.path.join(g.DATA, "settings_history.json"))
        self.history.reload()
        self.health.reload()
        self.rep_stats.reload()
        self.init_sessions()
        self.sync_ui()
        self.sync_remap()
        self.sync_tourney()
        self.sync_lock()
        self.refresh_chars()
        self.refresh_versions()
        self.refresh_history_chart()
        self.refresh_sessions()
        self.refresh_health()
        self.trend_show()
        if hasattr(self, "sync_hotkeys"):
            self.sync_hotkeys()
        self.add_log("ok", f"Backup restored ({n} files)")

    # ---------- play sessions ----------
    def init_sessions(self):
        self.sess = SessionTracker()
        self.playing = False
        self.sess_next = 0.0
        self.sess_path = os.path.join(g.DATA, "sessions.json")
        try:
            with open(self.sess_path, encoding="utf-8") as f:
                self.sessions = json.load(f)
        except (OSError, ValueError):
            self.sessions = []

    def session_tick(self):
        now = time.time()
        if now < self.sess_next:
            return
        self.sess_next = now + 3
        self.playing = dolphin.dolphin_running()
        s = self.state
        done = self.sess.update(self.playing, {k: s[SI[k]] for k in SessionTracker.KEYS}, now)
        if done:
            self.sessions = (self.sessions + [done])[-200:]
            try:
                with open(self.sess_path, "w", encoding="utf-8") as f:
                    json.dump(self.sessions, f, indent=1)
            except OSError:
                pass
            self.add_log("info", "Session finished: " + session_text(done))
            self.notify("Melee session finished", session_text(done))
            self.refresh_sessions()
            self.on_session_end(done)

    def on_session_end(self, _summary):
        self.trend_scan()
        if self.advice_run():
            self.add_log("info", "Snapback check has a suggestion — open Tuning to review")

    def session_card(self):
        c, cl = g.card("Recent sessions")
        self.sess_lbl = g.label("", "dim", True)
        cl.addWidget(self.sess_lbl)
        self.refresh_sessions()
        return c

    def refresh_sessions(self):
        if not hasattr(self, "sess_lbl"):
            return
        self.sess_lbl.setText("\n".join(
            time.strftime("%Y-%m-%d %H:%M", time.localtime(s["start"])) + "   " + session_text(s)
            for s in self.sessions[:-4:-1]) or "A session summary appears here after you close Slippi Dolphin")
