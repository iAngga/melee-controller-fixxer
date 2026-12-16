"""Laser assist (Falco / Fox): B gives a laser unless you clearly mean side B.

How Melee chooses the special (doldecomp/melee, ftCo_SpecialAir.c / ftCo_SpecialS.c): only on the
frame B goes down, it checks up/down first, then |x| >= the side-B threshold, else neutral B.
The threshold is commonly given as 0.6 (48 units); the value itself is not in the decompiled code.
A neutral B still turns around if the stick was recently pushed backwards, at a lower threshold.

So for HOLD_MS around a B press, X is capped just under the side-B threshold. Direction is kept,
which leaves turnaround lasers working, and the cap lifts before the stick matters for drift.

Side B still comes out when
- the stick has been held fully to that side for at least `side_ms` before B, or
- LB is held while pressing B (LB is then hidden from Dolphin's walk modifier for the press).
"""
SIDE_B = 0.6
CAP = 44 / 80           # 0.55
UP_DOWN = 0.5           # up/down B (and firefox angles) are left alone
HOLD_MS = 50.0          # three Melee frames: the press edge is always read inside this


class LaserAssist:
    def __init__(self):
        self.prev_b = False
        self.side, self.side_t = 0, 0.0
        self.until = -1e9
        self.mode = None        # "laser", "side" or None
        self.count = 0

    def update(self, x, y, b, lb, side_ms, t):
        """Values about to be sent to the game. Returns (x, hide_lb)."""
        side = (x > 0) - (x < 0) if abs(x) >= SIDE_B else 0
        if side != self.side:
            self.side, self.side_t = side, t
        if b and not self.prev_b:
            self.until = t + HOLD_MS
            held = side and t - self.side_t >= side_ms
            self.mode = "side" if lb or held else "laser"
            if self.mode == "laser" and side and abs(y) < UP_DOWN:
                self.count += 1
        self.prev_b = b
        if t >= self.until:
            self.mode = None
        if self.mode == "laser" and abs(y) < UP_DOWN:
            x = max(-CAP, min(CAP, x))
        return x, self.mode == "side" and lb
