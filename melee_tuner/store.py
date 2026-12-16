"""Things kept on disk besides the profiles: settings history, one-file backup, play sessions."""
import json
import os
import shutil
import time
import zipfile

SKIP_IN_BACKUP = ("logs", "backups")     # log file and Dolphin .ini copies are not settings


class SettingsHistory:
    """data/settings_history.json: newest last. Changes within `merge_s` become one entry."""

    def __init__(self, path, limit=200, merge_s=90):
        self.path, self.limit, self.merge_s = path, limit, merge_s
        try:
            with open(path, encoding="utf-8") as f:
                self.items = json.load(f)
        except (OSError, ValueError):
            self.items = []

    def add(self, settings, remap, char, now=None, force=False):
        now = now or time.time()
        e = {"t": now, "char": char or "", "settings": dict(settings), "remap": list(remap)}
        last = self.items[-1] if self.items else None
        if last and last["settings"] == e["settings"] and last["remap"] == e["remap"] and last["char"] == e["char"]:
            return False
        if last and not force and not last.get("keep") and last["char"] == e["char"] \
                and len(self.items) > 1 and now - last["t"] < self.merge_s:
            self.items[-1] = e
        else:
            self.items.append(e)
        if force:
            e["keep"] = True
        del self.items[:-self.limit]
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.items, f)
        return True


def diff_settings(old, new):
    """[(key, old value, new value)] for keys that differ (missing keys are skipped)."""
    return [(k, old[k], new[k]) for k in new if k in old and abs(old[k] - new[k]) > 1e-9]


def make_backup(data_dir, dest):
    n = 0
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("melee-tuner-backup.txt", time.strftime("%Y-%m-%d %H:%M:%S"))
        for root, dirs, files in os.walk(data_dir):
            if os.path.samefile(root, data_dir):
                dirs[:] = [d for d in dirs if d not in SKIP_IN_BACKUP]
            for name in files:
                p = os.path.join(root, name)
                if name.endswith(".json") and not os.path.samefile(os.path.dirname(dest) or ".", root):
                    z.write(p, os.path.relpath(p, data_dir))
                    n += 1
    return n


def restore_backup(src, data_dir):
    """Only .json files in data/ or data/characters/ are accepted, so a foreign zip cannot write elsewhere."""
    with zipfile.ZipFile(src) as z:
        names = z.namelist()
        if "melee-tuner-backup.txt" not in names:
            raise ValueError("not a Melee Tuner backup")
        ok = []
        for n in names:
            parts = n.split("/")
            if n.endswith(".json") and ".." not in parts and ":" not in n and "\\" not in n and (
                    len(parts) == 1 or (len(parts) == 2 and parts[0] == "characters")):
                json.loads(z.read(n).decode("utf-8"))      # refuse a damaged file before touching anything
                ok.append(n)
        for n in ok:
            dest = os.path.join(data_dir, *n.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with z.open(n) as a, open(dest, "wb") as b:
                shutil.copyfileobj(a, b)
    return len(ok)


class SessionTracker:
    """Adds up engine counters while Dolphin runs. Counters restart at 0 with the engine."""
    KEYS = ("blocked", "leaks", "lasers")

    def __init__(self):
        self.start = None
        self.tot = {}
        self.prev = {}

    def update(self, playing, counters, now=None):
        """Returns a summary dict once, when play ends."""
        now = now or time.time()
        if playing:
            if self.start is None:
                self.start, self.tot, self.prev = now, dict.fromkeys(self.KEYS, 0), dict(counters)
            for k in self.KEYS:
                d = counters[k] - self.prev[k]
                self.tot[k] += d if d >= 0 else counters[k]
                self.prev[k] = counters[k]
            return None
        if self.start is None:
            return None
        out = dict(self.tot, start=self.start, minutes=(now - self.start) / 60)
        self.start = None
        return out if out["minutes"] >= 1 else None


def session_text(s):
    n = s["blocked"] + s["leaks"]
    t = f"{s['minutes']:.0f} min · {int(s['blocked'])} snapbacks blocked, {int(s['leaks'])} leaked"
    if n:
        t += f" ({100 * s['leaks'] / n:.1f}%)"
    if s.get("lasers"):
        t += f" · {int(s['lasers'])} side Bs turned into lasers"
    return t
