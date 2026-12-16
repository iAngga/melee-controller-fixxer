"""Check current settings against the community controller-ruleset drafts.

Sources (both drafts, not universally adopted; always check the tournament's own rules):
- Melee Controller Ruleset Proposal 2024 (summary updated 2025-08-28)
- CarVac MeleeConchRuleset (community GitHub)
Key points used here:
- Notch remapping: angle only, never distance; static; at most 16 segments.
- Cardinals may be made easier to hit by at most 6 units per side.
- Snapback filtering is allowed, but must not run ahead of input; the Conch draft
  lists allowed filter types and prohibits timers.
- Macros (physical or software) are prohibited.
- Trigger mapping must stay monotonic; digital values must not be delayed.
"""
import math

OK, WARN, BAD = "ok", "warn", "bad"
MAX_CARDINAL_UNITS = 6
SAFE_SNAP_DEG = math.degrees(math.asin(MAX_CARDINAL_UNITS / 80))   # ~4.3 deg at the rim


def check(S, notch_count):
    """S(key) -> value. Returns list of (status, item, note)."""
    r = []
    if S("macro_on") >= 0.5:
        r.append((BAD, "Macros", "Software macros are banned in every ruleset."))
    else:
        r.append((OK, "Macros", "Off."))
    if S("laser_on") >= 0.5:
        r.append((BAD, "Laser assist", "B changes the stick output. The 2024 proposal does not let a button alter "
                                       "the analog stick. Casual / unranked only."))
    for key, name in (("snap_deg", "Main stick cardinal snap"), ("csnap_deg", "C-stick cardinal snap")):
        units = 80 * math.sin(math.radians(S(key)))
        if units <= MAX_CARDINAL_UNITS + 1e-9:
            r.append((OK, name, f"{S(key):g} deg = {units:.1f} units per side (limit 6)."))
        else:
            r.append((BAD, name, f"{S(key):g} deg = {units:.1f} units per side; the 2024 proposal allows "
                                 f"6 (about {SAFE_SNAP_DEG:.1f} deg)."))
    if (S("ls_btn") if S("ls_btn") is not None else -1) >= 0:
        r.append((WARN, "Light shield button", "A button that sends a fixed analog trigger value. Common on box "
                                               "controllers; ask your TO for a pad."))
    if S("notch_on") >= 0.5:
        st = OK if notch_count <= 16 else BAD
        r.append((st, "Virtual notches", f"{notch_count} notches, angle-only and static "
                                         f"({'within' if st == OK else 'over'} the 16-segment limit)."))
    if S("filter_on") >= 0.5:
        r.append((WARN, "Snapback filter", "Allowed in principle and never runs ahead of input, but it uses a "
                                           "time window. The Conch draft prohibits timers; the 2024 proposal "
                                           "does not. Ask your TO."))
    r.append((OK, "Triggers", "Monotonic mapping; full press only snaps to 255, no delay."))
    if S("gate_mode") != 1:
        r.append((WARN, "Gate shape", "Non-octagon gate: outputs outside the OEM GameCube shape may not be "
                                      "accepted. GC octagon is the safest."))
    r.append((WARN, "PC software path", "XInput + remap software is not covered by the drafts; Slippi ranked "
                                         "rules for it were not found. Fine for casual/unranked."))
    return r


def tournament_safe_values(S):
    """Settings to change for the strictest reasonable setup (filter kept, user decides)."""
    v = {"macro_on": 0, "laser_on": 0, "gate_mode": 1}
    for key in ("snap_deg", "csnap_deg"):
        if S(key) > SAFE_SNAP_DEG:
            v[key] = math.floor(SAFE_SNAP_DEG)      # 4 deg
    return v
