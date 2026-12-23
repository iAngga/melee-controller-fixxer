"""Bentuk gate virtual + virtual notches untuk Melee.

Stick 8BitDo fisiknya bulat. Di sini posisi stick diubah supaya batas luarnya
mengikuti bentuk gate yang dipilih:
  0 = lingkaran (apa adanya)
  1 = oktagon GameCube (8 sisi, sudut di arah lurus & diagonal)
  2 = kotak
Koordinat Melee: 1 unit = 1/80. Diagonal penuh oktagon GC OEM ~ (56/80, 56/80).
"""
from functools import lru_cache
import math

GATE_CIRCLE, GATE_OCTAGON, GATE_SQUARE = 0, 1, 2
GATE_NAMES = ["Circle", "GameCube octagon", "Square"]

OCT_DIAG = 56 / 80  # komponen x/y sudut diagonal oktagon (0.70)


@lru_cache(maxsize=32)
def _octagon_edges(diag=OCT_DIAG):
    pts = []
    for i in range(8):
        a = math.radians(i * 45)
        if i % 2 == 0:
            pts.append((round(math.cos(a)), round(math.sin(a))))
        else:
            pts.append((math.copysign(diag, math.cos(a)), math.copysign(diag, math.sin(a))))
    return tuple((pts[i][0], pts[i][1], pts[(i + 1) % 8][0] - pts[i][0], pts[(i + 1) % 8][1] - pts[i][1])
                 for i in range(8))


def _ray_polygon(theta, edges):
    """Distance from center to polygon rim along angle theta."""
    dx, dy = math.cos(theta), math.sin(theta)
    best = None
    for x1, y1, ex, ey in edges:
        den = dx * ey - dy * ex
        if abs(den) < 1e-12:
            continue
        t = (x1 * ey - y1 * ex) / den
        u = (x1 * dy - y1 * dx) / den
        if t > 0 and -1e-9 <= u <= 1 + 1e-9:
            best = t if best is None else min(best, t)
    return best or 1.0


def gate_radius(theta, mode, diag=OCT_DIAG):
    if mode == GATE_OCTAGON:
        return _ray_polygon(theta, _octagon_edges(diag))
    if mode == GATE_SQUARE:
        return 1.0 / max(abs(math.cos(theta)), abs(math.sin(theta)))
    return 1.0


def shape_gate(x, y, mode, diag=OCT_DIAG):
    """Stick bulat (|v|<=1) -> stick dengan gate pilihan. Mag 1 di stick bulat
    dipetakan tepat ke tepi gate, jadi stick mentok = sudut gate."""
    mag = math.hypot(x, y)
    if mag == 0 or mode == GATE_CIRCLE:
        return x, y
    th = math.atan2(y, x)
    r = gate_radius(th, mode, diag) * min(mag, 1.0)
    ox, oy = r * math.cos(th), r * math.sin(th)
    return max(-1.0, min(1.0, ox)), max(-1.0, min(1.0, oy))


def snap_notches(x, y, notches_deg, snap_deg, min_mag=0.7):
    """Virtual notch: kalau stick ditekan jauh (>= min_mag) dan sudutnya dekat salah
    satu notch (dalam snap_deg), sudutnya dikunci ke notch itu. Magnitudo tetap."""
    mag = math.hypot(x, y)
    if mag < min_mag or not notches_deg or snap_deg <= 0:
        return x, y
    ang = math.degrees(math.atan2(y, x)) % 360
    best, bd = None, snap_deg + 1e-9
    for n in notches_deg:
        d = abs((ang - n + 180) % 360 - 180)
        if d <= bd:
            best, bd = n, d
    if best is None:
        return x, y
    r = math.radians(best)
    return mag * math.cos(r), mag * math.sin(r)


def melee_notches(secondary_deg, diagonals=True):
    """Set notch ala GameCube: diagonal 45/135/225/315, plus notch sekunder di
    +-secondary_deg dari horizontal di tiap kuadran (mis. 30.47 = sudut wavedash B0XX)."""
    n = []
    if diagonals:
        n += [45, 135, 225, 315]
    if secondary_deg > 0:
        a = secondary_deg
        n += [a, 180 - a, 180 + a, 360 - a]
    return n


# ---------- notch presets per teknik ----------
# Notch "y" menarget nilai Y akhir (unit Melee /80) dengan jarak stick tetap:
# sudutnya dihitung dari jarak stick saat itu, jadi Y-nya selalu tepat walau gate oktagon.
UNIT = 1 / 80
WD_Y = 25 * UNIT      # 0.3125: di luar deadzone 0.2875 (23u), aman dari pembulatan
SD_Y = 54 * UNIT      # 0.675: tengah jendela shield drop vanilla (53-55u)
FF_ANG = 20.0         # firefox landai, bisa diatur
B0XX_ANG = 30.47      # sudut wavedash B0XX/Frame1
MD_X = 25 * UNIT      # 0.3125: wavedash terpendek = X tepat di luar deadzone (23u), Y penuh ke bawah
FFS_X = 25 * UNIT     # steepest firefox that is not straight up: X just outside the deadzone (23u).
                      # HayBox/B0XX steep angles use X 25u and 31u (about 67 deg); ours is ~70 deg on the octagon rim

