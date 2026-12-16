"""Input trainer: reads the tuner's OUTPUT once per Melee frame (60 Hz) and grades inputs.

The game state is unknown, so each drill is defined by the input pattern alone:
- Wavedash: on the frame the digital trigger is pressed with the stick down-sideways,
  Y must be past the deadzone (|y| >= 0.2875) and below center; reports angle + length class.
- Shield drop: shield must already be up (analog >= 0.3) with the stick above -0.3, so airdodges
  and wavedashes pressed with the stick down are not attempts. Then the first frame it passes
  y <= -0.6625 must land at y >= -0.6875 (vanilla window); deeper = spotdodge risk.
- Tilt vs smash: stick leaves the deadzone; reaching >= 0.8 within 2 frames = smash, else tilt.
  Graded only when a target is chosen; "just classify" keeps a tally and no success rate.
- Dashback: from >= 0.8 one side to >= 0.8 the other side; any frame stuck in the opposite
  tilt zone (0.2875..0.8) on the way = failed (that frame would be a turnaround/tilt).

- Pivot laser: stick goes from fully one way to the other way, jump (X or Y), then B. Good = the stick
  sent to the game is under the side-B threshold on the B frame, and B comes after jumpsquat.
- Firefox angle (only while a target is shown): hold the stick still on the rim for 8 frames; graded
  against the target angle, then a new target appears once the stick is back in the center.

Nothing is counted until `active` is set (Start practice), so normal matches stay out of the stats.
"""
import math
import random
from collections import deque

DZ, SMASH = 0.2875, 0.8
SD_LO, SD_HI = 0.6625, 0.6875
TRIG_DIGITAL = 0.95
SHIELD_MIN = 0.3
SIDE_B, UP_B = 0.6, 0.55
B_A, B_B, B_X, B_Y = 0x1000, 0x2000, 0x4000, 0x8000     # GameCube names (remap_macro.to_gc)
FF_TARGETS = (20, 45, 70)        # low notch, diagonal, steep notch: degrees above horizontal
FF_TOL = 3.0


class Drill:
    def __init__(self, name):
        self.name, self.ok, self.total = name, 0, 0
        self.last = ""
        self.history = deque(maxlen=20)

    def record(self, ok, text):
        self.total += 1
        self.ok += int(ok)
        self.last = text
        self.history.append(ok)

    @property
    def rate(self):
        return 100.0 * self.ok / self.total if self.total else 0.0

    def reset(self):
        self.ok = self.total = 0
        self.last = ""
        self.history.clear()


