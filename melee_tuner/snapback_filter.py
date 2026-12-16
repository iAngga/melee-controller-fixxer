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
    intent_min: float = 0.70  # lewat ini ke arah berlawanan = input sungguhan, langsung lolos
    fast_ms: float = 35.0     # stick harus balik ke tengah secepat ini (= dilepas, bukan digerakkan pelan)


class AxisFilter:
    """Blocks the spring rebound after a fast release.

    Within window_ms of the release, values on the OPPOSITE side below intent_min are zeroed,
    and after that bounce so is the swing back to the first side. Two things end the block at once:
    - reaching intent_min (a full flick the other way);
    - staying past peak_min for SUSTAIN_MS: a rebound tip is out there for only a few ms,
      a deliberate diagonal or turn stays.
    Movement that does not cross center is never touched."""
    SUSTAIN_MS = 12.0

    def __init__(self, cfg: FilterConfig | None = None):
        self.cfg = cfg or FilterConfig()
        self.peak_sign = 0
        self.peak_time = -1e9
        self.holding = False
        self.armed = False
        self.bounced = False
        self.far_since = None

    def update(self, v: float, t_ms: float) -> float:
        c = self.cfg
        sign = (v > 0) - (v < 0)
        a = abs(v)
        since = t_ms - self.peak_time
        opposite = bool(self.peak_sign) and sign == -self.peak_sign
        if self.armed is None and (a < c.deadzone * 2 or opposite):
            self.armed = since <= c.fast_ms
        self.holding = False
        if self.armed and since <= c.window_ms and a < c.intent_min and (opposite or self.bounced):
            if a < c.peak_min:
                self.far_since = None
            elif self.far_since is None:
                self.far_since = t_ms
            if self.far_since is None or t_ms - self.far_since < self.SUSTAIN_MS:
                self.bounced = self.bounced or a >= c.deadzone
                self.holding = a >= c.deadzone
                return 0.0 if self.holding else v
        if a >= c.peak_min:
            self.peak_sign, self.peak_time = sign, t_ms
            self.armed = None          # decided when the stick next reaches center
            self.bounced, self.far_since = False, None
        return v


class LeakDetector:
    """Finds rebounds that got past the filter, judged by their shape.

    A spring rebound pops past center and falls back by itself within a few tens of ms.
    A deliberate turn goes on to a full flick or stays out there. So a value on the opposite
    side is only a candidate; it counts as a leak when it returns under `level` within
    MAX_MS, or within STRONG_MS if it reached `intent` (a strong rebound, too brief to be a
    flick). Looks past the filter window as well, so a
    window that is too short also shows up."""
    MAX_MS = 40.0     # longer than this on the opposite side = held on purpose
    STRONG_MS = 15.0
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
                if t_ms - self.start > (self.STRONG_MS if self.top >= intent else self.MAX_MS):
                    self.sign, self.start = 0, None     # real input
            else:
                leak = (-self.sign * self.top, self.start - self.peak_t, t_ms - self.start,
                        self.release_ms or 0.0)
                self.start = None
                if t_ms - self.peak_t <= self.LOOK_MS:
                    return leak
        opposite = bool(self.sign) and sign == -self.sign
        if abs(v) >= self.peak_min and not (opposite and t_ms - self.peak_t <= self.LOOK_MS):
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
