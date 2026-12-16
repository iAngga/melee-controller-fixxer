"""Logika filter snapback dan tweak stick/trigger. Nilai stick dinormalisasi -1.0 .. 1.0.

Snapback: saat stick dilepas cepat dari posisi jauh, pegas melontarkannya melewati
tengah ke arah sebaliknya. Nilai kecil ke arah berlawanan dalam window_ms setelah
lepas dinolkan; flick besar (>= intent_min) dan input searah tidak disentuh.
"""
import math
from dataclasses import dataclass


def shape_stick(x: float, y: float, center_dz: float, snap_deg: float):
    """Tweak stick 2D: hilangkan getaran kecil di tengah, dan kunci ke arah lurus
    (atas/bawah/kiri/kanan) kalau sudutnya cuma meleset sedikit."""
    mag = math.hypot(x, y)
    if mag < center_dz:
        return 0.0, 0.0
    if snap_deg > 0:
        ang = math.degrees(math.atan2(y, x))
        nearest = round(ang / 90.0) * 90.0
        if abs(ang - nearest) <= snap_deg:
            r = math.radians(nearest)
            x, y = mag * math.cos(r), mag * math.sin(r)
            x = 0.0 if abs(x) < 1e-9 else x
            y = 0.0 if abs(y) < 1e-9 else y
    return x, y


def outer_gain(x: float, y: float, reach: float):
    """Stick yang tidak sampai mentok 1.0 di pinggir: nilai `reach` dianggap penuh,
    supaya dash / smash / fast fall selalu keluar."""
    if reach >= 1.0:
        return x, y
    x, y = x / reach, y / reach
    mag = math.hypot(x, y)
    if mag > 1.0:
        x, y = x / mag, y / mag
    return x, y


def shape_trigger(v: int, full_at: float, dead: float = 0.0) -> int:
    """Trigger 0-255. Di bawah `dead` dianggap tidak ditekan (anti lightshield tak
    sengaja). Lewat full_at dianggap tekan penuh, supaya klik digital L/R (shield,
    wavedash, airdodge) keluar walau trigger 8BitDo travelnya pendek."""
    if v < dead * 255:
        return 0
    if full_at < 1.0 and v >= full_at * 255:
        return 255
    return v


@dataclass
class FilterConfig:
    peak_min: float = 0.5     # stick harus pernah sejauh ini supaya dianggap "dilepas"
    window_ms: float = 100.0  # selama ini setelah lepas, pantulan ke arah berlawanan dicegat
    deadzone: float = 0.08    # di bawah ini dianggap tengah
    intent_min: float = 0.55  # lewat ini ke arah berlawanan = input sungguhan, langsung lolos
    fast_ms: float = 35.0     # stick harus balik ke tengah secepat ini (= dilepas, bukan digerakkan pelan)


class AxisFilter:
    """Hanya nilai ke arah BERLAWANAN yang kecil (< intent_min) dalam window_ms
    setelah stick lepas yang dinolkan. Input searah dan input besar tidak disentuh,
    jadi tidak ada delay di gerakan normal."""

    def __init__(self, cfg: FilterConfig | None = None):
        self.cfg = cfg or FilterConfig()
        self.peak_sign = 0
        self.peak_time = -1e9
        self.holding = False
        self.armed = False

    def update(self, v: float, t_ms: float) -> float:
        c = self.cfg
        sign = (v > 0) - (v < 0)
        if abs(v) >= c.peak_min:
            self.peak_sign = sign
            self.peak_time = t_ms
            self.holding = False
            self.armed = None  # belum tahu: tunggu sampai stick sampai tengah
            return v
        if self.armed is None and (abs(v) < c.deadzone * 2 or sign == -self.peak_sign):
            self.armed = t_ms - self.peak_time <= c.fast_ms
        self.holding = (bool(self.armed) and t_ms - self.peak_time <= c.window_ms
                        and sign == -self.peak_sign
                        and c.deadzone <= abs(v) < c.intent_min)
        return 0.0 if self.holding else v


class LeakDetector:
    """Finds rebounds that got past the filter, judged by their shape.

    A spring rebound pops past center and falls back by itself within a few tens of ms.
    A deliberate turn goes on to a full flick or stays out there. So a value on the opposite
    side is only a candidate; it counts as a leak when it returns under `level` within
    MAX_MS without ever reaching `intent`. Looks past the filter window as well, so a
    window that is too short also shows up."""
    MAX_MS = 40.0     # longer than this on the opposite side = held on purpose
    LOOK_MS = 250.0   # how long after the release a rebound may start

    def __init__(self, peak_min: float = 0.5):
        self.peak_min = peak_min
        self.reset()

    def reset(self):
        self.sign, self.peak_t = 0, -1e9
        self.release_ms = None      # last time held out -> center reached
        self.start = None
        self.top = 0.0

    def update(self, v: float, t_ms: float, level: float, intent: float):
        """Returns None, or (peak value, start after release, duration, release time) in ms."""
        sign = (v > 0) - (v < 0)
        opposite = bool(self.sign) and sign == -self.sign
        if self.start is not None:
            if opposite and abs(v) >= level:
                self.top = max(self.top, abs(v))
                if self.top >= intent or t_ms - self.start > self.MAX_MS:
                    self.sign, self.start = 0, None     # real input
            else:
                leak = (-self.sign * self.top, self.start - self.peak_t, t_ms - self.start,
                        self.release_ms or 0.0)
                self.start = None
                if t_ms - self.peak_t <= self.LOOK_MS:
                    return leak
        if abs(v) >= self.peak_min and not (opposite and abs(v) < intent):
            self.sign, self.peak_t = sign, t_ms
            self.release_ms = self.start = None
            return None
        if not self.sign:
            return None
        if self.release_ms is None and (abs(v) < 0.16 or opposite):
            self.release_ms = t_ms - self.peak_t
        if self.start is None and opposite and abs(v) >= level and t_ms - self.peak_t <= self.LOOK_MS:
            self.start, self.top = t_ms, abs(v)
        return None
