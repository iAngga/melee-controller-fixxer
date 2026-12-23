"""Safe offscreen screenshot capture for Melee Tuner UI visual verification (Unslop QA).

Strictly adheres to CLAUDE.md safety rules:
- Redirects DATA / LOGDIR / EXPORTS / PROFILE / APPCFG / LOGFILE to a temp directory.
- Stubs dolphin.found_configs, dolphin.dolphin_running, and Main.start_engine.
- Uses an isolated ACTIVATE_PIPE name so a running instance is never disturbed.
- Populates realistic plausible Melee telemetry (Falco, wavedash/shield-drop data, live stick trace)
  to inspect real rendered surfaces across every page.
"""
import argparse
import math
import os
import sys
import tempfile
import time

# Use native Windows platform (with WA_DontShowOnScreen) so real Segoe UI & Cascadia Mono fonts render!
if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def capture_all(out_dir, width=1400, height=860):
    os.makedirs(out_dir, exist_ok=True)

    from PySide6.QtWidgets import QApplication
    from melee_tuner import dolphin, driver, gui_qt as g, slp, theme as T
    from melee_tuner.engine import HIST, SI

    with tempfile.TemporaryDirectory(prefix="melee_tuner_shots_") as td:
        # Patch all user-data paths to isolated temp directory
        g.DATA = os.path.join(td, "data")
        g.LOGDIR = os.path.join(g.DATA, "logs")
        g.EXPORTS = os.path.join(td, "exports")
        g.PROFILE = os.path.join(g.DATA, "profile.json")
        g.APPCFG = os.path.join(g.DATA, "app.json")
        g.LOGFILE = os.path.join(g.LOGDIR, "tuner.log")
        g.ACTIVATE_PIPE = f"MeleeTuner.QA.{os.getpid()}"
        for d in (g.DATA, g.LOGDIR, g.EXPORTS):
            os.makedirs(d, exist_ok=True)

        # Fake isolated Dolphin config & replay folder inside temp dir (never exposes real user paths)
        fake_ini = os.path.join(td, "GCPadNew.ini")
        dolphin.apply(fake_ini, 1, dolphin.ideal_values(1), os.path.join(g.DATA, "backups"))
        fake_replays = os.path.join(td, "SlippiReplays")
        os.makedirs(fake_replays, exist_ok=True)
        for nm in ("Game_20261223T141022.slp", "Game_20261223T141608.slp", "Game_20261223T142341.slp"):
            with open(os.path.join(fake_replays, nm), "wb") as rf:
                rf.write(b"")

        orig_found = dolphin.found_configs
        orig_running = dolphin.dolphin_running
        orig_start = g.Main.start_engine
        orig_vigem = driver.vigem_installed
        orig_rep_dir = slp.default_folder

        dolphin.found_configs = lambda custom_path=None: [("Slippi netplay", fake_ini)]
        dolphin.dolphin_running = lambda: False
        g.Main.start_engine = lambda self: None
        slp.default_folder = lambda: fake_replays

        try:
            app = QApplication.instance() or QApplication(["qa"])
            app.setStyleSheet(T.QSS)

            # Seed realistic pre-wizard config so wizard modal doesn't auto-pop
            with open(g.APPCFG, "w", encoding="utf-8") as f:
                f.write('{"wizard_done": true, "mode": "beginner", "active_char": "Falco"}')

            driver.vigem_installed = lambda: True
            win = g.Main(start_hidden=True)
            win.ui_timer.stop()
            win.fast_timer.stop()
            win.hist_timer.stop()
            win.resize(width, height)

            # Populate realistic Melee telemetry (Falco, live stick angled at wavedash notch, clean 2s wave)
            s = win.state
            s[SI["running"]] = 1
            s[SI["connected"]] = 1
            s[SI["vigem_ok"]] = 1
            s[SI["slot"]] = 0
            s[SI["vslot"]] = 1
            s[SI["bat_type"]] = 1
            s[SI["in_hz"]] = 500
            s[SI["loop_hz"]] = 1660
            s[SI["blocked"]] = 42
            s[SI["leaks"]] = 1
            s[SI["rlx"]], s[SI["rly"]] = 0.86, -0.34
            s[SI["olx"]], s[SI["oly"]] = 0.89, -0.3125
            s[SI["rrx"]], s[SI["rry"]] = 0.0, 0.0
            s[SI["orx"]], s[SI["ory"]] = 0.0, 0.0
            s[SI["rlt"]], s[SI["olt"]] = 0.42, 0.48
            s[SI["rrt"]], s[SI["ort"]] = 0.0, 0.0
            s[SI["obuttons"]] = 0x1000  # A pressed
            s[SI["lat_proc"]] = 28
            s[SI["lat_vig"]] = 610
            s[SI["lat_vig_max"]] = 980
            s[SI["ctl_int"]] = 2.00
            s[SI["ctl_int_min"]] = 1.98
            win.detected_pads = [{"vid": 0x2DC8, "pid": 0x310A, "name": "8BitDo Ultimate 2C", "preset": "8BitDo Ultimate 2C"}]

            # Create plausible 2-second waveform with a snapback release blocked in the middle
            for i in range(HIST):
                t = i / 1000.0
                if 0.6 <= t < 0.78:
                    raw_x = 0.95
                    out_x = 0.95
                elif 0.78 <= t < 0.85:
                    # Spring rebound to -0.58 blocked to 0.00!
                    raw_x = -0.58 * math.sin((t - 0.78) / 0.07 * math.pi)
                    out_x = 0.0
                elif 1.35 <= t < 1.55:
                    raw_x = -0.88
                    out_x = -0.88
                else:
                    raw_x = out_x = 0.0
                raw_y = -0.34 if 1.65 <= t < 1.95 else 0.0
                out_y = -0.3125 if 1.65 <= t < 1.95 else 0.0
                b = i * 4
                win.hist[b], win.hist[b + 1] = raw_x, out_x
                win.hist[b + 2], win.hist[b + 3] = raw_y, out_y
            win.hidx.value = 0

            # Seed sample profiles & sessions & trainer counts
            win.set("notch_on", 1, force=True)
            win.set("notch_wd", 1, force=True)
            win.set("notch_sd", 0, force=True)
            win.set("snap_deg", 4, force=True)
            win.set("csnap_deg", 4, force=True)
            win.sync_ui()
            win.chars.save("Falco", win.settings_dict(), list(win.remap))
            win.chars.save("Fox", win.settings_dict(), list(win.remap))
            win.chars.save("Marth", win.settings_dict(), list(win.remap))
            win.active_char = "Falco"
            win.refresh_chars()
            win.sessions = [
                {"start": time.time() - 7200, "minutes": 18, "blocked": 124, "leaks": 2, "lasers": 0},
                {"start": time.time() - 3600, "minutes": 14, "blocked": 88, "leaks": 0, "lasers": 0},
            ]
            win.refresh_sessions()
            win.add_log("ok", "Virtual controller active on XInput/1 (8BitDo Ultimate 2C)")
            win.add_log("change", "Auto sync: Dolphin Port 1 → XInput/1")
            win.trainer.set_active(True)
            for _ in range(12):
                win.trainer.drills["Wavedash"].record(True, "16.8 deg (max length)")
            win.trainer.drills["Wavedash"].record(False, "12.0 deg: Y 19u inside deadzone")
            for _ in range(9):
                win.trainer.drills["Shield drop"].record(True, "Y -54u in window")
            for _ in range(14):
                win.trainer.drills["L-cancel"].record(True, "light 35%, 10f after aerial (tech-safe)")
            for _ in range(6):
                win.trainer.drills["Ledgedash"].record(True, "drop→jump 2f · jump→AD 4f · 17.2°")

            # Fake engine process alive check for status display
            class _Alive:
                def is_alive(self):
                    return True
                def join(self, *_a):
                    pass
            from PySide6.QtCore import Qt
            win.proc = _Alive()
            win.setAttribute(Qt.WA_DontShowOnScreen, True)
            win.showNormal()
            win.resize(width, height)
            app.processEvents()
            win._reflow_grids()
            app.processEvents()

            def snap(filename):
                win.tick()
                win.update_home()
                win.update_trainer_ui()
                win.pad.update()
                win.graph.update()
                app.processEvents()
                path = os.path.join(out_dir, filename)
                win.grab().save(path)
                print("Saved", path)

            # 1. Home (All Ready)
            win.goto("Home")
            snap("0_home.png")

            # 2. Home (Clean PC — ViGEmBus Missing -> Live Preview + 1-Click Installer)
            s[SI["vigem_ok"]] = 0
            s[SI["vslot"]] = -1
            win._vigem_cached = False
            driver.vigem_installed = lambda: False
            win.add_log("preview", "Virtual controller driver (ViGEmBus) is not installed. Running in Live Preview mode.")
            snap("0b_home_no_driver_preview.png")

            # Restore ready state for remaining pages
            s[SI["vigem_ok"]] = 1
            s[SI["vslot"]] = 1
            win._vigem_cached = True
            driver.vigem_installed = lambda: True
            win.banner.hide()
            win.banner_wrap.hide()

            # 3. Setup -> Controller & Driver
            win.goto("Setup")
            win.setup_tabs.setCurrentIndex(0)
            win.refresh_hardware_info()
            snap("1_setup_hardware.png")

            # 4. Tuning (Simple mode)
            win.goto("Tuning")
            win.set_mode("beginner", save=False)
            snap("2_tuning.png")

            # 5. Tuning (Pro mode)
            win.set_mode("advanced", save=False)
            snap("2b_tuning_pro.png")
            win.set_mode("beginner", save=False)

            # 6. Profiles
            win.goto("Profiles")
            win.profiles_tabs.setCurrentIndex(0)
            snap("3_profiles.png")

            # 7. Practice -> Trainer (with Daily Targets + L-cancel + Ledgedash)
            win.goto("Practice")
            win.practice_tabs.setCurrentIndex(0)
            snap("4_practice.png")

            # 8. Practice -> Replays (with Replay Advisor)
            win.practice_tabs.setCurrentIndex(1)
            win.update_replay_advisor({
                "games": 14, "wavedashes": 48, "flat_airdodges": 11, "wavedash_avg_angle": 24.2,
                "sd_ok": 12, "sd_miss": 6, "lasers": 64, "side_bs": 14, "accidental_side_bs": 4,
                "lcancel_ok": 52, "lcancel_total": 74,
            })
            # Scroll replays view down slightly so the Replay Advisor card is framed in full
            sa_rep = win.practice_tabs.widget(1)
            app.processEvents()
            sa_rep.verticalScrollBar().setValue(220)
            snap("4b_replays_advisor.png")

            # 9. System
            win.goto("System")
            snap("5_system.png")

            win.proc = None
            win.tray.hide()
            win.close()
        finally:
            dolphin.found_configs = orig_found
            dolphin.dolphin_running = orig_running
            g.Main.start_engine = orig_start
            driver.vigem_installed = orig_vigem
            slp.default_folder = orig_rep_dir


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "screenshots"))
    args = ap.parse_args()
    capture_all(args.out)
