"""Minimal Slippi replay (.slp) reader, technique stats, and Replay Advisor. No dependencies.

Format (Project Slippi SLP spec): UBJSON header "{U\\x03raw[$U#l" + u32 length, then a raw
event stream. Event 0x35 lists every command's payload size, so newer replays with extra
fields still parse. All numbers are big-endian.

Verified Melee sources (doldecomp / Project Slippi / SmashWiki):
- Wavedash: KneeBend (24) -> EscapeAir (236) -> LandingFallSpecial (43). Angle from the stick on
  the airdodge's first frame. "Flat" = jumped and airdodged from jumpsquat but stayed airborne.
- Waveland: EscapeAir (236) -> LandingFallSpecial (43) without jumpsquat just before.
- L-cancel: post-frame L-cancel flag on aerial landing (70..74; 1 = success, 2 = miss).
- Shield drop vs spotdodge: GuardOn/Guard (178/179) -> Pass (244) vs EscapeN (233) with Y <= -0.55.
- Fox & Falco specials (char_id 1 & 22, ftFx_SpecialN / ftFx_SpecialS):
  - 341 (SpecialNStart) / 344 (SpecialAirNStart): Blaster / laser
  - 347 (SpecialSStart) / 350 (SpecialAirSStart): Illusion / Phantasm (side B)
  - Side B threshold in ftCo_SpecialAir.c is |x| >= 0.6. An accidental side B typically occurs
    when |x| crosses 0.6 briefly (<= 6 frames / 100 ms) or snaps across neutral right before B.
"""
import json
import math
import os
import struct
from collections import Counter

KNEE_BEND, ESCAPE_AIR, LANDING_SPECIAL = 24, 236, 43
GUARD_ON, GUARD, ESCAPE_N, PASS = 178, 179, 233, 244
AERIAL_LANDING = range(70, 75)          # LandingAirN/F/B/Hi/Lw
SPACIE_IDS = (1, 22)                    # internal IDs: Fox (1), Falco (22)
SPACIE_LASER_STARTS = (341, 344)        # SpecialNStart, SpecialAirNStart
SPACIE_SIDEB_STARTS = (347, 350)        # SpecialSStart, SpecialAirSStart

CHARS = ["Mario", "Fox", "Captain Falcon", "Donkey Kong", "Kirby", "Bowser", "Link", "Sheik", "Ness",
         "Peach", "Popo", "Nana", "Pikachu", "Samus", "Yoshi", "Jigglypuff", "Mewtwo", "Luigi", "Marth",
         "Zelda", "Young Link", "Dr. Mario", "Falco", "Pichu", "Mr. Game & Watch", "Ganondorf", "Roy"]
DZ = 0.2875
SIDE_B_THRESH = 0.6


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
        self.char_id = None
        self.prev_as = None
        self.knee_frame = -99
        self.ad_frame = None
        self.ad_from_knee = False
        self.ad_stick = (0.0, 0.0)
        self.stick = {}
        self.wd, self.wl, self.flat = [], 0, 0
        self.lc_ok = self.lc_miss = 0
        self.sd_ok = self.sd_miss = 0
        self.lasers = self.side_bs = self.accidental_side_bs = 0
        self.side_b_hold_frames = []
        self.frames = self.tilt = self.smash = 0


