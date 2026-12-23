# Melee Tuner

Real-time snapback filter, GameCube octagon gate, virtual Melee notches, and frame-accurate practice instrument for **Super Smash Bros. Melee** on **Slippi**. Works with any Windows XInput controller (8BitDo Ultimate 2C, Xbox Series/One, Hall-effect pads, or DS4/DualSense via XInput bridge).

The app reads your physical pad in a dedicated 1650 Hz engine process, filters and shapes the stick in exact Melee `1/80` units, and outputs a **virtual Xbox 360 pad** to Slippi Dolphin.

![Home page with live controller instrument and oscilloscope](docs/screenshots/0_home.png)

| Tuning | Practice & Daily Targets |
|---|---|
| ![Tuning](docs/screenshots/2_tuning.png) | ![Practice](docs/screenshots/4_practice.png) |

| Clean-PC Live Preview & 1-Click Driver Fixer | Replay Advisor & Accidental Side-B Report |
|---|---|
| ![Live Preview](docs/screenshots/0b_preview.png) | ![Replay Advisor](docs/screenshots/4b_replays.png) |

## Install (Zero Dependencies — No Python Needed)

### Recommended: One-Click Windows Installer
1. Download **`MeleeTuner-Setup.exe`** from **[Releases](../../releases)** and run it.
2. The installer automatically checks for **ViGEmBus** (the virtual controller driver) and installs it if missing, then creates your Start Menu / Desktop shortcuts.
3. Launch **Melee Tuner** and follow the Setup checklist on Home (`Driver -> Controller -> Sync Slippi Dolphin`).

### Portable Zip
1. Download **`MeleeTuner-Portable-windows.zip`** from **[Releases](../../releases)**, unzip anywhere, and run `MeleeTuner.exe`.
2. If ViGEmBus is not installed yet, Melee Tuner opens immediately in **Live Preview mode** (so your live stick, calibration, and trainer already work) with a **1-click Install ViGEmBus** button right on Home — no restart needed.
3. Settings, profiles, and logs stay inside `data/` next to `MeleeTuner.exe` (installed builds under `Program Files` automatically store user data in `%APPDATA%\Melee Tuner`).

## Features
- **Zero-friction setup**: One-click ViGEmBus installer (SHA-256 verified official Nefarius v1.22.0), Live Preview mode without driver, multi-controller hardware presets (8BitDo Ultimate 2C, Xbox Series/One, Hall-effect pads, DualSense/DS4, Generic XInput), custom Slippi/Dolphin folder browser, and HidHide double-input check.
- **Snapback filter**: Blocks spring rebounds after fast releases while passing intentional flicks immediately; includes 10/20-flick automatic tuner and post-game leak advisor.
- **Gate & Melee notches**: Circle, GameCube octagon (`56u, 56u` = `0.70`), or square gate; angle-only virtual notches for max wavedash (`Y 25u`), min wavedash (`X 25u`), UCF shield drop (`Y -54u`), low & steep Firefox (`X 25u`), and custom angles (`30.47°` B0XX) with drag-and-drop visual editor.
- **Simple & Pro modes**: Goal-oriented presets for quick play, or full `1/80` unit sliders with interactive Melee glossary tooltips.
- **Tournament safety**: One-click Tournament mode, live Ruleset check (2024 proposal & Conch drafts), **Settings Lock** (freezes all tuning against accidental bumps mid-set), settings history snapshots, and single-file zip backup.
- **Practice & Slippi Replay Lab**:
  - **8 live 60 Hz drills**: Wavedash, Shield drop, Dashback, **L-cancel** (light-press vs 40f digital tech lockout), **Ledgedash** (drop->jump & jump->airdodge timing + 23u angle), Pivot laser, Firefox angle, Tilt/smash.
  - **Daily practice targets** with live progress bars and daily trend charts.
  - **Slippi `.slp` Replay Advisor & Accidental Side-B report**: flags flat wavedashes, spotdodge misses, and brief/snapback Spacie Side-Bs with 1-click legal fixes.
- **QoL & Streaming**: Auto-switching character profiles, synthesized non-blocking audio cues on hotkeys/profile switch, press-to-remap in GameCube names, dedicated light-shield button, in-game HUD overlay, and OBS Browser Source (`http://127.0.0.1:8765/`).

## Technical notes
```
real pad (XInput) ─► 1650 Hz engine process (zero-alloc loop) ─► virtual Xbox 360 pad (ViGEm) ─► Slippi Dolphin
                     snapback filter → deadzone/cardinal snap → reach gain → gate → notches
                     → remap, light shield, macros → hotkey mask → laser assist
```

- **Melee units**: `1u = 1/80 = 0.0125`. Per-axis deadzone `23u` (`0.2875`); dash/smash `64u` (`0.80`); Dolphin radius `63` (`round(80/127*100)`) with dead zone `0`.
- **Performance**: Cached integer setting indices + generation counter in `engine.py`, non-blocking ViGEm round-trip probe, pixel-step oscilloscope sampling, and automatic GUI background throttling while Slippi Dolphin is in focus.
- **Pure-Python unit tests**: All input math, filters, drills, replay analysis, driver checks, and controller detection live outside Qt and run via `python -m unittest discover -s tests`.

## Run from source
Double-click **`run.bat`** — it checks Python (offering automatic `winget` install if missing), creates an isolated `.venv`, installs dependencies, and launches immediately.

Manual commands:
```powershell
pip install -r requirements.txt
python -m unittest discover -s tests -v
pythonw "Melee Tuner.pyw"
```

Build slim Portable zip & Inno Setup installer:
```powershell
python tools/build_release.py --all --version 0.2.0
```

## Release
Push a version tag (`git tag v0.2.0 && git push origin v0.2.0`) and GitHub Actions tests, builds both `MeleeTuner-Setup.exe` and `MeleeTuner-Portable-windows.zip`, and publishes the release using notes from `CHANGELOG.md`.

## License
MIT, see [LICENSE](LICENSE). ViGEmBus is developed by Nefarius Software Solutions and distributed under its own license.
