"""Main window parts tied to Slippi: replay trends, Replay Advisor, automatic profile, overlay options."""
import os
import threading
import time
from struct import error as struct_error

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QSlider, QVBoxLayout

from . import gui_qt as g, slp, theme as T
from .engine import SI
from .overlay import DEFAULT, ITEMS
from .remap_macro import to_gc


class GameMixin:
    def init_game(self):
        self.rep_stats = slp.ReplayStats(os.path.join(g.DATA, "replay_stats.json"))
        self.scan_thread = None
        self.scan_result = None
        self.code_thread = None
        self.code_result = None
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

    # ---------- Replay Advisor & Accidental Side-B Report ----------
    def replay_advisor_card(self):
        c, cl = g.card("Replay advisor & accidental side-B report",
                       "Translates your Slippi .slp replays into concrete notch, snapback, and drill fixes")
        self.adv_sideb_lbl = g.label("Scan or analyze replays to generate your Melee hardware report", "dim", True)
        cl.addWidget(self.adv_sideb_lbl)
        self.rep_adv_box = QVBoxLayout()
        self.rep_adv_box.setSpacing(8)
        cl.addLayout(self.rep_adv_box)
        self.update_replay_advisor()
        return c

    def _clear_layout(self, lay):
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def update_replay_advisor(self, agg=None):
        if not hasattr(self, "rep_adv_box"):
            return
        self._clear_layout(self.rep_adv_box)
        if agg is None:
            agg = self.rep_stats.aggregate_recent(30)
        games = int(agg.get("games", 0) or 0)
        if not games:
            self.adv_sideb_lbl.setText("No analyzed games yet — click Read new replays or Analyze last 10 above")
            return

        lasers = int(agg.get("lasers", 0) or 0)
        side_bs = int(agg.get("side_bs", 0) or 0)
        acc_sb = int(agg.get("accidental_side_bs", 0) or 0)
        sd_ok = int(agg.get("sd_ok", 0) or 0)
        sd_miss = int(agg.get("sd_miss", 0) or 0)
        wd = int(agg.get("wavedashes", 0) or 0)
        flat = int(agg.get("flat_airdodges", 0) or 0)

        parts = [f"Last {games} game{'s' * (games != 1)}"]
        if wd + flat:
            parts.append(f"Wavedash {wd} clean · {flat} flat")
        if sd_ok + sd_miss:
            parts.append(f"Shield drops {sd_ok} · spotdodges {sd_miss}")
        if lasers + side_bs:
            parts.append(f"Spacie B: {lasers} lasers · {side_bs} side Bs ({acc_sb} likely accidental)")
        self.adv_sideb_lbl.setText("   ·   ".join(parts))

        recs = slp.advise_replays(agg, self.S, tourney=self.tourney_on())
        if not recs:
            self.rep_adv_box.addWidget(g.label("Inputs look clean across these replays — no controller adjustments needed", "dim", True))
            return

        for rec in recs:
            tile = QFrame()
            tile.setObjectName("step_tile")
            tl = QVBoxLayout(tile)
            tl.setContentsMargins(12, 10, 12, 10)
            tl.setSpacing(6)
            top_row = QHBoxLayout()
            top_row.setSpacing(8)
            top_row.addWidget(g.label(rec["title"], "h2"), 1)
            if rec["changes"]:
                changes = dict(rec["changes"])
                title = rec["title"]
                top_row.addWidget(g.button("Apply fix", lambda _=False, ch=changes, t=title: self.apply_replay_fix(ch, t), "primary"))
            tl.addLayout(top_row)
            tl.addWidget(g.label(rec["detail"], "dim", True))
            self.rep_adv_box.addWidget(tile)

    def apply_replay_fix(self, changes, title):
        if not self.guard_unlocked("apply replay recommendations"):
            return
        self.push_undo()
        for k, v in changes.items():
            self.set(k, v)
        self.sync_ui()
        self.add_log("change", f"Replay advisor applied: {title}")
        self.update_replay_advisor()

    # ---------- weekly trend ----------
    def trend_card(self):
        c, cl = g.card("Weekly trend", "Cyan = L-cancels hit · Gold = wavedashes that landed instead of going flat")
        self.trend = g.HistoryChart({"L-cancel": T.OUT, "Wavedash": T.GOLD})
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
        if hasattr(self, "trend_lbl"):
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
        if not hasattr(self, "trend"):
            return
        s = self.rep_stats.weekly()
        self.trend.series = s
        self.trend.update()
        n = sum(1 for x in self.rep_stats.games.values() if x)
        last = [f"{k} {v[-1][1]:.0f}% ({v[-1][2]})" for k, v in s.items() if v]
        self.trend_lbl.setText(
            (f"{n} games indexed · Latest week: " + ", ".join(last)) if n
            else "Click Read new replays to index your Slippi folder"
        )
        self.update_replay_advisor()

    # ---------- automatic profile ----------
    def _discover_code_async(self):
        if self.code_thread and self.code_thread.is_alive():
            return
        folder = self.replay_dir()

        def work():
            try:
                code = slp.my_code(slp.recent_replays(folder, 40))
                self.code_result = code or ""
            except OSError:
                self.code_result = ""

        self.code_thread = threading.Thread(target=work, daemon=True)
        self.code_thread.start()

    def auto_tick(self):
        if self.scan_result is not None:
            (n, code), self.scan_result = self.scan_result, None
            if code and code != self.cfg.get("my_code"):
                self.cfg["my_code"] = code
                self.save_appcfg()
            self.trend_show()
            if isinstance(n, str) and hasattr(self, "trend_lbl"):
                self.trend_lbl.setText("Could not read replays: " + n)
        if self.code_result is not None:
            code, self.code_result = self.code_result, None
            if code:
                self.cfg["my_code"] = code
                self.save_appcfg()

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
            return
        self.auto_seen = f
        if not self.cfg.get("my_code"):
            self._discover_code_async()
        port = slp.my_port(start, self.cfg.get("my_code"))
        char = start[port]["char"] if port else None
        if not char or char == self.active_char:
            return
        if char in self.chars.names():
            self.activate_char(char)
            self.overlay.show_flash(f"Profile: {char}")
        else:
            self.add_log("info", f"Playing {char}, no saved {char} profile yet — keeping {self.active_char or 'current settings'}")

    def newest_replay(self, now):
        """Newest .slp written in the last 15 s."""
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
        c, cl = g.card("Overlay layout")
        grid = QGridLayout()
        grid.setSpacing(6)
        self.overlay_checks = {}
        for i, (k, t) in enumerate(ITEMS.items()):
            cb = g.WrapCheck(t)
            cb.setChecked(k in self.overlay.items())
            cb.clicked.connect(lambda on, k=k: self.overlay_item(k, on))
            grid.addWidget(cb, i // 2, i % 2)
            self.overlay_checks[k] = cb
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