def _side_b_was_accidental(stick_map, frame):
    """Inspect up to 18 frames before a Fox/Falco Side-B entry.
    Returns (is_accidental, hold_frames_past_0_6).
    """
    jx, _jy = stick_map.get(frame, stick_map.get(frame - 1, (0.0, 0.0)))
    side = 1 if jx >= 0 else -1
    hold = 0
    for f in range(frame, frame - 18, -1):
        sx = stick_map.get(f, (0.0, 0.0))[0]
        if sx * side >= SIDE_B_THRESH:
            hold += 1
        else:
            break
    # Check if stick crossed from the opposite side within 8 frames (snapback / quick pivot laser)
    flipped = False
    for f in range(frame - 1, frame - 10, -1):
        sx = stick_map.get(f, (0.0, 0.0))[0]
        if sx * side <= -DZ:
            flipped = True
            break
    # Brief horizontal push (<= 6 frames / 100 ms) or opposite-side flip right before B looks accidental
    accidental = (hold <= 6) or (flipped and hold <= 10)
    return accidental, hold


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
                pl.char_id = char_id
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
                # Shield drop vs spotdodge from shield
                if pl.prev_as in (GUARD_ON, GUARD):
                    if state == PASS:
                        pl.sd_ok += 1
                    elif state == ESCAPE_N:
                        _sx, sy = pl.stick.get(frame, pl.stick.get(frame - 1, (0.0, 0.0)))
                        if sy <= -0.55:
                            pl.sd_miss += 1
                # Spacie laser vs accidental Side-B tracking
                if char_id in SPACIE_IDS:
                    if state in SPACIE_LASER_STARTS:
                        pl.lasers += 1
                    elif state in SPACIE_SIDEB_STARTS:
                        pl.side_bs += 1
                        acc, hold = _side_b_was_accidental(pl.stick, frame)
                        if acc:
                            pl.accidental_side_bs += 1
                            pl.side_b_hold_frames.append(hold)
                if pl.prev_as == ESCAPE_AIR and state != LANDING_SPECIAL and pl.ad_from_knee:
                    pl.ad_from_knee = False
            # Airdodge from jumpsquat that stays airborne for 4+ frames = flat (missed) wavedash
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
    avg_sb_ms = (sum(pl.side_b_hold_frames) / len(pl.side_b_hold_frames) * (1000.0 / 60.0)
                 if pl.side_b_hold_frames else None)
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
        "sd_ok": pl.sd_ok,
        "sd_miss": pl.sd_miss,
        "lasers": pl.lasers,
        "side_bs": pl.side_bs,
        "accidental_side_bs": pl.accidental_side_bs,
        "accidental_side_b_avg_ms": avg_sb_ms,
    }


def advise_replays(agg, S, tourney=False):
    """Turn aggregated replay metrics into actionable controller & practice recommendations.

    `agg` expects keys: wavedashes, flat_airdodges, wavedash_avg_angle (optional),
    sd_ok, sd_miss, lasers, side_bs, accidental_side_bs, lcancel_ok, lcancel_total.
    Returns list of dicts: {id, title, detail, changes, legal}.
    """
    recs = []
    wd = int(agg.get("wavedashes", 0) or 0)
    flat = int(agg.get("flat_airdodges", 0) or 0)
    wd_tot = wd + flat
    avg_ang = agg.get("wavedash_avg_angle")

    if wd_tot >= 5 and flat / wd_tot >= 0.15:
        pct = 100.0 * flat / wd_tot
        if S("notch_on") < 0.5 or S("notch_wd") < 0.5:
            recs.append({
                "id": "wd_flat_notch",
                "title": "Enable max-length wavedash notch",
                "detail": f"{flat} of {wd_tot} wavedashes went flat ({pct:.0f}%) — stick Y stayed inside Melee's 23u deadzone. The 25u wavedash notch guarantees clearance.",
                "changes": {"notch_on": 1, "notch_wd": 1},
                "legal": True,
            })
        elif S("wd_y") < 27 / 80:
            nxt = round(min(0.40, S("wd_y") + 1 / 80), 4)
            recs.append({
                "id": "wd_flat_bump",
                "title": "Raise wavedash notch height by 1u",
                "detail": f"{flat} of {wd_tot} wavedashes still went flat ({pct:.0f}%). Nudging Y to {round(nxt * 80)}u adds margin past the 23u deadzone.",
                "changes": {"wd_y": nxt},
                "legal": True,
            })
    elif wd >= 8 and avg_ang is not None and avg_ang >= 28.0:
        if S("notch_on") < 0.5 or S("notch_wd") < 0.5:
            recs.append({
                "id": "wd_angle_notch",
                "title": "Add max-length wavedash notch",
                "detail": f"Average wavedash angle is {avg_ang:.1f}° (max-length is under 21°). Enabling the 25u wavedash notch extends wavedash distance.",
                "changes": {"notch_on": 1, "notch_wd": 1},
                "legal": True,
            })

    sd_ok = int(agg.get("sd_ok", 0) or 0)
    sd_miss = int(agg.get("sd_miss", 0) or 0)
    sd_tot = sd_ok + sd_miss
    if sd_miss >= 3 and sd_tot > 0 and sd_miss / sd_tot >= 0.25:
        if S("notch_on") < 0.5 or S("notch_sd") < 0.5:
            recs.append({
                "id": "sd_notch",
                "title": "Enable UCF shield drop notch",
                "detail": f"{sd_miss} spotdodges out of shield vs {sd_ok} clean shield drops. The -54u notch hits the vanilla and UCF window consistently.",
                "changes": {"notch_on": 1, "notch_sd": 1},
                "legal": True,
            })

    acc_sb = int(agg.get("accidental_side_bs", 0) or 0)
    side_bs = int(agg.get("side_bs", 0) or 0)
    lasers = int(agg.get("lasers", 0) or 0)
    if acc_sb >= 2:
        changes = {}
        if S("filter_on") < 0.5:
            changes["filter_on"] = 1
        if S("window_ms") < 130:
            changes["window_ms"] = float(min(150, round(S("window_ms") + 15)))
        if S("intent") < 0.78:
            changes["intent"] = round(min(0.80, S("intent") + 0.05), 2)
        ratio = f"{acc_sb} of {side_bs} side Bs" if side_bs else f"{acc_sb} accidental side Bs"
        extra = "" if tourney else " For casual/unranked, Laser Assist can also guard neutral B."
        recs.append({
            "id": "acc_side_b",
            "title": "Tighten snapback filter for lasers",
            "detail": f"Detected {ratio} ({lasers} lasers) with brief horizontal stick or opposite-side flip right before B. Practice the Pivot laser drill or raise the snapback window.{extra}",
            "changes": changes,
            "legal": True,
        })

    lc_ok = int(agg.get("lcancel_ok", 0) or 0)
    lc_tot = int(agg.get("lcancel_total", 0) or 0)
    if lc_tot >= 10 and (lc_ok / lc_tot) < 0.75:
        recs.append({
            "id": "lcancel_practice",
            "title": "Run the L-cancel rhythm drill",
            "detail": f"L-cancel rate is {100.0 * lc_ok / lc_tot:.0f}% ({lc_ok}/{lc_tot}). Try light-pressing L/R (or Z) to avoid the 40-frame digital tech lockout.",
            "changes": {},
            "legal": True,
        })

    return recs


