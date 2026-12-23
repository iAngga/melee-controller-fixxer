"""Launcher without a console window. Double-click this file, or use the Desktop / Start Menu shortcut."""
import os
import sys
import time

ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))


def _writable_base(root):
    """Use root/ when portable or writable; fall back to %APPDATA%\\Melee Tuner when installed in Program Files."""
    if os.path.exists(os.path.join(root, "portable.flag")):
        return root
    try:
        probe = os.path.join(root, "data")
        os.makedirs(probe, exist_ok=True)
        test_file = os.path.join(probe, ".write_test")
        with open(test_file, "w", encoding="utf-8") as f:
            f.write("")
        os.remove(test_file)
        return root
    except OSError:
        appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(appdata, "Melee Tuner")


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()       # release build: engine child processes start here
    if sys.argv[1:2] == ["--xinput-probe"]:
        from melee_tuner.gui_qt import Main
        exec(Main.PROBE)
        sys.exit(0)

sys.path.insert(0, ROOT)
BASE = _writable_base(ROOT)
os.makedirs(os.path.join(BASE, "data", "logs"), exist_ok=True)
# pythonw / --windowed has no console: redirect uncaught errors to crash.log
_err = open(os.path.join(BASE, "data", "logs", "crash.log"), "a", encoding="utf-8")
sys.stdout = sys.stderr = _err

PIPE = r"\\.\pipe\MeleeTuner.Activate"   # same name as gui_qt.ACTIVATE_PIPE


def activate_existing():
    """Ask the running instance to bring its window forward. True if it answered."""
    import ctypes
    ctypes.windll.user32.AllowSetForegroundWindow(-1)   # ASFW_ANY: let it take focus
    for _ in range(15):                                 # it may still be starting up
        try:
            with open(PIPE, "wb") as f:
                f.write(b"show\n")
            return True
        except OSError:
            time.sleep(0.2)
    return False


def single_instance():
    """Single instance guard: two instances would create two virtual controllers and shift XInput slots."""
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
    except ImportError:  # PySide6 not installed: fall back to tkinter UI
        from melee_tuner.gui import main
    main("--tray" in sys.argv)
