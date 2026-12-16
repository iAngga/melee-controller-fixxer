"""Minimal Slippi replay (.slp) reader + technique stats. No dependencies.

Format (Project Slippi SLP spec): UBJSON header "{U\\x03raw[$U#l" + u32 length, then a raw
event stream. Event 0x35 lists every command's payload size, so newer replays with extra
fields still parse. All numbers are big-endian.

Stats per player (followers like Nana skipped):
- Wavedash: KneeBend -> EscapeAir -> LandingFallSpecial. Angle from the stick on the
  airdodge's first frame. "Flat" = jumped and airdodged from jumpsquat but went airborne
  (stick Y was inside the deadzone).
- Waveland: EscapeAir -> LandingFallSpecial without jumpsquat just before.
- L-cancel: the post-frame L-cancel flag on aerial landing (1 = success, 2 = miss).
- Stick: share of frames in tilt zone vs smash zone (x axis).
"""
import math
import os
import struct
from collections import Counter

KNEE_BEND, ESCAPE_AIR, LANDING_SPECIAL = 24, 236, 43
AERIAL_LANDING = range(70, 75)          # LandingAirN/F/B/Hi/Lw
CHARS = ["Mario", "Fox", "Captain Falcon", "Donkey Kong", "Kirby", "Bowser", "Link", "Sheik", "Ness",
         "Peach", "Popo", "Nana", "Pikachu", "Samus", "Yoshi", "Jigglypuff", "Mewtwo", "Luigi", "Marth",
         "Zelda", "Young Link", "Dr. Mario", "Falco", "Pichu", "Mr. Game & Watch", "Ganondorf", "Roy"]
DZ = 0.2875


def read_events(path):
    with open(path, "rb") as f:
        data = f.read()
    i = data.find(b"raw[$U#l")
    if i < 0:
        raise ValueError("not a .slp file")
    start = i + 8
    length = struct.unpack(">I", data[start:start + 4])[0]
    raw = data[start + 4:start + 4 + length] if length else data[start + 4:]
    if not raw or raw[0] != 0x35:
        raise ValueError("missing event payload table")
    n = raw[1]
    sizes = {0x35: n}
    for j in range(2, 1 + n, 3):
        sizes[raw[j]] = struct.unpack(">H", raw[j + 1:j + 3])[0]
    pos = 0
    while pos < len(raw):
        cmd = raw[pos]
        size = sizes.get(cmd)
        if size is None:
            break
        yield cmd, raw[pos:pos + 1 + size]
        pos += 1 + size


class _P:
    def __init__(self):
        self.char = None
        self.prev_as = None
        self.knee_frame = -99
        self.ad_frame = None
        self.ad_from_knee = False
        self.ad_stick = (0.0, 0.0)
        self.stick = {}
        self.wd, self.wl, self.flat = [], 0, 0
        self.lc_ok = self.lc_miss = 0
        self.frames = self.tilt = self.smash = 0


def analyze(path):
    players = {}
    for cmd, p in read_events(path):
        if cmd == 0x37 and len(p) >= 0x21:
            frame, port, follower = struct.unpack(">iBB", p[1:7])
            if follower:
                continue
            jx, jy = struct.unpack(">ff", p[0x19:0x21])
            pl = players.setdefault(port, _P())
            pl.stick[frame] = (jx, jy)
            pl.frames += 1
            ax = abs(jx)
            if ax >= 0.8:
                pl.smash += 1
            elif ax >= DZ:
                pl.tilt += 1
        elif cmd == 0x38 and len(p) >= 0x0A:
            frame, port, follower = struct.unpack(">iBB", p[1:7])
            if follower:
                continue
            pl = players.setdefault(port, _P())
            char_id = p[7]
            state = struct.unpack(">H", p[8:10])[0]
            if pl.char is None and char_id < len(CHARS):
                pl.char = CHARS[char_id]
            airborne = p[0x2F] if len(p) > 0x2F else None
            lc = p[0x33] if len(p) > 0x33 else 0
            if state != pl.prev_as:
                if state == KNEE_BEND:
                    pl.knee_frame = frame
                elif state == ESCAPE_AIR:
                    pl.ad_frame = frame
                    pl.ad_from_knee = frame - pl.knee_frame <= 10
                    pl.ad_stick = pl.stick.get(frame, pl.stick.get(frame - 1, (0.0, 0.0)))
                elif state == LANDING_SPECIAL and pl.ad_frame is not None and pl.prev_as == ESCAPE_AIR:
                    if pl.ad_from_knee:
                        x, y = pl.ad_stick
                        pl.wd.append(math.degrees(math.atan2(-y, abs(x))) if x or y else 90.0)
                    else:
                        pl.wl += 1
                    pl.ad_frame = None
                if state in AERIAL_LANDING:
                    if lc == 1:
                        pl.lc_ok += 1
                    elif lc == 2:
                        pl.lc_miss += 1
                if pl.prev_as == ESCAPE_AIR and state != LANDING_SPECIAL and pl.ad_from_knee:
                    pl.ad_from_knee = False
            # airdodge from jumpsquat that stays airborne for 4+ frames = flat (missed) wavedash
            if (state == ESCAPE_AIR and pl.ad_from_knee and pl.ad_frame is not None
                    and frame - pl.ad_frame == 4 and airborne):
                pl.flat += 1
                pl.ad_from_knee = False
            pl.prev_as = state
    out = {}
    for port, pl in sorted(players.items()):
        out[port + 1] = summarize(pl)
    return out


def summarize(pl):
    wd = pl.wd
    buckets = Counter("max length (<21)" if a < 21 else "medium (21-40)" if a < 40 else "short (40+)" for a in wd)
    lc_total = pl.lc_ok + pl.lc_miss
    return {
        "character": pl.char or "?",
        "frames": pl.frames,
        "wavedashes": len(wd),
        "wavedash_avg_angle": sum(wd) / len(wd) if wd else None,
        "wavedash_buckets": dict(buckets),
        "flat_airdodges": pl.flat,
        "wavelands": pl.wl,
        "lcancel_ok": pl.lc_ok,
        "lcancel_total": lc_total,
        "lcancel_rate": 100.0 * pl.lc_ok / lc_total if lc_total else None,
        "tilt_share": 100.0 * pl.tilt / pl.frames if pl.frames else 0,
        "smash_share": 100.0 * pl.smash / pl.frames if pl.frames else 0,
    }


def recent_replays(folder, limit=30):
    files = []
    for root, _dirs, names in os.walk(folder):
        files += [os.path.join(root, n) for n in names if n.lower().endswith(".slp")]
    return sorted(files, key=os.path.getmtime, reverse=True)[:limit]


def default_folder():
    return os.path.join(os.path.expanduser("~"), "Documents", "Slippi")
