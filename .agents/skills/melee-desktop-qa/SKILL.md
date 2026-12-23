---
name: melee-desktop-qa
description: >-
  Safe QA, unit testing, and offscreen visual verification workflow for Melee Tuner (PySide6 + XInput/ViGEmBus).
  Use when verifying UI changes, running GUI smoke tests, rendering screenshots for Unslop audits,
  or checking Melee math and tournament legality rules without touching user data or active Slippi sessions.
---

# Melee Tuner Desktop QA

## Hard Safety Rules
1. **Never touch real user files** during tests or smoke runs:
   - Never write to `data/`, `data/logs/tuner.log`, or `%APPDATA%\Slippi Launcher\...\GCPadNew.ini`.
   - Always monkeypatch `gui_qt.DATA`, `gui_qt.LOGDIR`, `gui_qt.EXPORTS`, `gui_qt.PROFILE`, `gui_qt.APPCFG`, `gui_qt.LOGFILE` to a `tempfile.TemporaryDirectory()`.
   - Stub `dolphin.found_configs`, `dolphin.dolphin_running`, and `Main.start_engine` in GUI smoke scripts.
   - Assign a unique `gui_qt.ACTIVATE_PIPE` name so smoke runs never collide with a live instance.
2. **Never restart a running app while Slippi Dolphin is open** (it drops the virtual pad mid-match).
3. **Engine loop budget**: `engine.py` runs at ~1650 Hz. Never place blocking I/O, network calls, or heavy allocations in `engine_main`.

## Melee Unit Reference (Verified Sources)
- **Melee grid**: 1 unit = `1/80` = `0.0125`.
- **Per-axis deadzone**: `23u` (`0.2875`).
- **Dash / Smash threshold**: `0.80` (`64u`).
- **UCF Shield drop**: Y at `-54u` (`-0.675`, window `-53u` to `-55u` vanilla).
- **Max-length wavedash**: Y at `25u` (`0.3125`, ~16.8 deg).
- **Specials (`ftCo_SpecialAir.c`)**: Only the frame B is pressed matters; Up/Down checked before `|x|` vs side-B threshold (`~0.60`).

## Verification Commands
```powershell
# Full unit test suite
python -m unittest discover -s tests -v

# Offscreen visual screenshot capture (safe temp dir)
python tools/capture_screenshots.py --out exports/qa_shots
```

## Visual Audit Gate (Unslop)
After rendering screenshots of `Home`, `Home (No Driver Preview)`, `Setup`, `Tuning (Simple & Pro)`, `Profiles`, `Practice`, and `System`:
- Verify zero overlapping text in `PadView` and `GraphView`.
- Verify strict 4px spacing rhythm, Graphite neutral ramp, sentence-case headings, and uniform 16px vector icons.
- Verify no purple/indigo AI-slop gradients, glows, or emoji icons remain.
