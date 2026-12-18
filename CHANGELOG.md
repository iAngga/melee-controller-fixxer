# Changelog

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
