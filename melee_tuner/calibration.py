"""Stick calibration wizard math (uses RAW stick values).

Step 1, center: hands off for 2 s -> offset, noise -> recommended center deadzone.
Step 2, spin: roll the stick along the rim for a few laps -> max reach per angle
-> recommended full-reach radius (the weakest direction still reaches 1.0).
"""
import math
import statistics

BINS = 36


def analyze_center(samples):
    """samples: list of (x, y) at rest."""
    if not samples:
        return None
    xs, ys = [s[0] for s in samples], [s[1] for s in samples]
    ox, oy = statistics.fmean(xs), statistics.fmean(ys)
    noise = max(math.hypot(x - ox, y - oy) for x, y in samples)
    drift = math.hypot(ox, oy)
    dz = min(0.15, max(0.02, round((drift + noise) * 1.5 + 0.005, 2)))
    return {"offset": (ox, oy), "noise": noise, "drift": drift, "center_dz": dz}


def analyze_spin(samples, min_mag=0.5):
    """samples: list of (x, y) while spinning on the rim."""
    best = [0.0] * BINS
    for x, y in samples:
        m = math.hypot(x, y)
        if m < min_mag:
            continue
        b = int((math.degrees(math.atan2(y, x)) % 360) / (360 / BINS)) % BINS
        best[b] = max(best[b], m)
    covered = sum(1 for v in best if v > 0)
    if covered < BINS * 0.8:
        return {"coverage": covered / BINS, "reach": None, "per_angle": best}
    vals = sorted(v for v in best if v > 0)
    weakest = vals[max(0, int(len(vals) * 0.05))]   # ignore one outlier bin
    reach = max(0.8, min(1.0, round(weakest * 0.98, 2)))
    return {"coverage": covered / BINS, "reach": reach, "weakest": weakest,
            "strongest": vals[-1], "per_angle": best}
