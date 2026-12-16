"""Main window parts tied to Slippi: replay trends, automatic profile, overlay options."""
import os
import threading
import time
from struct import error as struct_error

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSlider

from . import gui_qt as g, slp
from .engine import SI
from .overlay import DEFAULT, ITEMS
from .remap_macro import to_gc


class GameMixin:
    def init_game(self):
        self.rep_stats = slp.ReplayStats(os.path.join(g.DATA, "replay_stats.json"))
        self.scan_thread = None
        self.scan_result = None
        self.auto_next = 0.0
        self.auto_seen = None

    def replay_dir(self):
        d = self.cfg.get("replay_dir")
        return d if d and os.path.isdir(d) else slp.default_folder()

    def replay_auto(self):
        self.cfg.pop("replay_dir", None)
        self.save_appcfg()
        self.rep_folder.setText(slp.default_folder())
        self.replay_refresh()

    # ---------- weekly trend ----------
    def trend_card(self):
        c, cl = g.card("Your trend per week")
        self.trend = g.HistoryChart({"L-cancel": g.OUT, "Wavedash": g.GOLD})
        cl.addWidget(self.trend)
        self.trend_lbl = g.label("", "dim", True)
        cl.addWidget(self.trend_lbl)
        cl.addWidget(g.button("Read new replays", self.trend_scan, "primary"))
        self.trend_show()
        return c

    def trend_scan(self):
        if self.scan_thread and self.scan_thread.is_alive():
            return
        folder, stats, cfg_code = self.replay_dir(), self.rep_stats, self.cfg.get("my_code")
        self.trend_lbl.setText("Reading replays…")

        def work():
            try:
                files = slp.recent_replays(folder, 3000)
                code = slp.my_code(files[:40]) or cfg_code
                self.scan_result = (stats.scan(files, code), code)
            except Exception as e:  # noqa: BLE001
                self.scan_result = (str(e), cfg_code)

        self.scan_thread = threading.Thread(target=work, daemon=True)
        self.scan_thread.start()

    def trend_show(self):
        s = self.rep_stats.weekly()
        self.trend.series = s
        self.trend.update()
        n = sum(1 for x in self.rep_stats.games.values() if x)
        last = [f"{k} {v[-1][1]:.0f}% of {v[-1][2]}" for k, v in s.items() if v]
        self.trend_lbl.setText((f"{n} of your games read. Latest week: " + ", ".join(last) + ". ") * bool(n) +
                               "Blue = L-cancels hit. Yellow = wavedashes that landed instead of going flat into the air.")

    # ---------- automatic profile ----------
    def auto_tick(self):
        if self.scan_result is not None:
            (n, code), self.scan_result = self.scan_result, None
            if code and code != self.cfg.get("my_code"):
                self.cfg["my_code"] = code
                self.save_appcfg()
            self.trend_show()
            if isinstance(n, str):
                self.trend_lbl.setText("Could not read replays: " + n)
        now = time.time()
        if not self.playing or not self.cfg.get("auto_char", True) or now < self.auto_next:
            return
        self.auto_next = now + 1.5
        f = self.newest_replay(now)
        if not f or f == self.auto_seen:
            return
        try:
            start = slp.game_start(f)
        except (OSError, ValueError, KeyError, IndexError, struct_error):
            return                       # header not written yet: try again
        self.auto_seen = f
        if not self.cfg.get("my_code"):
            self.cfg["my_code"] = slp.my_code(slp.recent_replays(self.replay_dir(), 40))
        port = slp.my_port(start, self.cfg.get("my_code"))
        char = start[port]["char"] if port else None
        if not char or char == self.active_char:
            return
        if char in self.chars.names():
            self.activate_char(char)
            self.overlay.show_flash(f"Profile: {char}")
        else:
            self.add_log("info", f"Playing {char}, but there is no {char} profile yet. Keeping "
                                 f"{self.active_char or 'current settings'}.")

    def newest_replay(self, now):
        """Newest .slp written in the last 15 s. Looks only in the folder and its month folders."""
        root, best, bt = self.replay_dir(), None, now - 15
        try:
            dirs = [root] + [d.path for d in os.scandir(root) if d.is_dir() and now - d.stat().st_mtime < 86400]
            for d in dirs:
                for e in os.scandir(d):
                    if e.name.endswith(".slp"):
                        t = os.path.getmtime(e.path)
                        if t > bt:
                            best, bt = e.path, t
        except OSError:
            pass
        return best

    # ---------- overlay options ----------
    def overlay_card(self):
        c, cl = g.card("Overlay options")
        grid = QGridLayout()
        for i, (k, t) in enumerate(ITEMS.items()):
            cb = g.WrapCheck(t)
            cb.setChecked(k in self.overlay.items())
            cb.clicked.connect(lambda on, k=k: self.overlay_item(k, on))
            grid.addWidget(cb, i // 2, i % 2)
        cl.addLayout(grid)
        for key, text, lo, hi, d in (("overlay_scale", "Size", 60, 220, 100),
                                     ("overlay_opacity", "Background opacity", 0, 100, 85)):
            row = QHBoxLayout()
            row.addWidget(g.label(text))
            row.addStretch()
            val = g.label(f"{self.cfg.get(key, d)}%", "val")
            row.addWidget(val)
            cl.addLayout(row)
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            sl.setValue(self.cfg.get(key, d))
            sl.valueChanged.connect(lambda v, key=key, val=val: (
                self.cfg.__setitem__(key, v), val.setText(f"{v}%"), self.overlay.refit()))
            sl.sliderReleased.connect(self.save_appcfg)
            cl.addWidget(sl)
        return c

    def overlay_item(self, key, on):
        cur = set(self.cfg.get("overlay_items", DEFAULT))
        cur.add(key) if on else cur.discard(key)
        self.cfg["overlay_items"] = [k for k in ITEMS if k in cur]
        self.save_appcfg()
        self.overlay.refit()

    def overlay_feed(self):
        s = self.state
        self.overlay.log.update(s[SI["olx"]], s[SI["oly"]], s[SI["olt"]], s[SI["ort"]], to_gc(int(s[SI["obuttons"]])))
