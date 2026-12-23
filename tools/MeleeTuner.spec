# -*- mode: python ; coding: utf-8 -*-
"""Slim PyInstaller spec for Melee Tuner.

Excludes unused PySide6/Qt modules, QML/WebEngine/PDF/Multimedia stacks, and heavy Qt
translations to minimize download size and speed up cold launch on clean Windows PCs.
"""
import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ICON = os.path.join(ROOT, "build", "app.ico")

# Collect vgamepad files & ViGEmClient.dll without importing vgamepad (avoids VIGEM_ERROR_BUS_NOT_FOUND on build hosts)
vg_datas = collect_data_files("vgamepad", include_py_files=True)
vg_bins = collect_dynamic_libs("vgamepad")
vg_hidden = [
    "vgamepad",
    "vgamepad.api",
    "vgamepad.win",
    "vgamepad.win.vigem_client",
    "vgamepad.win.virtual_gamepad",
]

EXCLUDES = [
    # Heavy unused PySide6 modules
    "PySide6.QtWebEngine", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
    "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQuickControls2", "PySide6.QtQuick3D",
    "PySide6.QtQml", "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic", "PySide6.Qt3DExtras", "PySide6.Qt3DAnimation",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtSql", "PySide6.QtSvg", "PySide6.QtSvgWidgets",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtPrintSupport",
    "PySide6.QtSensors", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtLocation",
    "PySide6.QtNfc", "PySide6.QtSerialPort", "PySide6.QtSerialBus", "PySide6.QtTest",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs",
    "PySide6.QtWebSockets", "PySide6.QtWebChannel", "PySide6.QtDesigner", "PySide6.QtHelp",
    "PySide6.QtStateMachine", "PySide6.QtScxml", "PySide6.QtRemoteObjects", "PySide6.QtHttpServer",
    "PySide6.QtTextToSpeech", "PySide6.QtSpatialAudio", "PySide6.QtUiTools", "PySide6.QtXml",
    # Unused stdlib / dev packages
    "tkinter", "_tkinter", "unittest", "pydoc", "doctest", "test", "pip", "setuptools", "wheel",
    "distutils", "ensurepip", "idlelib", "lib2to3", "turtle", "turtledemo",
]

a = Analysis(
    [os.path.join(ROOT, "Melee Tuner.pyw")],
    pathex=[ROOT],
    binaries=vg_bins,
    datas=vg_datas,
    hiddenimports=vg_hidden + ["melee_tuner.wizard", "melee_tuner.driver", "melee_tuner.controllers", "melee_tuner.audio"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=1,
)

# Strip unused Qt DLLs, software OpenGL fallback, and non-English translation packs
DROP_BIN_SUBSTR = (
    "opengl32sw.dll",
    "d3dcompiler_",
    "qt6quick", "qt6qml", "qt6pdf", "qt6svg", "qt6opengl", "qt6virtualkeyboard",
    "qt6multimedia", "qt6sql", "qt6web", "qt63d", "qt6printsupport", "qt6dbus",
    "qt6shadertools", "qt6labs",
    "vgamepad\\win\\vigem\\install\\",   # vgamepad ships an older unsigned/duplicate setup; we handle ViGEmBus v1.22.0 cleanly
)
DROP_DATA_SUBSTR = (
    "pyside6\\translations\\",
    "pyside6/translations/",
    "pyside6\\qml\\",
    "pyside6/qml/",
    "vgamepad\\win\\vigem\\install\\",
    "vgamepad/win/vigem/install/",
)

a.binaries = [b for b in a.binaries if not any(s in b[0].lower() or s in b[1].lower() for s in DROP_BIN_SUBSTR)]
a.datas = [d for d in a.datas if not any(s in d[0].lower() or s in d[1].lower() for s in DROP_DATA_SUBSTR)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MeleeTuner",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=ICON if os.path.exists(ICON) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="MeleeTuner",
)
