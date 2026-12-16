"""Main window parts: tournament mode, settings history, backup, play-session summary."""
import json
import os
import time

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QListWidget, QMessageBox

from . import dolphin, gui_qt as g, legality
from .engine import SETTINGS, SI
from .remap_macro import REMAP_LEN
from .store import (SessionTracker, SettingsHistory, diff_settings, make_backup, restore_backup, session_text)


class SafetyMixin:
    # ---------- tournament mode ----------
    def tourney_on(self):
        return self.cfg.get("tourney") is not None

    def set_tourney(self, on, quiet=False):
        if on == self.tourney_on():
            return
        self.push_undo()
        if on:
            vals = legality.tournament_safe_values(self.S)
            self.cfg["tourney"] = {k: self.S(k) for k in vals}
        else:
            vals = self.cfg.pop("tourney")
        for k, v in vals.items():
            self.set(k, v)
        self.save_appcfg()
        self.sync_ui()
        self.sync_tourney()
        if not quiet:
            self.add_log("change", "Tournament mode ON: laser assist, macros and extra snapping are off."
                         if on else "Tournament mode OFF: your own settings are back.")

    def sync_tourney(self):
        on = self.tourney_on()
        for b in getattr(self, "tourney_btns", []):
            b.setText("✔  Tournament mode is ON (click to restore)" if on else "Tournament mode: off")

    def tourney_button(self):
        b = g.button("", lambda: self.set_tourney(not self.tourney_on()))
        self.tourney_btns = getattr(self, "tourney_btns", []) + [b]
        self.sync_tourney()
        return b

    # ---------- settings history ----------
    def init_history(self):
        self.set_history = SettingsHistory(os.path.join(g.DATA, "settings_history.json"))
        self.record_history(force=True)
        self.hist_sig = None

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
        w, lay, _ = self.page("Settings history", "A version is kept every time your settings change. Pick one to "
                                                  "compare it with what you use now.")
        c, cl = g.card("Versions")
        self.ver_list = QListWidget()
        self.ver_list.setMinimumHeight(220)
        self.ver_list.currentRowChanged.connect(self.show_version)
        cl.addWidget(self.ver_list)
        self.ver_diff = g.label("", "dim", True)
        cl.addWidget(self.ver_diff)
        cl.addWidget(g.button("Restore this version", self.restore_version, "primary"))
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
                what = "first version"
            else:
                ch = [SETTINGS[k][3] for k, _a, _b in diff_settings(prev["settings"], e["settings"]) if k in SETTINGS]
                if prev["remap"] != e["remap"]:
                    ch.append("Remap")
                what = ", ".join(ch[:3]) + (f" +{len(ch) - 3}" if len(ch) > 3 else "") or "no change"
            self.ver_list.addItem(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(e['t']))}   "
                                  f"{e['char'] or 'Default'}   {what}")
        self.ver_list.blockSignals(False)
        self.ver_diff.setText("Select a version to see the differences.")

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
            txt.append("Button remap is different")
        self.ver_diff.setText("\n".join(txt) or "Same as your current settings.")

    def restore_version(self):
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
        c, cl = g.card("Backup")
        cl.addWidget(g.label("One file with every profile, setting, history and trainer result. Logs are not included.",
                             "dim", True))
        row = QHBoxLayout()
        row.addWidget(g.button("Save backup…", self.backup_save, "primary"))
        row.addWidget(g.button("Restore backup…", self.backup_restore))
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
        fn, _ = QFileDialog.getOpenFileName(self, "Restore backup", g.EXPORTS, "Backup (*.zip)")
        if not fn or QMessageBox.question(
                self, "Restore backup", "Replace your current profiles and settings with this backup?\n"
                "Your current ones are saved to the exports folder first.") != QMessageBox.Yes:
            return
        self.do_restore(fn)

    def do_restore(self, fn):
        self.save_profile()
        make_backup(g.DATA, os.path.join(g.EXPORTS, time.strftime("before_restore_%Y-%m-%d_%H-%M-%S.zip")))
        try:
            n = restore_backup(fn, g.DATA)
        except (OSError, ValueError, KeyError) as e:
            return self.add_log("warn", f"Restore failed: {e}")
        except Exception as e:  # noqa: BLE001  zipfile.BadZipFile and friends
            return self.add_log("warn", f"Restore failed, the file is damaged: {e}")
        self.cfg = self.load_appcfg()
        self.active_char = self.cfg.get("active_char")
        self.load_profile(silent=True)
        self.set_history = SettingsHistory(os.path.join(g.DATA, "settings_history.json"))
        self.history.reload()
        self.health.reload()
        self.sync_ui()
        self.sync_remap()
        self.sync_tourney()
        self.refresh_chars()
        self.refresh_versions()
        self.refresh_history_chart()
        self.add_log("ok", f"Backup restored ({n} files). Restart the app to load overlay and window options too.")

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
            with open(self.sess_path, "w", encoding="utf-8") as f:
                json.dump(self.sessions, f, indent=1)
            self.add_log("info", "Session finished: " + session_text(done))
            g.toast("Melee session finished", session_text(done))
            self.refresh_sessions()
            self.on_session_end(done)

    def on_session_end(self, _summary):
        self.trend_scan()
        if self.advice_run():
            self.add_log("info", "Snapback check has a suggestion: see Tuning.")

    def session_card(self):
        c, cl = g.card("Last sessions")
        self.sess_lbl = g.label("", wrap=True)
        cl.addWidget(self.sess_lbl)
        self.refresh_sessions()
        return c

    def refresh_sessions(self):
        self.sess_lbl.setText("\n".join(
            time.strftime("%Y-%m-%d %H:%M", time.localtime(s["start"])) + "   " + session_text(s)
            for s in self.sessions[:-4:-1]) or "A summary appears here after you close Dolphin.")
