"""Per-character profiles: saved settings snapshots + Melee jumpsquat data.

Switch while in game with the controller: hold Back/Select and tap D-pad left/right.
"""
import json
import os

# Melee jumpsquat frames (wavedash macro timing / reference).
JUMPSQUAT = {
    "Fox": 3, "Falco": 5, "Marth": 4, "Sheik": 3, "Jigglypuff": 5, "Peach": 5,
    "Captain Falcon": 4, "Ice Climbers": 3, "Pikachu": 3, "Samus": 3, "Dr. Mario": 4,
    "Yoshi": 5, "Luigi": 4, "Ganondorf": 6, "Mario": 4, "Young Link": 4, "Donkey Kong": 5,
    "Link": 6, "Mr. Game & Watch": 4, "Mewtwo": 5, "Roy": 5, "Zelda": 6, "Ness": 4,
    "Pichu": 3, "Bowser": 8, "Kirby": 3,
}
SPACIES = {"Fox", "Falco"}

COMBO_BACK = 0x0020
COMBO_LEFT, COMBO_RIGHT = 0x0004, 0x0008


def starter_overrides(name):
    """Sensible starting point when a character profile is created."""
    o = {"jumpsquat": JUMPSQUAT.get(name, 4)}
    if name not in SPACIES:
        o["laser_on"] = 0
    if name in SPACIES:
        o.update(notch_on=1, notch_diag=1, notch_ff=1, notch_ffs=1, notch_wd=1, notch_sd=1)
    elif name in ("Marth", "Sheik", "Captain Falcon", "Peach", "Jigglypuff"):
        o.update(notch_on=1, notch_diag=1, notch_wd=1, notch_sd=1, notch_ff=0, notch_ffs=0)
    return o


class CharacterStore:
    def __init__(self, folder):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)

    def _path(self, name):
        safe = "".join(c for c in name if c.isalnum() or c in " .&-_").strip()
        return os.path.join(self.folder, safe + ".json")

    def names(self):
        return sorted(os.path.splitext(f)[0] for f in os.listdir(self.folder) if f.endswith(".json"))

    def save(self, name, settings: dict, remap: list):
        with open(self._path(name), "w", encoding="utf-8") as f:
            json.dump({"settings": settings, "remap": list(remap)}, f, indent=2)

    def load(self, name):
        with open(self._path(name), encoding="utf-8") as f:
            return json.load(f)

    def delete(self, name):
        p = self._path(name)
        if os.path.exists(p):
            os.remove(p)

    def neighbor(self, current, step):
        n = self.names()
        if not n:
            return None
        if current not in n:
            return n[0]
        return n[(n.index(current) + step) % len(n)]


HOTKEYS = {0x1000: "A", 0x2000: "B", 0x4000: "X", 0x8000: "Y", 0x0010: "START",
           0x0001: "UP", 0x0002: "DOWN"}
# what each Back + button does unless the user changes it
DEFAULT_ACTIONS = {"A": "filter", "B": "notch_next", "X": "undo", "Y": "notch", "START": "overlay",
                   "UP": "laser", "DOWN": "none"}


class ComboWatcher:
    """Back/Select held + a fresh press. update() returns -1/+1 for D-pad left/right (profile
    switch, kept for compatibility); last_hotkey holds the other button name, if any."""

    def __init__(self):
        self.prev = 0
        self.last_hotkey = None

    def update(self, buttons):
        b = int(buttons)
        fresh = b & ~self.prev
        self.prev = b
        self.last_hotkey = None
        if not b & COMBO_BACK:
            return 0
        if fresh & COMBO_LEFT:
            return -1
        if fresh & COMBO_RIGHT:
            return 1
        for bit, name in HOTKEYS.items():
            if fresh & bit:
                self.last_hotkey = name
                break
        return 0
