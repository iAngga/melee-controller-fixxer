# Melee Controller Tuner

Fixes stick snapback and tunes an XInput pad (tested on 8BitDo Ultimate 2C) for Slippi Melee.
The real pad is read, filtered, and re-sent as a virtual Xbox 360 pad through ViGEm.

## Run
- Double-click **Melee Tuner** on the Desktop / Start Menu, or `Melee Tuner.pyw` here (no console window).
- First time: `pip install -r requirements.txt` (vgamepad + PySide6), then `powershell -File tools/make_shortcut.ps1` (it also builds `bin\MeleeTuner.exe` with `tools/build_exe.py`, so Task Manager shows "Melee Tuner" instead of "Python").
- In Slippi Dolphin pick the **virtual** XInput slot shown in the status bar, Dead Zone 0%.

## Layout
| Path | What |
|---|---|
| `melee_tuner/` | `gui_qt.py` (Qt UI), `engine.py` (input process), `snapback_filter.py`, `gate.py` (gate + notch presets), `remap_macro.py`, `dolphin.py`, `characters.py`, `trainer.py`, `calibration.py`, `autostart.py`, `laser.py`, `store.py` (history, backup, sessions), `health.py`, `slp.py`, `overlay.py`, `ui_*.py` (window parts); `gui.py` = tkinter fallback |
| `data/characters/` | per-character profiles |
| `data/trainer_history.json` | trainer results per day |
| `data/app.json` | window/tray/overlay/OBS options |
| `data/settings_history.json`, `sessions.json`, `stick_health.json`, `replay_stats.json` | settings versions, play sessions, stick wear, replay numbers |
| `data/backups/` | Dolphin GCPadNew.ini backups |
| `tests/` | unit tests: `python -m unittest discover tests` |
| `data/profile.json` | saved settings (auto-saved on close) |
| `data/logs/tuner.log` | full dated event + change log; `crash.log` for errors |
| `exports/` | reports from **Export report** |
| `tools/` | shortcut maker, exe builder |
| `bin/` | MeleeTuner.exe (renamed pythonw copy, rebuilt by `tools/build_exe.py`) |
| `legacy/` | old CLI version |

## Features
Snapback filter · gate shapes · notch presets (wavedash / shield drop / firefox) · ruleset check ·
character profiles (Back + D-pad) · laser assist (Back + D-pad up) · controller hotkeys (Back + A/B/X/Y/Start) · input trainer with history ·
stick calibration + auto snapback tuner · Slippi replay analysis · OBS input display
(`http://127.0.0.1:8765/`) · in-game overlay · share codes (`MT1:`) · Dolphin config apply + auto sync ·
tray + start with Windows · tournament mode · settings history · one-file backup · play-session summary ·
automatic character profile from Slippi · custom hotkeys · press-to-remap · light shield button · button test ·
stick health · visual notch editor · snapback advice · weekly replay trend.
