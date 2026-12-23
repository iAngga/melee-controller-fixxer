# Melee Tuner: project context

_Last updated 2026-12-23._

## What this is
A Windows app for playing Super Smash Bros. Melee on Slippi with XInput controllers (tested on the **8BitDo Ultimate 2C** VID 2DC8 / PID 310A, plus presets for Xbox Series/One, Hall-effect pads, DualSense/DS4 via XInput bridge, and generic XInput).

The app reads the real pad through XInput, filters and shapes the stick in exact Melee `1/80` units, and sends the result to Dolphin as a virtual Xbox 360 pad through ViGEm (`vgamepad`). If ViGEmBus is not installed yet on a clean PC, the engine automatically runs in **Live Preview mode** while offering a 1-click SHA-256 verified ViGEmBus installer right on Home.

The owner speaks Indonesian. The UI is in plain, Melee-precise English.

## How it is built
- **Engine** (`melee_tuner/engine.py`): Separate high-priority process at ~1650 Hz. Pre-bound integer setting indices (`SIDX`) + `settings_gen` counter for zero-allocation hot loop, non-blocking ViGEm round-trip probe, cached octagon polygon edges (`gate.py`), and automatic fallback to Live Preview mode (`vigem_ok=0`) when ViGEmBus is absent.
- **GUI** (PySide6 Hardware Instrument design system — Unslop Graphite ramp):
  - `melee_tuner/theme.py`: Graphite tokens, QSS, and interactive `GLOSSARY` tooltips.
  - `melee_tuner/icons.py`: Pure `QPainter` 16×16 stroke-1.5 line icons + flat geometric Shine mark (zero `QtSvg` DLL overhead).
  - `melee_tuner/widgets.py`: Shared widgets + non-overlapping `PadView`, pixel-sampled `GraphView`, `PolarView`, `HistoryChart`.
  - `melee_tuner/gui_qt.py` + mixins `ui_safety.py`, `ui_controller.py`, `ui_stick.py`, `ui_game.py` + `wizard.py` + `overlay.py`.
  - GUI throttles repaints when Slippi Dolphin is in focus (`playing and not isActiveWindow()`) and uses native `QSystemTrayIcon.showMessage()` instead of PowerShell toast subprocesses.
- **Zero-dependency onboarding & drivers**:
  - `melee_tuner/driver.py`: Registry ViGEmBus & HidHide checks (<1 ms), bundled/downloaded official Nefarius v1.22.0 SHA-256 verification, UAC elevated install + hot engine restart.
  - `melee_tuner/controllers.py`: Windows Raw Input USB VID/PID hardware identification + controller family starter presets + double-input advice.
  - `melee_tuner/audio.py`: Synthesized pure-Python PCM WAV cues via `winsound.SND_MEMORY | SND_ASYNC`.
  - `melee_tuner/dolphin.py`: Auto-detects standard Slippi/Dolphin configs, Slippi Launcher `Settings` custom paths, and manual folder browse + `port_status()`.
- **Packaging & Release**:
  - `tools/MeleeTuner.spec`: Slim PyInstaller spec excluding unused Qt modules & translations.
  - `tools/MeleeTuner.iss`: One-click Inno Setup 6 Windows installer that checks/installs ViGEmBus automatically.
  - `tools/build_release.py`: Local & CI build orchestrator (`--portable`, `--installer`, `--all`).
  - Writable base resolver in `Melee Tuner.pyw` and `gui_qt.py`: portable builds keep `data/` next to the exe (`portable.flag`); `Program Files` installs store data in `%APPDATA%\Melee Tuner`.
  - `.github/workflows/release.yml`: Publishes BOTH `MeleeTuner-Setup.exe` and `MeleeTuner-Portable-windows.zip`.

## Features
- **Setup Readiness & Multi-Controller**: 1-click Setup checklist on Home, hardware auto-detection, controller presets, 1-click ViGEmBus install, HidHide status.
- **Snapback filter & Gate/Notches**: Rebound filter + LeakDetector + 10/20-flick tuner + post-game advisor + GC octagon/square/circle gate + visual notch editor (4-quadrant custom indicator).
- **Melee Lab Practice & Replay Advisor**:
  - 8 60 Hz drills: Wavedash, Shield drop, Dashback, **L-cancel** (light press vs 40f tech lockout), **Ledgedash** (drop->jump, jump->AD, 23u check), Pivot laser, Firefox angle, Tilt/smash.
  - Daily practice targets with live progress bars.
  - Slippi `.slp` Replay Advisor + Fox/Falco accidental Side-B report (verified states `341/344` laser vs `347/350` Side-B, `178/179 -> 244/233` shield drop vs spotdodge) with 1-click legal fixes.
- **Tournament safety & QoL**: Tournament mode (strictly enforced across Simple & Pro controls), **Settings Lock** (freezes sliders/presets/notches/hotkeys), synthesized audio cues, character auto-switch (async connect-code lookup), settings history, single-zip backup, OBS display, Graphite HUD overlay.

## Facts that were checked
- **Melee units**: `1/80` (`0.0125`). Deadzone `0.2875` (`23u`) per axis. Smash/dash `0.80` (`64u`). UCF shield drop `-54u` (`-0.675`).
- **Specials** (doldecomp `ftCo_SpecialAir.c` & `ftFx`): Fox/Falco internal IDs `1` and `22`; Neutral-B start `341` (ground) / `344` (air); Side-B start `347` (ground) / `350` (air); side-B threshold `|x| >= 0.6`.
- **Shield drop / spotdodge**: `GuardOn` (`178`) / `Guard` (`179`) -> `Pass` (`244`) vs `EscapeN` (`233`).
- **L-cancel** (SmashWiki): 7-frame window before landing; digital press triggers 40-frame tech lockout while analog light press (`>= 43/255 ≈ 0.17`) or Z does not.

## Open items
- Real-hardware in-game verification on non-8BitDo controllers (Xbox Series, DualSense via DS4Windows).
- Optional future ideas: input record & playback, two-controller support, profile diff comparison UI.
