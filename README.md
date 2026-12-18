# Melee Tuner

Fixes stick snapback and tunes an XInput controller for **Super Smash Bros. Melee** on **Slippi**. Tested on the 8BitDo Ultimate 2C.

The app reads your real pad, filters and shapes the input, and sends it to Dolphin as a **virtual Xbox 360 pad**.

![Home page with the live controller view](docs/screenshots/0_home.png)

| Tuning | Practice |
|---|---|
| ![Tuning](docs/screenshots/2_tuning.png) | ![Practice](docs/screenshots/4_practice.png) |

## Features
- **Snapback filter**: blocks the stick's rebound after a fast release; a real flick still passes at once. Calibration wizard and automatic tuner.
- **Gate and notches**: circle, GameCube octagon or square gate; notches for max/min wavedash, shield drop, low and steep firefox, or your own angle. Drag notches in the visual editor.
- **Laser assist** for Falco and Fox: B gives a laser even with the stick pushed sideways. **Not tournament legal.**
- **Remap** in GameCube names, press-to-remap, light-shield button, hotkeys on the controller (Back + button), button test.
- **Character profiles** that switch by themselves with the character you pick in Slippi. Share them as a file or an `MT1:` code.
- **Tournament mode** turns off everything that is not legal; the **ruleset check** shows what breaks the rules.
- **Practice**: input trainer (wavedash, shield drop, tilt/smash, dashback, pivot laser, firefox angle) with daily history; Slippi replay analysis with a weekly trend.
- **Controller care**: stick health (drift and reach per day), snapback advice from the log.
- **Dolphin**: sets up `GCPadNew.ini` with a backup and keeps it in sync with the virtual slot.
- **Streaming**: OBS input display at `http://127.0.0.1:8765/`, overlay over the game.
- Settings history with restore, one-file backup, play-session summary, tray, start with Windows.

## Install
1. Install **[ViGEmBus](https://github.com/nefarius/ViGEmBus/releases)** (the virtual pad driver).
2. Download `MeleeTuner-windows.zip` from **[Releases](../../releases)**, unzip it anywhere, and run `MeleeTuner.exe`.
3. Follow the setup wizard. In Slippi Dolphin pick the **virtual** XInput slot shown in the status bar (or click **Apply to Dolphin**), Dead Zone 0%.

Settings, profiles and logs are saved in `data/` next to the exe.

## Technical notes
```
real pad (XInput) ─► engine process ─► virtual Xbox 360 pad (ViGEm) ─► Slippi Dolphin
                     snapback filter → deadzone/cardinal snap → reach gain → gate → notches
                     → laser assist → remap, light shield, macros → hotkey mask
```

- The **engine** (`melee_tuner/engine.py`) runs in its own process at about 1650 Hz, so the window never slows input. It shares settings, state and a 2-second history at 1 ms with the window through `multiprocessing` shared memory, and exits if the window dies.
- **Melee units** are 1/80 of the stick range. Deadzone 0.2875 (23 units) per axis; smash and dash at 0.8.
- **Notches** only change the angle and keep the distance. Wavedash notches put Y or X at 25 units, shield drop at Y 54 units (the UCF value).
- **Laser assist** keeps |x| below the side-B threshold (0.6) for 50 ms around a B press. Side B still comes out when the stick is held fully for 0.3 s or LB is held. In the game only the frame B is pressed matters (doldecomp `ftCo_SpecialAir.c`).
- The **snapback filter** blocks a rebound to the other side for a short window after a fast release. A value held far out for 12 ms counts as deliberate.
- The **automatic profile** finds you by the connect code that appears most in your replays, then follows the character you pick.
- Everything that can be unit tested lives outside Qt: `gate.py`, `laser.py`, `trainer.py`, `store.py`, `health.py`, `slp.py`, `remap_macro.py`, `snapback_filter.py`.

## Run from source
Easiest: double-click **`run.bat`**. It checks Python, installs the packages if any are missing, checks that ViGEmBus is installed, then starts the app.

By hand:
Needs Python 3.11+ and ViGEmBus.

```powershell
pip install -r requirements.txt
python -m unittest discover -s tests
pythonw "Melee Tuner.pyw"
```

`powershell -File tools/make_shortcut.ps1` builds `bin/MeleeTuner.exe` (a renamed `pythonw` with the app icon, so Task Manager shows "Melee Tuner") and adds Desktop and Start Menu shortcuts.

## Release
Push a tag and GitHub Actions tests, builds and publishes the zip on the Releases page, with the notes from `CHANGELOG.md`:

```powershell
git tag v0.1.1
git push origin v0.1.1
```

| Path | What |
|---|---|
| `melee_tuner/engine.py` | input process and settings |
| `melee_tuner/gui_qt.py`, `ui_*.py` | window and pages |
| `melee_tuner/snapback_filter.py`, `gate.py`, `laser.py`, `remap_macro.py` | input logic |
| `melee_tuner/trainer.py`, `slp.py`, `health.py`, `store.py` | practice, replays, stick health, history |
| `melee_tuner/dolphin.py` | Dolphin config |
| `tests/` | unit tests |
| `.github/workflows/release.yml` | release build |
| `legacy/` | old command-line version |

## License
MIT, see [LICENSE](LICENSE). ViGEmBus is installed separately and has its own license.
