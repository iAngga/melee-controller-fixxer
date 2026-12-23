---
name: windows-packaging
description: >-
  Build, optimize, and package Melee Tuner for zero-dependency Windows distribution:
  slim PyInstaller bundle, Inno Setup one-click installer with ViGEmBus driver setup,
  and GitHub Actions dual release pipeline (Setup .exe + Portable .zip).
---

# Melee Tuner Windows Packaging

## Goals
Non-tech-savvy Windows players on a clean PC (no Python, no VC++, no ViGEmBus) must be able to install and run Melee Tuner with minimal friction:
1. **Windows Setup Installer (`MeleeTuner-Setup.exe`)**: Built via Inno Setup (`tools/MeleeTuner.iss`). Detects ViGEmBus (`HKLM\SYSTEM\CurrentControlSet\Services\ViGEmBus`) and installs it automatically if missing, creates Start Menu and optional Desktop shortcuts, and launches cleanly.
2. **Portable Release (`MeleeTuner-Portable-windows.zip`)**: Self-contained slim PyInstaller directory (`tools/MeleeTuner.spec`). Stores `data/` next to `MeleeTuner.exe` and uses the in-app 1-click ViGEmBus fixer if the driver is not yet installed.
3. **Source Bootstrapper (`run.bat`)**: Detects Python/winget, uses a local `.venv`, installs requirements, and launches even without ViGEmBus so Preview Mode and the in-app driver fixer work immediately.

## Bundle Size Optimization
In `tools/MeleeTuner.spec`, exclude unused PySide6/Qt modules and stdlib bloat (`QtWebEngine*`, `QtQuick*`, `QtQml*`, `Qt3D*`, `QtSql`, `QtMultimedia*`, `QtPdf*`, `QtSensors`, `QtBluetooth`, `QtPositioning`, `QtTest`, `tkinter`, `unittest`, `pydoc`) and strip unnecessary Qt translation packs. Keep `QtCore`, `QtGui`, `QtWidgets`, `QtNetwork` (for `QLocalServer`), and `QtSvg` (if used, or pure `QPainter` vector icons for zero extra DLLs!).

## Build Commands
```powershell
# 1. Build slim portable app
python tools/build_release.py --portable

# 2. Build portable + Inno Setup installer (requires ISCC.exe)
python tools/build_release.py --all
```

## CI Notes
- Always set `VGAMEPAD_SKIP_VIGEMBUS_INSTALL=true` when running `pip install vgamepad` in headless CI so its post-install hook does not spawn an interactive installer.
- Verify ViGEmBus installer URL/SHA-256 against official `nefarius/ViGEmBus` GitHub releases (`v1.22.0`).
