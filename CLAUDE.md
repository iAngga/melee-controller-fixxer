# CLAUDE.md

Read `CONTEXT.md` first. It explains what the app does and why.

## Commands
- Tests: `python -m unittest discover -s tests` (all must pass before a commit).
- Run the app: the Desktop shortcut "Melee Tuner", or `bin\MeleeTuner.exe "Melee Tuner.pyw"`.
- Rebuild the exe and shortcuts after a Python upgrade: `powershell -File tools/make_shortcut.ps1`.

## Rules
- **Talk to the user in Indonesian.** UI text, code comments and commit messages are in English.
- **Commit every change** with a short message.
- **Never touch the user's real files from tests or smoke scripts.** That covers `data/`, `%APPDATA%\Slippi Launcher\...\GCPadNew.ini` and `data/logs/tuner.log`. In GUI smoke tests:
  - patch `gui_qt.APPCFG`, `LOGFILE`, `DATA`, `PROFILE` and `EXPORTS` to a temp folder;
  - stub `dolphin.found_configs` and `dolphin.dolphin_running`;
  - stub `Main.start_engine`;
  - give `ACTIVATE_PIPE` its own name.
- **Before restarting the app**, check that Slippi Dolphin is not running. If it is, ask the user, because a restart drops the virtual pad mid-game.
- **To restart**: run `taskkill /IM MeleeTuner.exe`, then force-stop only the `MeleeTuner` processes under this folder, then open the Desktop shortcut.
- **Keep the engine loop light.** Nothing that blocks belongs in `engine.py`. GUI timers run at 16 ms (fast) and 33 ms; poll slow things every second or more.
- **Do not download Nintendo assets.** Draw icons yourself.
- **Never enable USB overclocking (hidusbf).** It needs driver signature enforcement turned off.
- **Mark tournament-illegal features as such**, in the UI and in `legality.py`.
- Melee facts in code need a source: doldecomp, SmashWiki, or the user's own replays.

## Layout
- `melee_tuner/engine.py`: input process and `SETTINGS`. To add a setting, give its default, min, max and label here.
- `gui_qt.py`: window, `QSS`, shared widgets (`card`, `label`, `button`, `WrapCheck`, `HistoryChart`).
- Mixins on the main window:
  - `ui_safety.py`: tournament mode, history, backup, sessions.
  - `ui_controller.py`: hotkeys, press-to-remap, light shield, button test.
  - `ui_stick.py`: notch editor, stick health, snapback advice.
  - `ui_game.py`: replays, automatic profile, overlay options.
- Logic without Qt, so it can be unit tested: `gate.py`, `laser.py`, `trainer.py`, `store.py`, `health.py`, `slp.py`, `remap_macro.py`, `snapback_filter.py`.
