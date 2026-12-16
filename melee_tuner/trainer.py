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

Nothing is counted until `active` is set (Start practice), so normal matches stay out of the stats.
"""
import math
from collections import deque

DZ, SMASH = 0.2875, 0.8
SD_LO, SD_HI = 0.6625, 0.6875
TRIG_DIGITAL = 0.95
SHIELD_MIN = 0.3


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
        self.drills = {k: Drill(k) for k in ("Wavedash", "Shield drop", "Tilt / smash", "Dashback")}
        self.clear_motion()

    def clear_motion(self):
        self.prev = None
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

    def frame(self, x, y, lt, rt):
        """One Melee frame of output values (-1..1 sticks, 0..1 triggers)."""
        if not self.active:
            return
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

    def finish_ts(self, smash):
        if self.want_smash is None:
            self.tally["smash" if smash else "tilt"] += 1
            self.drills["Tilt / smash"].last = "smash" if smash else "tilt"
        else:
            ok = smash == self.want_smash
            self.drills["Tilt / smash"].record(ok, ("smash" if smash else "tilt") + (" (ok)" if ok else " (wrong)"))
        self.ts_leave = None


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
