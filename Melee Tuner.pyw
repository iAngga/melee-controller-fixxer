"""Launcher tanpa jendela terminal. Double-click file ini, atau pakai shortcut Desktop."""
import os
import sys
import time

ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()       # release build: engine child processes start here
    if sys.argv[1:2] == ["--xinput-probe"]:
        from melee_tuner.gui_qt import Main
        exec(Main.PROBE)
        sys.exit(0)
sys.path.insert(0, ROOT)
os.makedirs(os.path.join(ROOT, "data", "logs"), exist_ok=True)
# pythonw tidak punya konsol: arahkan error ke file supaya tidak hilang
_err = open(os.path.join(ROOT, "data", "logs", "crash.log"), "a", encoding="utf-8")
sys.stdout = sys.stderr = _err

PIPE = r"\\.\pipe\MeleeTuner.Activate"   # same name as gui_qt.ACTIVATE_PIPE


def activate_existing():
    """Ask the running instance to bring its window forward. True if it answered."""
    import ctypes
    ctypes.windll.user32.AllowSetForegroundWindow(-1)   # ASFW_ANY: let it take focus
    for _ in range(15):                                   # it may still be starting up
        try:
            with open(PIPE, "wb") as f:
                f.write(b"show\n")
            return True
        except OSError:
            time.sleep(0.2)
    return False


def single_instance():
    """Satu aplikasi saja: dua instance = dua controller virtual dan slot XInput bergeser."""
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW(None, False, "MeleeControllerTuner.SingleInstance")
    if k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        if not activate_existing():
            ctypes.windll.user32.MessageBoxW(
                None, "Melee Tuner is already running, but its window did not respond.\n"
                      "End \"Melee Tuner\" in Task Manager and open it again.", "Melee Tuner", 0x30)
        sys.exit(0)


if __name__ == "__main__":
    single_instance()
    try:
        from melee_tuner.gui_qt import main
    except ImportError:  # PySide6 not installed: fall back to the tkinter UI
        from melee_tuner.gui import main
    main("--tray" in sys.argv)
