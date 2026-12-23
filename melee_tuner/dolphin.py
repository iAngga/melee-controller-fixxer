"""Write the tuner's ideal controller config into Slippi Dolphin's GCPadNew.ini.

Why these values: the tuner already does deadzone, gate shaping, reach and snapback
filtering, and outputs 1.0 = Melee's full 80 units. Dolphin maps 1.0 to 127 * radius/100,
and Melee reads (raw - 128) / 80. So radius 63 (80/127) makes the tuner's units equal
Melee's units, and Dolphin's own dead zone must be 0 to avoid processing twice.
"""
import ctypes
import json
import os
import shutil
import time
from ctypes import wintypes

APPDATA = os.environ.get("APPDATA", "")
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
CANDIDATES = [
    ("Slippi netplay", os.path.join(APPDATA, "Slippi Launcher", "netplay", "User", "Config", "GCPadNew.ini")),
    ("Slippi playback", os.path.join(APPDATA, "Slippi Launcher", "playback", "User", "Config", "GCPadNew.ini")),
    ("Dolphin (standalone)", os.path.join(APPDATA, "Dolphin Emulator", "Config", "GCPadNew.ini")),
]

IDEAL_RADIUS = round(80 / 127 * 100)   # 63
DOLPHIN_PROCS = ("Slippi Dolphin.exe", "Dolphin.exe")

# Standard Xbox -> GameCube layout. Remapping is done by the tuner, so Dolphin stays standard.
STANDARD_MAP = {
    "Buttons/A": "`Button A`", "Buttons/B": "`Button X`", "Buttons/X": "`Button Y`",
    "Buttons/Y": "`Button B`", "Buttons/Z": "`Shoulder R`", "Buttons/Start": "Start",
    "Main Stick/Up": "`Left Y+`", "Main Stick/Down": "`Left Y-`",
    "Main Stick/Left": "`Left X-`", "Main Stick/Right": "`Left X+`",
    "C-Stick/Up": "`Right Y+`", "C-Stick/Down": "`Right Y-`",
    "C-Stick/Left": "`Right X-`", "C-Stick/Right": "`Right X+`",
    "Triggers/L": "`Trigger L`", "Triggers/R": "`Trigger R`",
    "Triggers/L-Analog": "`Trigger L`", "Triggers/R-Analog": "`Trigger R`",
    "D-Pad/Up": "`Pad N`", "D-Pad/Down": "`Pad S`", "D-Pad/Left": "`Pad W`", "D-Pad/Right": "`Pad E`",
}


def find_config_in_dir(folder):
    """Locate GCPadNew.ini inside a user-chosen Slippi or Dolphin folder (or return its Config path)."""
    if not folder:
        return None
    if os.path.isfile(folder) and os.path.basename(folder).lower() == "gcpadnew.ini":
        return os.path.normpath(folder)
    if not os.path.isdir(folder):
        return None
    probes = [
        os.path.join(folder, "GCPadNew.ini"),
        os.path.join(folder, "Config", "GCPadNew.ini"),
        os.path.join(folder, "User", "Config", "GCPadNew.ini"),
        os.path.join(folder, "netplay", "User", "Config", "GCPadNew.ini"),
    ]
    for p in probes:
        if os.path.isfile(p):
            return os.path.normpath(p)
    # Portable Dolphin folder with User/Config present even before GCPadNew.ini is saved once
    for sub in (os.path.join(folder, "User", "Config"), os.path.join(folder, "Config")):
        if os.path.isdir(sub):
            return os.path.normpath(os.path.join(sub, "GCPadNew.ini"))
    return None


def _slippi_launcher_paths():
    """Read Slippi Launcher's Settings JSON for custom Dolphin paths if present."""
    settings_file = os.path.join(APPDATA, "Slippi Launcher", "Settings")
    out = []
    if not os.path.isfile(settings_file):
        return out
    try:
        with open(settings_file, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return out
    s = data.get("settings") if isinstance(data, dict) else None
    if not isinstance(s, dict):
        return out
    for key, label in (("netplayDolphinPath", "Slippi netplay (custom)"),
                       ("playbackDolphinPath", "Slippi playback (custom)")):
        p = s.get(key)
        if isinstance(p, str) and p:
            found = find_config_in_dir(p)
            if found:
                out.append((label, found))
    return out


def found_configs(custom_path=None):
    """Return discovered (label, path) Dolphin GCPadNew.ini entries without duplicates."""
    out = []
    seen = set()

    def add(name, path):
        if not path:
            return
        norm = os.path.normcase(os.path.abspath(path))
        if norm not in seen:
            seen.add(norm)
            out.append((name, path))

    if custom_path:
        cp = find_config_in_dir(custom_path)
        if cp:
            add("Custom Dolphin folder", cp)
    for name, p in CANDIDATES:
        if os.path.exists(p):
            add(name, p)
    for name, p in _slippi_launcher_paths():
        add(name, p)
    # Also check portable Documents/Dolphin Emulator
    docs_dol = os.path.join(os.path.expanduser("~"), "Documents", "Dolphin Emulator", "Config", "GCPadNew.ini")
    if os.path.exists(docs_dol):
        add("Dolphin (Documents)", docs_dol)
    return out


class _PE32(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                ("ppid", wintypes.DWORD), ("pri", ctypes.c_long), ("flags", wintypes.DWORD),
                ("exe", ctypes.c_wchar * 260)]


def dolphin_running():
    """Asks Windows directly (about 1 ms), so it can be polled while a game runs."""
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    for f in (k.Process32FirstW, k.Process32NextW):
        f.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PE32)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k.CreateToolhelp32Snapshot(2, 0)
    e = _PE32(dwSize=ctypes.sizeof(_PE32))
    names = {p.lower() for p in DOLPHIN_PROCS}
    try:
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.exe.lower() in names:
                return True
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return False


