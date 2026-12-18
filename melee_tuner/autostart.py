"""Start with Windows: a shortcut in the user's Startup folder (no admin, easy to undo)."""
import os
import subprocess
import sys

# a release build (PyInstaller) keeps data/ next to the exe
ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STARTUP = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs", "Startup")
LINK = os.path.join(STARTUP, "Melee Tuner.lnk")


def enabled():
    return os.path.exists(LINK)


def set_enabled(on):
    if not on:
        if os.path.exists(LINK):
            os.remove(LINK)
        return
    exe = os.path.join(ROOT, "bin", "MeleeTuner.exe")   # shows as "Melee Tuner" in Task Manager
    pyw = exe if os.path.exists(exe) else os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    target = os.path.join(ROOT, "Melee Tuner.pyw")
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:L);"
          "$s.TargetPath=$env:T;$s.Arguments='\"'+$env:A+'\" --tray';$s.WorkingDirectory=$env:W;$s.Save()")
    if getattr(sys, "frozen", False):          # release build: start the exe itself
        pyw, ps = sys.executable, ps.replace("'\"'+$env:A+'\" --tray'", "'--tray'")
    env = dict(os.environ, L=LINK, T=pyw, A=target, W=ROOT)
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, check=True,
                   creationflags=0x08000000)
