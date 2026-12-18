@echo off
rem Start Melee Tuner from source. Installs what is missing first, then runs the app.
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Get Python 3.11 or newer from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" in the installer.
  pause
  exit /b 1
)

python -c "import PySide6, vgamepad" >nul 2>nul
if errorlevel 1 (
  echo Installing Python packages...
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Package install failed.
    pause
    exit /b 1
  )
)

sc query ViGEmBus >nul 2>nul
if errorlevel 1 (
  echo ViGEmBus, the virtual controller driver, is not installed.
  echo Install it from https://github.com/nefarius/ViGEmBus/releases then run this file again.
  start "" https://github.com/nefarius/ViGEmBus/releases
  pause
  exit /b 1
)

start "" pythonw "Melee Tuner.pyw"