def _num(v):
    return f"{float(v):.15f}"


def ideal_values(vslot, radius=IDEAL_RADIUS, c_radius=IDEAL_RADIUS, trig_threshold=95,
                 walk_modifier=True, standard_map=True):
    vals = {"Device": f"XInput/{int(vslot)}/Gamepad",
            "Main Stick/Radius": _num(radius), "Main Stick/Dead Zone": _num(0),
            "C-Stick/Radius": _num(c_radius), "C-Stick/Dead Zone": _num(0),
            "Triggers/Threshold": _num(trig_threshold)}
    if standard_map:
        vals.update(STANDARD_MAP)
    vals["Main Stick/Modifier"] = "`Shoulder L`" if walk_modifier else ""
    vals["Main Stick/Modifier/Range"] = _num(50)
    return vals


def update_ini(text, section, values):
    """Set keys in one [section], keep every other line and section as it was."""
    lines = text.splitlines()
    out, in_sec, seen, done = [], False, set(), False

    def flush():
        for k, v in values.items():
            if k not in seen:
                out.append(f"{k} = {v}")

    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            if in_sec:
                flush()
                done = True
            in_sec = s[1:-1] == section
            out.append(line)
            continue
        if in_sec and "=" in line:
            k = line.split("=", 1)[0].strip()
            if k in values:
                out.append(f"{k} = {values[k]}")
                seen.add(k)
                continue
        out.append(line)
    if in_sec:
        flush()
        done = True
    if not done:
        out.append(f"[{section}]")
        flush()
    return "\n".join(out) + "\n"


def apply(path, port, values, backup_dir):
    os.makedirs(backup_dir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    text = ""
    backup = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        backup = os.path.join(backup_dir, f"GCPadNew_{time.strftime('%Y-%m-%d_%H-%M-%S')}.ini")
        shutil.copy2(path, backup)
    with open(path, "w", encoding="utf-8") as f:
        f.write(update_ini(text, f"GCPad{int(port)}", values))
    return backup


def restore(path, backup):
    shutil.copy2(backup, path)


def read_section(path, port):
    """Return dict of key -> value inside [GCPad{port}], or {} if missing."""
    if not path or not os.path.exists(path):
        return {}
    sec, target = None, f"GCPad{int(port)}"
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("[") and s.endswith("]"):
                sec = s[1:-1]
            elif sec == target and "=" in s:
                k, v = s.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def read_device(path, port):
    """Device string of [GCPad{port}] or None."""
    return read_section(path, port).get("Device")


def _fval(sec, key, default):
    try:
        return float(sec[key])
    except (KeyError, ValueError):
        return default


def port_status(path, port, vslot):
    """Return (code, current_device) where code is:
    ready / needs_tuning / mismatch / missing_config / no_virtual_pad.
    """
    if not path:
        return "missing_config", None
    sec = read_section(path, port)
    cur = sec.get("Device")
    if vslot < 0:
        return "no_virtual_pad", cur
    want = f"XInput/{int(vslot)}/Gamepad"
    if cur != want:
        return "mismatch", cur
    # Check that Dolphin is not left at default Radius 100 / non-zero Dead Zone (which overshoots the octagon)
    rad = _fval(sec, "Main Stick/Radius", 100.0)
    crad = _fval(sec, "C-Stick/Radius", 100.0)
    dz = _fval(sec, "Main Stick/Dead Zone", 0.0)
    cdz = _fval(sec, "C-Stick/Dead Zone", 0.0)
    if abs(rad - IDEAL_RADIUS) > 5.0 or abs(crad - IDEAL_RADIUS) > 5.0 or dz > 0.5 or cdz > 0.5:
        return "needs_tuning", f"Radius {rad:.0f}/{crad:.0f}, DZ {dz:.0f}/{cdz:.0f}"
    return "ready", cur


def sync_device(path, port, vslot, backup_dir):
    """Point the port at the virtual pad if it points elsewhere.
    Returns 'ok' (already right), 'updated', or 'dolphin_running'."""
    want = f"XInput/{int(vslot)}/Gamepad"
    if read_device(path, port) == want:
        return "ok"
    if dolphin_running():
        return "dolphin_running"
    apply(path, port, {"Device": want}, backup_dir)
    return "updated"
