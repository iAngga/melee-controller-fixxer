"""Auto snapback tuner: measure real releases, suggest filter values.

Each sample is a raw axis trace (1 ms steps, from the engine history) around one release:
the stick held far out, let go, springs past center and rings out.
For each trace we measure:
- release_ms: last |v| >= 0.5 until the stick first reaches the center band (<0.16) or crosses 0
- rebound_peak: biggest opposite-sign value after release (the snapback)
- rebound_end_ms: last time (after release) the opposite value is still >= 0.2875 (Melee deadzone)
Suggested settings cover the worst case with margin, and fast_ms / window_ms never go below the
defaults: a few clean flicks can look much better than real play does (a setup run once produced
10 ms / 30 ms, which let ordinary rebounds through):
  fast_ms  = worst release_ms * 1.3      (filter must arm on every real release)
  window_ms = worst rebound_end_ms * 1.2  (hold until the last rebound that matters)
  intent   = worst rebound_peak * 1.25    (real flicks back stay above this)
"""
DZ = 0.2875
MIN_FAST, MIN_WINDOW = 55, 100


def measure(trace, peak_min=0.5):
    """trace: list of axis values at 1 ms. Returns dict or None if no release found."""
    start = next((i for i, v in enumerate(trace) if abs(v) >= peak_min), None)
    if start is None:
        return None
    sign = 1 if trace[start] > 0 else -1
    last_peak, rel = start, None
    for i in range(start, len(trace)):
        v = trace[i] * sign
        if v >= peak_min:
            last_peak = i
        elif v < 0.16:          # reached center band or crossed over
            rel = i
            break
    if rel is None:
        return None
    peak, end = 0.0, None
    for i in range(rel, len(trace)):
        v = trace[i] * -sign
        if v > peak:
            peak = v
        if v >= DZ:
            end = i
    return {"release_ms": rel - last_peak, "rebound_peak": peak,
            "rebound_end_ms": (end - last_peak) if end is not None else 0}


def suggest(measures):
    m = [x for x in measures if x]
    if len(m) < 5:
        return None
    rel = max(x["release_ms"] for x in m)
    end = max(x["rebound_end_ms"] for x in m)
    peak = max(x["rebound_peak"] for x in m)
    return {
        "fast_ms": int(min(80, max(MIN_FAST, round(rel * 1.3)))),
        "window_ms": int(min(200, max(MIN_WINDOW, round(end * 1.2)))),
        "intent": round(min(0.9, max(0.35, peak * 1.25)), 2),
        "samples": len(m), "worst_release_ms": rel, "worst_rebound_ms": end, "worst_peak": round(peak, 3),
    }
