@echo off
rem Zero-friction launcher for running Melee Tuner from source on a clean Windows PC.
rem Auto-installs Python via winget if missing, isolates packages inside .venv, and opens the app
rem immediately (even without ViGEmBus, using Live Preview + the 1-click in-app driver installer).
setlocal EnableExtensions
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && (py -3 --version >nul 2>nul && set "PY=py -3")
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)

if not defined PY (
  echo.
  echo Python 3 is not installed on this PC yet.
  echo Tip: Non-technical users can download MeleeTuner-Setup.exe from GitHub Releases
  echo      to install without Python at all.
  echo.
  where winget >nul 2>nul
  if not errorlevel 1 (
    choice /C YN /M "Install Python 3.13 automatically using Windows winget now"
    if not errorlevel 2 (
      winget install -e --id Python.Python.3.13 --accept-package-agreements --accept-source-agreements
      echo.
      echo Python installation finished. Close and double-click run.bat again to launch Melee Tuner.
      pause
      exit /b 0
    )
  )
  echo Opening Python download page...
  start "" https://www.python.org/downloads/
  echo Tick "Add python.exe to PATH" in the installer, then double-click run.bat again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Setting up isolated Python environment (.venv)...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Could not create .venv. Falling back to system Python.
    goto :use_sys
  )
)

set "VENV_PY=.venv\Scripts\python.exe"
set "VENV_PYW=.venv\Scripts\pythonw.exe"
"%VENV_PY%" -c "import PySide6, vgamepad" >nul 2>nul
if errorlevel 1 (
  echo Installing Melee Tuner packages into .venv...
  set "VGAMEPAD_SKIP_VIGEMBUS_INSTALL=true"
  "%VENV_PY%" -m pip install --upgrade pip --quiet
  "%VENV_PY%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Package install failed. Check your internet connection and retry.
    pause
    exit /b 1
  )
)

start "" "%VENV_PYW%" "Melee Tuner.pyw"
exit /b 0

:use_sys
%PY% -c "import PySide6, vgamepad" >nul 2>nul
if errorlevel 1 (
  echo Installing Melee Tuner packages...
  set "VGAMEPAD_SKIP_VIGEMBUS_INSTALL=true"
  %PY% -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Package install failed.
    pause
    exit /b 1
  )
)
start "" pythonw "Melee Tuner.pyw"
exit /b 0
