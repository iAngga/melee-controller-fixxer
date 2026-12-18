# Melee Tuner: project context

_Last updated 2026-12-18._

## What this is
A Windows app for playing Super Smash Bros. Melee on Slippi with an **8BitDo Ultimate 2C** (VID 2DC8 / PID 310A, XInput, wired or 2.4G dongle).

The app reads the real pad through XInput, then fixes and shapes the input. It sends the result to Dolphin as a virtual Xbox 360 pad through ViGEm, using the `vgamepad` package. In Dolphin, port 1 points at the virtual pad (`XInput/1/Gamepad`), with radius 63 and dead zone 0.

The owner speaks Indonesian. The UI is in technical English.

## How it is built
- **Engine** (`melee_tuner/engine.py`): a separate process that loops at about 1650 Hz. It shares memory with the GUI through `multiprocessing.Array`: settings, state, a 2-second history at 1 ms, and remap. A queue carries events back. The engine exits on its own if the GUI dies.
- **GUI** (`gui_qt.py`, PySide6): the main window, plus mixins in `ui_safety.py`, `ui_controller.py`, `ui_stick.py` and `ui_game.py`. `gui.py` is a tkinter fallback.
- **Launch**:
  - `Melee Tuner.pyw` runs through `bin/MeleeTuner.exe`, a renamed `pythonw` copy built by `tools/build_exe.py`, so Task Manager shows "Melee Tuner".
  - Only one instance runs at a time. Opening it again brings the existing window forward over the named pipe `MeleeTuner.Activate`.
  - Shortcuts are made by `tools/make_shortcut.ps1`.
- **Release**: `.github/workflows/release.yml` builds a PyInstaller folder on a `v*` tag and publishes a zip on GitHub Releases with notes from `CHANGELOG.md`. When frozen, `ROOT` is the exe folder, `multiprocessing.freeze_support()` runs first in `Melee Tuner.pyw`, and the reconnect probe runs as `MeleeTuner.exe --xinput-probe`.
- **Input pipeline**, in order: snapback filter → center deadzone and cardinal snap → reach gain → gate shape → notches → laser assist → remap, light-shield button and macros → hotkey mask.

## Features (all present)
- **Snapback filter** (`snapback_filter.py`):
  - Blocks rebounds on the opposite side, including the swing back, for a time window after a fast release.
  - A full flick (above the intent threshold) passes at once.
  - A value held far out for 12 ms or more counts as deliberate.
  - `LeakDetector` judges leaks by the shape of the rebound.
- **Gate and notches** (`gate.py`):
  - Notches are angle-only and keep the stick distance.
  - Notches with an exact target: max wavedash (Y 25u), min wavedash (X 25u), shield drop (Y 54u, the UCF value), and steep firefox (X 25u, about 70°).
  - Plain-angle notches: low firefox and a custom angle.
  - Several presets.
- **Laser assist** (`laser.py`, Falco/Fox):
  - Caps X under the side-B threshold (0.6) for 50 ms around a B press.
  - Side B still comes out when the stick is held fully for at least 0.3 s, or when LB is held.
  - This is not tournament legal.
- **Remap** uses GameCube names. Dolphin's face layout is A=A, B=X, X=Y, Y=B. Press-to-remap, a light-shield button and custom Back+button hotkeys are included.
- **Character profiles**:
  - Profiles switch automatically to the character picked in Slippi. The player is found by the connect code that appears most often in the replays.
  - Share as a file or an `MT1:` code.
  - Tournament mode can be turned on and off, and off restores the previous settings.
- **Settings history** with diff and restore. One-file backup as a zip. A play-session summary is shown when Dolphin closes.
- **Practice**:
  - Trainer drills: wavedash, shield drop, tilt/smash, dashback, pivot laser and firefox angle. Nothing counts until "Start practice" is pressed.
  - Replay analysis (`slp.py`) with a weekly trend. The replay folder is found automatically from Slippi's `Dolphin.ini`.
- **Controller care**: calibration wizard, snapback tuner, button test with double-click detection, stick health (drift and reach per day), snapback advice from the log, and a visual notch editor.
- **Dolphin**: writes `GCPadNew.ini` with a backup, and keeps the Device line in sync with the virtual slot.
- **Other**:
  - Overlay with chosen items, size, opacity and input history. OBS input display at `127.0.0.1:8765`.
  - Responsive layout down to 640×420. Scrolling never changes a slider.
  - Reconnect watchdog. Close to the taskbar. Ruleset check.

## Facts that were checked
- **Melee units**: 1/80. Deadzone 0.2875 (23u), checked per axis. Smash and dash at 0.8.
- **Specials** (doldecomp `ftCo_SpecialAir.c`): only the frame B is pressed matters. Up and down are checked first, then |x| against the side-B threshold. Your own replays show lasers at |x| ≤ 0.51 and side B at |x| ≥ 0.61.
- **Ruleset drafts** (2024 proposal, Conch): macros banned, at most 16 notches, cardinal snap at most 6 units (about 4.3°). A button may not change the stick. Angles within 20° of an axis may be banned.

## Data (not in git)
- `data/`: profile, characters, app config, logs, backups, and the history, session, health and replay-stat JSON files.
- `exports/`: reports and backups.
- `bin/`: the built exe.

## Open items
- Not tested in game yet: laser assist, steep firefox notch, automatic profile, pivot and firefox drills.
- Ideas not built yet: replay report of accidental side Bs, notch advice from replays, a settings lock, a sound on hotkey, profile compare, daily targets and an L-cancel drill.
