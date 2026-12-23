"""Stick health over time, and snapback advice from the log. No Qt here."""
import json
import math
import re
import statistics

REST_FRAMES = 30          # half a second without moving = the stick is resting
SECTORS = 12


class StickHealth:
    """Watches the raw stick during normal use. Per day: how far from center it rests (median)
    and how far out it gets in its weakest direction."""

    def __init__(self, path):
        self.path = path
        self.reload()

    def reload(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                self.days = json.load(f)
        except (OSError, ValueError):
            self.days = {}
        self.clear()

    def clear(self):
        self.ref, self.still = None, 0
        self.rests = []
        self.reach = [0.0] * SECTORS
        self.dirty = False
        self._cur_day = None

    def update(self, x, y):
        mag = math.hypot(x, y)
        if self.ref is None or math.hypot(x - self.ref[0], y - self.ref[1]) > 0.02:
            self.ref, self.still = (x, y), 0
        else:
            self.still += 1
            if self.still == REST_FRAMES and mag < 0.25:
                self.rests.append(mag)
                self.dirty = True
        if mag > 0.5:
            i = int((math.degrees(math.atan2(y, x)) % 360) / (360 / SECTORS)) % SECTORS
            if mag > self.reach[i]:
                self.reach[i] = mag
                self.dirty = True

    def commit(self, day):
        """Merge what was seen since the last commit into today's entry."""
        if not self.dirty:
            return False
        d = self.days.setdefault(day, {"rests": [], "reach": [0.0] * SECTORS})
        d["rests"] = (d["rests"] + [round(r, 4) for r in self.rests])[-200:]
        d["reach"] = [round(max(a, b), 3) for a, b in zip(d["reach"], self.reach)]
        self.rests, self.reach, self.dirty = [], [0.0] * SECTORS, False
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.days, f)
        return True

    def day(self, day):
        """(drift or None, weakest reach or None)"""
        d = self.days.get(day)
        if not d:
            return None, None
        drift = statistics.median(d["rests"]) if len(d["rests"]) >= 5 else None
        reach = min(min(1.0, r) for r in d["reach"]) if all(d["reach"]) else None
        return drift, reach

    def series(self, days=30):
        out = {"Drift": [], "Reach": []}
        for day in sorted(self.days)[-days:]:
            drift, reach = self.day(day)
            if drift is not None:
                out["Drift"].append((day, min(100.0, drift * 100), 1))
            if reach is not None:
                out["Reach"].append((day, reach * 100, 1))
        return out

    def verdict(self, center_dz, reach_set):
        """(ok, text) for the most recent day with data."""
        for day in sorted(self.days, reverse=True):
            drift, reach = self.day(day)
            if drift is None and reach is None:
                continue
            bad = []
            if drift is not None and drift >= center_dz:
                bad.append(f"rests {drift:.3f} from center, outside your deadzone of {center_dz:.2f}")
            if reach is not None and reach < reach_set - 0.02:
                bad.append(f"only reaches {reach:.2f} in its weakest direction, but full reach is set to {reach_set:.2f}")
            parts = ([f"rests {drift:.3f} from center"] if drift is not None else []) + (
                [f"weakest reach {reach:.2f}"] if reach is not None else [])
            if bad:
                return False, f"{day}: the stick " + " and ".join(bad) + ". Run the calibration again."
            return True, f"{day}: healthy ({', '.join(parts)})."
        return True, "Not enough data yet. It is collected while you play."


# ---------------------------------------------------------------- snapback advice
LEAK = re.compile(r"\[leak\] .* on (\w+): peak ([+-][\d.]+), (\d+)ms after release, lasted (\d+)ms \(release took (\d+)ms\)")
FILTER_CHANGE = re.compile(
    r"\[change\] (?:Undo: .*)?(?:Snapback f|Rebound block|Intent threshold|Fast-release)"
    r"|\[change\] Hotkey: Snapback filter"
    r"|\[change\] (?:Settings restored|Imported profile|Controller preset)"
    r"|\[ok\] (?:Setup complete|Profile active:)"
    r"|\[info\] (?:Settings reset|Profile loaded)"
    r"|\[change\] Calibration applied"
)
REBOUND_MS = 15      # a real spring rebound is this short; longer ones are most likely your thumb


def recent_leaks(lines):
    """Main-stick leaks since the filter settings last changed."""
    out = []
    for ln in lines:
        if FILTER_CHANGE.search(ln):
            out = []
        m = LEAK.search(ln)
        if m and m[1] in ("lx", "ly"):
            out.append({"peak": abs(float(m[2])), "after": int(m[3]), "lasted": int(m[4]), "release": int(m[5])})
    return out


def advise(leaks, window_ms, intent, fast_ms):
    """(changes, text). Only short leaks are used: widening the filter for long ones would block real inputs."""
    real = [l for l in leaks if l["lasted"] <= REBOUND_MS]
    held = len(leaks) - len(real)
    tail = f" {held} longer one(s) look like real stick movement and are ignored." if held else ""
    if len(real) < 3:
        return {}, f"{len(real)} short rebound(s) got through since your last filter change: no change needed." + tail
    ch, why = {}, []
    end = max(l["after"] + l["lasted"] for l in real)
    if end > window_ms:
        ch["window_ms"] = float(min(200, math.ceil(end * 1.1)))
        why.append(f"rebounds last until {end} ms")
    top = max(l["peak"] for l in real)
    if top >= intent:
        ch["intent"] = min(0.9, math.ceil(top * 110) / 100)
        why.append(f"rebounds reach {top:.2f}")
    rel = max(l["release"] for l in real)
    if rel > fast_ms:
        ch["fast_ms"] = float(min(80, math.ceil(rel * 1.1)))
        why.append(f"slowest release took {rel} ms")
    ch = {k: v for k, v in ch.items() if v != {"window_ms": window_ms, "intent": intent, "fast_ms": fast_ms}[k]}
    if not ch:
        return {}, f"{len(real)} short rebounds got through, but your filter already covers their size and timing." + tail
    return ch, f"{len(real)} short rebounds got through: " + ", ".join(why) + "." + tail