NOTCH_PRESETS = {
    # name: (diag, wd, sd, ff, custom, custom_ang, min_wd, steep firefox)
    "Max wavedash": (1, 1, 0, 0, 0, None, 0, 0),
    "Min wavedash": (1, 0, 0, 0, 0, None, 1, 0),
    "Wavedash max+min": (1, 1, 0, 0, 0, None, 1, 0),
    "Shield drop": (1, 0, 1, 0, 0, None, 0, 0),
    "Firefox": (1, 0, 0, 1, 0, None, 0, 0),
    "Firefox steep": (1, 0, 0, 0, 0, None, 0, 1),
    "Firefox both": (1, 0, 0, 1, 0, None, 0, 1),
    "All-in-one": (1, 1, 1, 1, 0, None, 1, 1),
    "B0XX angle": (1, 0, 0, 0, 1, B0XX_ANG, 0, 0),
}
PRESET_KEYS = ("notch_diag", "notch_wd", "notch_sd", "notch_ff", "notch_cust", "notch_ang", "notch_md", "notch_ffs")


def rim_angle_for_x(x, mode, diag=OCT_DIAG):
    """Sudut (derajat dari horizontal) di mana tepi gate punya lebar x (dekat vertikal)."""
    lo, hi = 0.0, 90.0
    for _ in range(40):
        mid = (lo + hi) / 2
        t = math.radians(mid)
        if gate_radius(t, mode, diag) * math.cos(t) > x:
            lo = mid
        else:
            hi = mid
    return lo


def rim_angle_for_y(y, mode, diag=OCT_DIAG):
    """Sudut (derajat dari horizontal) di mana tepi gate punya tinggi y."""
    lo, hi = 0.0, 90.0
    for _ in range(40):
        mid = (lo + hi) / 2
        t = math.radians(mid)
        if gate_radius(t, mode, diag) * math.sin(t) < y:
            lo = mid
        else:
            hi = mid
    return hi


def build_notches(diag_on, wd_on, wd_y, sd_on, sd_y, ff_on, ff_ang, cust_on, cust_ang,
                  mode, diag=OCT_DIAG, md_on=False, md_x=MD_X, ffs_on=False, ffs_x=FFS_X):
    """List notch (sudut_nominal_derajat, target_y_atau_None)."""
    n = []
    if diag_on:
        n += [(45, None), (135, None)]
        if not sd_on:
            n += [(225, None), (315, None)]
    if wd_on:
        a = rim_angle_for_y(wd_y, mode, diag)
        n += [(180 + a, -wd_y), (360 - a, -wd_y)]
    if sd_on:
        a = rim_angle_for_y(sd_y, mode, diag)
        n += [(180 + a, -sd_y), (360 - a, -sd_y)]
    if md_on:
        a = rim_angle_for_x(md_x, mode, diag)
        n += [(180 + a, ("x", -md_x)), (360 - a, ("x", md_x))]
    if ff_on:
        n += [(ff_ang, None), (180 - ff_ang, None)]
    if ffs_on:
        a = rim_angle_for_x(ffs_x, mode, diag)
        n += [(a, ("x", ffs_x)), (180 - a, ("x", -ffs_x))]
    if cust_on and cust_ang > 0:
        a = cust_ang
        n += [(a, None), (180 - a, None), (180 + a, None), (360 - a, None)]
    return n


def snap_notches2(x, y, notches, snap_deg, min_mag=0.7):
    """Seperti snap_notches, tapi notch bertarget-Y menaruh Y tepat di target
    dengan jarak dari tengah tetap (aturan ruleset: hanya sudut yang berubah)."""
    mag = math.hypot(x, y)
    if mag < min_mag or not notches or snap_deg <= 0:
        return x, y
    ang = math.degrees(math.atan2(y, x)) % 360
    best, bd = None, snap_deg + 1e-9
    for nom, ty in notches:
        d = abs((ang - nom + 180) % 360 - 180)
        if d <= bd:
            best, bd = (nom, ty), d
    if best is None:
        return x, y
    nom, ty = best
    target = None
    if isinstance(ty, tuple) and mag >= abs(ty[1]):
        ox = ty[1]
        target = (ox, math.copysign(math.sqrt(mag * mag - ox * ox), math.sin(math.radians(nom))))
    elif ty is not None and not isinstance(ty, tuple) and mag >= abs(ty):
        oy = ty
        target = (math.copysign(math.sqrt(mag * mag - oy * oy), math.cos(math.radians(nom))), oy)
    if target is not None:
        # Only near the rim: hitting an exact X/Y must not rotate the stick past the capture radius.
        t_ang = math.degrees(math.atan2(target[1], target[0])) % 360
        if abs((t_ang - ang + 180) % 360 - 180) <= snap_deg + 1e-9:
            return target
    r = math.radians(nom)
    return mag * math.cos(r), mag * math.sin(r)


def notches_from(S):
    """S(key) -> nilai setting. Dipakai engine dan GUI supaya sama persis."""
    return build_notches(S("notch_diag") >= 0.5, S("notch_wd") >= 0.5, S("wd_y"),
                         S("notch_sd") >= 0.5, S("sd_y"), S("notch_ff") >= 0.5, S("ff_ang"),
                         S("notch_cust") >= 0.5, S("notch_ang"),
                         int(round(S("gate_mode"))), S("oct_diag"),
                         S("notch_md") >= 0.5, S("md_x"), S("notch_ffs") >= 0.5, S("ffs_x"))
