"""Safe headless GUI smoke test for Melee Tuner (strictly isolated to a temp directory)."""
import os
import sys
import tempfile
import unittest

if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class GuiSmokeTests(unittest.TestCase):
    def test_main_window_boot_lock_tourney_and_readiness(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from melee_tuner import dolphin, driver, gui_qt as g, slp, theme as T
        from melee_tuner.engine import SI

        with tempfile.TemporaryDirectory(prefix="melee_gui_smoke_") as td:
            saved = (g.DATA, g.LOGDIR, g.EXPORTS, g.PROFILE, g.APPCFG, g.LOGFILE, g.ACTIVATE_PIPE)
            orig_found = dolphin.found_configs
            orig_running = dolphin.dolphin_running
            orig_start = g.Main.start_engine
            orig_vigem = driver.vigem_installed
            orig_rep = slp.default_folder
            try:
                g.DATA = os.path.join(td, "data")
                g.LOGDIR = os.path.join(g.DATA, "logs")
                g.EXPORTS = os.path.join(td, "exports")
                g.PROFILE = os.path.join(g.DATA, "profile.json")
                g.APPCFG = os.path.join(g.DATA, "app.json")
                g.LOGFILE = os.path.join(g.LOGDIR, "tuner.log")
                g.ACTIVATE_PIPE = f"MeleeTuner.Smoke.{os.getpid()}"
                for d in (g.DATA, g.LOGDIR, g.EXPORTS):
                    os.makedirs(d, exist_ok=True)
                with open(g.APPCFG, "w", encoding="utf-8") as f:
                    f.write('{"wizard_done": true, "sound_cues": false}')

                dolphin.found_configs = lambda custom_path=None: []
                dolphin.dolphin_running = lambda: False
                g.Main.start_engine = lambda self: None
                driver.vigem_installed = lambda: False
                slp.default_folder = lambda: os.path.join(td, "replays")

                app = QApplication.instance() or QApplication(["smoke"])
                app.setStyleSheet(T.QSS)
                win = g.Main(start_hidden=True)
                win.ui_timer.stop()
                win.fast_timer.stop()
                win.hist_timer.stop()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.showNormal()
                app.processEvents()

                # Verify Preview mode without ViGEmBus does not crash and shows setup checklist
                win.state[SI["running"]] = 1
                win.state[SI["connected"]] = 1
                win.state[SI["vigem_ok"]] = 0
                win.state[SI["vslot"]] = -1
                win.update_home()
                self.assertTrue(win.ready_body.isVisible())
                self.assertTrue(win.rd_drv_btn.isVisible())

                # Verify Settings Lock blocks mutations
                before = win.S("window_ms")
                win.set_locked(True, quiet=True)
                self.assertTrue(win.locked())
                win.set("window_ms", 150)
                self.assertEqual(win.S("window_ms"), before)
                win.set_locked(False, quiet=True)

                # Verify Tournament mode strictly blocks enabling laser_on and macro_on
                win.set_tourney(True, quiet=True)
                win.on_toggle("laser_on", True)
                win.on_toggle("macro_on", True)
                self.assertEqual(win.S("laser_on"), 0.0)
                self.assertEqual(win.S("macro_on"), 0.0)
                win.set_tourney(False, quiet=True)

                # Verify settings_gen increments on change
                g0 = win.settings_gen.value
                win.set("window_ms", 120)
                self.assertGreater(win.settings_gen.value, g0)

                win.tray.hide()
                win.close()
            finally:
                (g.DATA, g.LOGDIR, g.EXPORTS, g.PROFILE, g.APPCFG, g.LOGFILE, g.ACTIVATE_PIPE) = saved
                dolphin.found_configs = orig_found
                dolphin.dolphin_running = orig_running
                g.Main.start_engine = orig_start
                driver.vigem_installed = orig_vigem
                slp.default_folder = orig_rep


if __name__ == "__main__":
    unittest.main()