def recent_replays(folder, limit=30):
    files = []
    for root, _dirs, names in os.walk(folder):
        files += [os.path.join(root, n) for n in names if n.lower().endswith(".slp")]
    return sorted(files, key=os.path.getmtime, reverse=True)[:limit]


# ---------------------------------------------------------------- who is playing
# Game Start uses the external (character select) id, not the internal one in post-frame events.
EXT_CHARS = ["Captain Falcon", "Donkey Kong", "Fox", "Mr. Game & Watch", "Kirby", "Bowser", "Link", "Luigi",
             "Mario", "Marth", "Mewtwo", "Ness", "Peach", "Pikachu", "Ice Climbers", "Jigglypuff", "Samus",
             "Yoshi", "Zelda", "Sheik", "Falco", "Young Link", "Dr. Mario", "Roy", "Pichu", "Ganondorf"]


def game_start(path):
    """{port: {"char", "code", "human"}} from the first event. Works on a game still being played."""
    with open(path, "rb") as f:
        data = f.read(16384)
    i = data.find(b"raw[$U#l")
    raw = data[i + 12:] if i >= 0 else b""
    if len(raw) < 2 or raw[0] != 0x35:
        raise ValueError("no game start yet")
    sizes = {raw[j]: struct.unpack(">H", raw[j + 1:j + 3])[0] for j in range(2, 1 + raw[1], 3)}
    p = raw[1 + raw[1]:]
    if not p or p[0] != 0x36 or len(p) < 1 + sizes[0x36]:
        raise ValueError("no game start yet")
    p = p[:1 + sizes[0x36]]
    out = {}
    for k in range(4):
        kind, char = p[0x66 + 0x24 * k], p[0x65 + 0x24 * k]
        if kind == 3:
            continue
        code = p[0x221 + 10 * k:0x22B + 10 * k].split(b"\0")[0] if len(p) >= 0x249 else b""
        out[k + 1] = {"char": EXT_CHARS[char] if char < len(EXT_CHARS) else None, "human": kind == 0,
                      "code": code.decode("shift_jis", "replace").replace("\uff03", "#")}
    return out


def my_code(paths):
    """The connect code in most of these replays is the owner of the folder. None if there is no clear one."""
    seen = Counter()
    for f in paths:
        try:
            seen.update({v["code"] for v in game_start(f).values() if v["code"]})
        except (OSError, ValueError, KeyError, struct.error):
            pass
    top = seen.most_common(2)
    return top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else None


