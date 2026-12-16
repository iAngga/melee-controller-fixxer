"""Write the tuner's ideal controller config into Slippi Dolphin's GCPadNew.ini.

Why these values: the tuner already does deadzone, gate shaping, reach and snapback
filtering, and outputs 1.0 = Melee's full 80 units. Dolphin maps 1.0 to 127 * radius/100,
and Melee reads (raw - 128) / 80. So radius 63 (80/127) makes the tuner's units equal
Melee's units, and Dolphin's own dead zone must be 0 to avoid processing twice.
"""
import os
import shutil
import subprocess
import time

APPDATA = os.environ.get("APPDATA", "")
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


def found_configs():
    return [(name, p) for name, p in CANDIDATES if os.path.exists(p)]


def dolphin_running():
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                             creationflags=0x08000000).stdout
    except OSError:
        return False
    return any(f'"{p}"' in out for p in DOLPHIN_PROCS)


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
    out, i, in_sec, seen, done = [], 0, False, set(), False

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


def read_device(path, port):
    """Device string of [GCPad{port}] or None."""
    if not os.path.exists(path):
        return None
    sec = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("[") and s.endswith("]"):
                sec = s[1:-1]
            elif sec == f"GCPad{int(port)}" and s.split("=", 1)[0].strip() == "Device":
                return s.split("=", 1)[1].strip()
    return None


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