class Trainer:
    def __init__(self):
        self.active = False
        self.tally = {"tilt": 0, "smash": 0}
        self.want_smash = None    # None = just classify, True/False = drill target
        self.drills = {k: Drill(k) for k in ("Wavedash", "Shield drop", "Tilt / smash", "Dashback",
                                              "Pivot laser", "Firefox angle")}
        self.jumpsquat = 5
        self.ff_target = None     # degrees 0..180, None = angle drill off
        self.clear_motion()

    def clear_motion(self):
        self.prev = None
        self.n = 0
        self.full_side, self.full_n = 0, -99     # last side held fully, and when
        self.turn_n = self.jump_n = -99
        self.btn = 0
        self.ff_hold, self.ff_ref, self.ff_wait = 0, None, False
        self.shield_armed = False
        self.ts_leave = None      # frames since stick left deadzone (x)
        self.ts_side = 0
        self.db_from = 0          # dashback: side we came from
        self.db_bad = False
        self.db_frames = 0

    def set_active(self, on):
        self.active = on
        self.clear_motion()       # a half-seen motion must not count across a pause

    def reset(self):
        self.tally = {"tilt": 0, "smash": 0}
        for d in self.drills.values():
            d.reset()

    def frame(self, x, y, lt, rt, buttons=0, raw_x=None):
        """One Melee frame of output values (-1..1 sticks, 0..1 triggers)."""
        if not self.active:
            return
        self.pivot_laser(x, y, int(buttons), x if raw_x is None else raw_x)
        self.firefox(x, y)
        p = self.prev or (0.0, 0.0, 0.0, 0.0)
        self.prev = (x, y, lt, rt)
        trig = max(lt, rt)
        ptrig = max(p[2], p[3])

        # Wavedash: digital press edge with stick held down-sideways
        if trig >= TRIG_DIGITAL > ptrig and y < -0.1 and abs(x) > 0.3:
            ang = math.degrees(math.atan2(-y, abs(x)))
            ok = -y >= DZ
            cls = "max length" if ang < 21 else "medium" if ang < 40 else "short"
            self.drills["Wavedash"].record(ok, f"{ang:.1f} deg ({cls})" if ok else
                                           f"{ang:.1f} deg: Y {-y * 80:.0f}u inside deadzone, airdodge goes flat")

        # Shield drop
        if trig >= SHIELD_MIN:
            if y > -0.3:
                self.shield_armed = True
            elif self.shield_armed and y <= -SD_LO:
                self.shield_armed = False
                ok = -y <= SD_HI
                self.drills["Shield drop"].record(ok, f"Y {y * 80:.0f}u " + ("in window" if ok else "too deep (spotdodge)"))
        else:
            self.shield_armed = False

        # Tilt vs smash (x axis, from neutral)
        if abs(p[0]) < DZ <= abs(x):
            self.ts_leave, self.ts_side = 0, (1 if x > 0 else -1)
        if self.ts_leave is not None:
            if abs(x) >= SMASH:
                self.finish_ts(True)
            elif self.ts_leave >= 2 or abs(x) < DZ:
                self.finish_ts(False)
            else:
                self.ts_leave += 1

        # Dashback
        side = 1 if x >= SMASH else -1 if x <= -SMASH else 0
        if side and self.db_from and side == -self.db_from:
            self.drills["Dashback"].record(not self.db_bad, f"{self.db_frames} frame(s) between" +
                                           ("" if not self.db_bad else ", stuck in tilt zone"))
            self.db_from = side
            self.db_bad, self.db_frames = False, 0
        elif side:
            self.db_from, self.db_bad, self.db_frames = side, False, 0
        elif self.db_from:
            self.db_frames += 1
            if DZ <= abs(x) < SMASH and (x > 0) != (self.db_from > 0):
                self.db_bad = True
            if self.db_frames > 6:
                self.db_from = 0

    def pivot_laser(self, x, y, buttons, raw_x):
        self.n += 1
        fresh, self.btn = buttons & ~self.btn, buttons
        side = (raw_x > 0) - (raw_x < 0)
        if self.full_side and side == -self.full_side and abs(raw_x) >= DZ and self.n - self.full_n <= 12:
            self.turn_n, self.full_side = self.n, 0
        if abs(raw_x) >= SMASH:
            self.full_side, self.full_n = side, self.n
        if fresh & (B_X | B_Y) and self.n - self.turn_n <= 30:
            self.jump_n = self.n
        if fresh & B_B and self.n - self.jump_n <= 40:
            late = self.n - self.jump_n
            self.jump_n = -99
            if y >= UP_B or y <= -UP_B:
                return                          # up / down B: not a laser attempt
            if abs(x) >= SIDE_B:
                ok, text = False, f"side B: stick at {abs(x) * 80:.0f}u when B was pressed (under 48u needed)"
            elif late < self.jumpsquat:
                ok, text = False, f"B {late} frame(s) after jump: too early, still in jumpsquat"
            else:
                ok, text = True, f"laser, B {late} frames after jump"
                if abs(raw_x) >= SIDE_B:
                    text += " (saved by laser assist)"
            self.drills["Pivot laser"].record(ok, text)

    def new_target(self):
        a = random.choice([t for t in FF_TARGETS + tuple(180 - t for t in FF_TARGETS) if t != self.ff_target])
        self.ff_target, self.ff_hold, self.ff_ref = a, 0, None

    def firefox(self, x, y):
        if self.ff_target is None:
            return
        mag = math.hypot(x, y)
        if self.ff_wait:
            if mag < 0.3:
                self.ff_wait = False
                self.new_target()
            return
        if mag < 0.7:
            self.ff_hold, self.ff_ref = 0, None
            return
        ang = math.degrees(math.atan2(y, x))
        if self.ff_ref is None or abs(ang - self.ff_ref) > 2:
            self.ff_hold, self.ff_ref = 0, ang
            return
        self.ff_hold += 1
        if self.ff_hold >= 8:
            err = (ang - self.ff_target + 180) % 360 - 180
            self.drills["Firefox angle"].record(abs(err) <= FF_TOL, f"{show_angle(ang)}, target "
                                                f"{show_angle(self.ff_target)}: off by {abs(err):.1f}°")
            self.ff_wait = True

    def finish_ts(self, smash):
        if self.want_smash is None:
            self.tally["smash" if smash else "tilt"] += 1
            self.drills["Tilt / smash"].last = "smash" if smash else "tilt"
        else:
            ok = smash == self.want_smash
            self.drills["Tilt / smash"].record(ok, ("smash" if smash else "tilt") + (" (ok)" if ok else " (wrong)"))
        self.ts_leave = None


def show_angle(a):
    """0..180 -> 'left 20°': degrees above horizontal plus the side."""
    return f"{'left' if a > 90 else 'right'} {180 - a if a > 90 else a:.0f}°"


class TrainerHistory:
    """Per-day totals per drill, stored as JSON: {"2026-12-12": {"Wavedash": [ok, total], ...}}."""

    def __init__(self, path):
        self.path = path
        self.saved = {}          # drill -> (ok, total) already added today
        self.reload()

    def reload(self):
        import json
        import os
        path = self.path
        self.data = {}
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    self.data = json.load(f)
            except (OSError, ValueError):
                self.data = {}

    def commit(self, trainer, day):
        import json
        if not any(d.total > self.saved.get(n, (0, 0))[1] for n, d in trainer.drills.items()):
            return
        today = self.data.setdefault(day, {})
        for name, d in trainer.drills.items():
            prev = self.saved.get(name, (0, 0))
            dok, dtot = d.ok - prev[0], d.total - prev[1]
            if dtot <= 0:
                continue
            cur = today.setdefault(name, [0, 0])
            cur[0] += dok
            cur[1] += dtot
            self.saved[name] = (d.ok, d.total)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)

    def reset_marks(self):
        self.saved = {}

    def series(self, drill, days=30):
        out = []
        for day in sorted(self.data)[-days:]:
            ok, tot = self.data[day].get(drill, [0, 0])
            if tot:
                out.append((day, 100.0 * ok / tot, tot))
        return out