def my_port(start, code):
    """Port of `code`; without codes (offline play) the only human, else None."""
    for port, v in start.items():
        if code and v["code"] == code:
            return port
    humans = [p for p, v in start.items() if v["human"]]
    return humans[0] if len(humans) == 1 and not start[humans[0]]["code"] else None


def week_of(t):
    """Monday of that week, as YYYY-MM-DD."""
    import time
    d = time.localtime(t)
    return time.strftime("%Y-%m-%d", time.localtime(t - d.tm_wday * 86400))


class ReplayStats:
    """Cache of my own numbers per replay file, so each one is read only once."""
    FIELDS = ("wavedashes", "flat_airdodges", "wavelands", "lcancel_ok", "lcancel_total",
              "frames", "sd_ok", "sd_miss", "lasers", "side_bs", "accidental_side_bs")

    def __init__(self, path):
        self.path = path
        self.reload()

    def reload(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                self.games = json.load(f)
        except (OSError, ValueError):
            self.games = {}

    def scan(self, files, code, now=None):
        """Read replays not seen yet (or older schema missing new fields). Returns how many were added."""
        import time
        now, n = (time.time() if now is None else now), 0
        for f in files:
            key = os.path.basename(f)
            try:
                mt = os.path.getmtime(f)
                prev = self.games.get(key)
                if prev is not None and all(k in prev for k in self.FIELDS):
                    continue
                if key in self.games and prev is None and code is None:
                    continue
                if now - mt < 20:       # the newest may still be recording
                    continue
                port = my_port(game_start(f), code)
                r = analyze(f).get(port) if port else None
            except (OSError, ValueError, KeyError, IndexError, struct.error):
                r = None
                mt = now
            self.games[key] = dict({k: r[k] for k in self.FIELDS}, t=mt, char=r["character"],
                                   wavedash_avg_angle=r["wavedash_avg_angle"]) if r else None
            n += 1
        if n:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.games, f)
        return n

    def aggregate_recent(self, limit=30):
        """Aggregate stats across the most recent valid games for the Replay Advisor."""
        valid = [g for g in self.games.values() if isinstance(g, dict)]
        valid.sort(key=lambda g: g.get("t", 0), reverse=True)
        recent = valid[:limit]
        agg = Counter()
        ang_sum = 0.0
        ang_w = 0
        for g in recent:
            for k in self.FIELDS:
                agg[k] += int(g.get(k, 0) or 0)
            wd = int(g.get("wavedashes", 0) or 0)
            ang = g.get("wavedash_avg_angle")
            if wd and ang is not None:
                ang_sum += float(ang) * wd
                ang_w += wd
        out = dict(agg)
        out["games"] = len(recent)
        out["wavedash_avg_angle"] = (ang_sum / ang_w) if ang_w else None
        return out

    def weekly(self):
        """{"L-cancel": [(week, %, n)], "Wavedash": [...]}"""
        agg = {}
        for g in self.games.values():
            if g:
                a = agg.setdefault(week_of(g["t"]), Counter())
                a.update({k: int(g.get(k, 0) or 0) for k in self.FIELDS})
                a["games"] += 1
        out = {"L-cancel": [], "Wavedash": []}
        for w in sorted(agg):
            a = agg[w]
            if a["lcancel_total"]:
                out["L-cancel"].append((w, 100 * a["lcancel_ok"] / a["lcancel_total"], a["lcancel_total"]))
            if a["wavedashes"] + a["flat_airdodges"]:
                t = a["wavedashes"] + a["flat_airdodges"]
                out["Wavedash"].append((w, 100 * a["wavedashes"] / t, t))
        return out


def default_folder():
    """The folder set in Slippi (Dolphin.ini), else Documents/Slippi."""
    ini = os.path.join(os.environ.get("APPDATA", ""), "Slippi Launcher", "netplay", "User", "Config", "Dolphin.ini")
    try:
        with open(ini, encoding="utf-8", errors="replace") as f:
            for line in f:
                k, _, v = line.partition("=")
                if k.strip() == "SlippiReplayDir" and os.path.isdir(v.strip()):
                    return os.path.normpath(v.strip())
    except OSError:
        pass
    return os.path.join(os.path.expanduser("~"), "Documents", "Slippi")
