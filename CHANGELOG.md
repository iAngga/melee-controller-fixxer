# Changelog

## v0.2.0 - 2026-12-23

### Added
- **Hardware Instrument UI Redesign (Unslop)**: Rebuilt the PySide6 interface in a calm Graphite neutral ramp with GameCube hardware accents reserved for the live controller instrument, uniform 16px vector icons, flat geometric Shine emblem, non-overlapping Melee `1/80` coordinate telemetry, and interactive Melee glossary tooltips across Simple & Pro modes.
- **Zero-Dependency Onboarding & Live Preview**: App now runs immediately in Live Preview mode when ViGEmBus is not installed (instead of halting on `VIGEM_ERROR_BUS_NOT_FOUND`), with a 1-click SHA-256 verified ViGEmBus installer right on Home that hot-starts the virtual pad without restarting the app.
- **One-Click Windows Installer**: Added slim PyInstaller spec (`tools/MeleeTuner.spec`), Inno Setup 6 installer (`tools/MeleeTuner.iss`) with automatic ViGEmBus setup, writable `%APPDATA%` fallback for `Program Files` installs, upgraded `run.bat` with `winget` Python helper & `.venv`, and dual-release GitHub Actions (`MeleeTuner-Setup.exe` + `MeleeTuner-Portable-windows.zip`).
- **Multi-Controller & Smart Dolphin Discovery**: Added USB/HID hardware detection + presets (8BitDo Ultimate 2C, Xbox Series/One, Hall-effect pads, DualSense/DS4, Generic XInput), HidHide double-input status, Slippi Launcher custom path detection, and manual Dolphin folder browse.
- **Melee Lab Features**:
  - Slippi Replay Advisor & Fox/Falco accidental Side-B report with 1-click legal fixes.
  - New **L-cancel** (light press vs 40f digital tech lockout) and **Ledgedash** trainer drills + **Daily practice targets**.
  - **Settings Lock** to freeze all tuning controls during tournament sets.
  - Synthesized non-blocking **audio cues** (`winsound`) on hotkeys, lock toggles, and profile switches.

### Changed
- **Performance Optimization**: Zero-allocation pre-indexed settings + generation counter in `engine.py`, non-blocking ViGEm round-trip probe, cached octagon polygon math in `gate.py`, pixel-step oscilloscope sampling in `GraphView`, GUI background throttling while Slippi Dolphin is in focus, and native Qt tray notifications replacing PowerShell toast subprocesses.

### Fixed
- Setup wizard no longer overwrites the previous character profile when creating a new main character, and guards against `vslot < 0` in Preview mode.
- Stick health day rollover no longer carries yesterday's reach peak into a new day, and profile switches/hotkeys properly reset the snapback leak advisor window.
- Tournament mode strictly blocks re-enabling banned features in Pro mode; backup restore reloads sessions, replay stats, health, hotkeys, and lock state.
- Slippi auto-profile connect-code discovery now runs off the GUI thread.
- Live `vigem_connect` probe now detects broken/outdated pre-1.22 ViGEmBus installs (missing PnP bus device) and performs clean silent MSI uninstall + reinstall via `/exenoui /qn`.
- Setup checklist now flags Dolphin Port 1 configs stuck at default `Radius 100` or non-zero `Dead Zone` as needing tuning, and warns if Dolphin is still open when applying.

## v0.1.1 - 2026-12-18

### Fixed
- Release build no longer hangs: the ViGEmBus installer of `vgamepad` is skipped in CI.

### Added
- MIT license.

## v0.1.0 - 2026-12-18

First public release.

### Added
- Snapback filter with leak detection by rebound shape, calibration wizard and automatic snapback tuner.
- Gate shapes and notches: max/min wavedash, shield drop, low and steep firefox, custom angle; visual notch editor.
- Laser assist for Falco and Fox (not tournament legal).
- Remap in GameCube names, press-to-remap, light-shield button, custom controller hotkeys, button test.
- Character profiles that switch with the character picked in Slippi; share as file or `MT1:` code.
- Tournament mode, ruleset check, settings history with restore, one-file backup, play-session summary.
- Input trainer (wavedash, shield drop, tilt/smash, dashback, pivot laser, firefox angle) with daily history.
- Slippi replay analysis with a weekly trend; stick health and snapback advice.
- Dolphin `GCPadNew.ini` setup with backup and automatic slot sync.
- OBS input display, in-game overlay with input history, tray and start with Windows.
- Windows release build (GitHub Actions).

### Changed
- Release builds keep `data/` next to the exe; the reconnect probe and autostart work from the exe.
