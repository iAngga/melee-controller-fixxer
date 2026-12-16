"""Builds bin\\MeleeTuner.exe so Task Manager shows "Melee Tuner" instead of "Python".

It is a copy of this Python's pythonw.exe with its own name, description and icon. The
copy runs the installed Python (stdlib and site-packages are found through MeleeTuner._pth),
so nothing is bundled and no package is installed. Rerun after upgrading Python.

    python tools\\build_exe.py
"""
import ctypes
import os
import shutil
import struct
import sys
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin")
EXE = os.path.join(BIN, "MeleeTuner.exe")
ICO = os.path.join(BIN, "MeleeTuner.ico")
NAME = "Melee Tuner"
VERSION = (1, 0, 0, 0)

RT_ICON, RT_GROUP_ICON, RT_VERSION = 3, 14, 16
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.BeginUpdateResourceW.restype = wintypes.HANDLE
k32.BeginUpdateResourceW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL]
k32.UpdateResourceW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, wintypes.WORD,
                                ctypes.c_void_p, wintypes.DWORD]
k32.EndUpdateResourceW.argtypes = [wintypes.HANDLE, wintypes.BOOL]
k32.LoadLibraryExW.restype = wintypes.HMODULE
k32.LoadLibraryExW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD]
k32.FreeLibrary.argtypes = [wintypes.HMODULE]
ENUMNAME = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
ENUMLANG = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p,
                              wintypes.WORD, ctypes.c_void_p)
k32.EnumResourceNamesW.argtypes = [wintypes.HMODULE, ctypes.c_void_p, ENUMNAME, ctypes.c_void_p]
k32.EnumResourceLanguagesW.argtypes = [wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, ENUMLANG,
                                       ctypes.c_void_p]


def existing(path, rtype):
    """[(name_id, lang)] of integer-named resources of one type."""
    out = []
    h = k32.LoadLibraryExW(path, None, 0x2)  # LOAD_LIBRARY_AS_DATAFILE
    if not h:
        raise ctypes.WinError(ctypes.get_last_error())

    def on_lang(_h, _t, name, lang, _p):
        out.append((name, lang))
        return True

    def on_name(_h, _t, name, _p):
        if name and name < 0x10000:  # integer ids only (pythonw uses those)
            k32.EnumResourceLanguagesW(h, rtype, name, ENUMLANG(on_lang), None)
        return True

    k32.EnumResourceNamesW(h, rtype, ENUMNAME(on_name), None)
    k32.FreeLibrary(h)
    return out


def pad4(b):
    return b + b"\0" * (-len(b) % 4)


def block(key, value=b"", wtype=1, children=b"", value_len=None):
    """One VS_VERSIONINFO-style node: header, key, padding, value, padding, children."""
    head_key = pad4(struct.pack("<HHH", 0, 0, 0) + (key + "\0").encode("utf-16-le"))
    body = pad4(head_key + value) + children
    vlen = value_len if value_len is not None else len(value)
    return pad4(struct.pack("<HHH", len(body), vlen, wtype) + body[6:])


def string(key, val):
    v = (val + "\0").encode("utf-16-le")
    return block(key, v, 1, value_len=len(v) // 2)


def version_info():
    ms = (VERSION[0] << 16) | VERSION[1]
    ls = (VERSION[2] << 16) | VERSION[3]
    fixed = struct.pack("<13L", 0xFEEF04BD, 0x00010000, ms, ls, ms, ls, 0x3F, 0, 0x4, 0x1, 0, 0, 0)
    vs = ".".join(map(str, VERSION))
    strings = b"".join(string(k, v) for k, v in (
        ("CompanyName", "Melee Tuner"), ("FileDescription", NAME), ("FileVersion", vs),
        ("InternalName", "MeleeTuner"), ("OriginalFilename", "MeleeTuner.exe"),
        ("ProductName", NAME), ("ProductVersion", vs),
        ("Comments", f"Python {sys.version.split()[0]} runtime")))
    table = block("040904B0", children=strings)
    sfi = block("StringFileInfo", children=table)
    var = block("Translation", struct.pack("<HH", 0x0409, 0x04B0), 0)
    vfi = block("VarFileInfo", children=var)
    return block("VS_VERSION_INFO", fixed, 0, children=sfi + vfi)


def make_icon():
    """Render the app's own shine icon (gui_qt.app_icon) to PNG frames."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication
    sys.path.insert(0, ROOT)
    app = QApplication.instance() or QApplication(["build"])  # noqa: F841 (needed for pixmaps)
    from melee_tuner.gui_qt import shine_pixmap
    frames = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        shine_pixmap(size).save(buf, "PNG")
        frames.append((size, bytes(buf.data())))
    return frames


def ico_file(frames):
    head = struct.pack("<HHH", 0, 1, len(frames))
    off = 6 + 16 * len(frames)
    dirs, data = b"", b""
    for size, png in frames:
        s = 0 if size >= 256 else size
        dirs += struct.pack("<BBBBHHLL", s, s, 0, 0, 1, 32, len(png), off + len(data))
        data += png
    return head + dirs + data


def main():
    base = os.path.dirname(sys.executable)
    src = os.path.join(base, "pythonw.exe")
    ver = f"python{sys.version_info.major}{sys.version_info.minor}"
    os.makedirs(BIN, exist_ok=True)
    shutil.copy2(src, EXE)
    for dll in (f"{ver}.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        if os.path.exists(os.path.join(base, dll)):
            shutil.copy2(os.path.join(base, dll), BIN)
    # The copy has no Lib next to it: point it at the installed Python.
    with open(os.path.join(BIN, "MeleeTuner._pth"), "w", encoding="utf-8") as f:
        f.write("\n".join([os.path.join(base, f"{ver}.zip"), os.path.join(base, "DLLs"),
                           os.path.join(base, "Lib"), base,
                           os.path.join(base, "Lib", "site-packages"), ROOT, "import site", ""]))

    frames = make_icon()
    with open(ICO, "wb") as f:
        f.write(ico_file(frames))

    old_ver = existing(EXE, RT_VERSION)
    old_grp = existing(EXE, RT_GROUP_ICON)
    old_ico = existing(EXE, RT_ICON)
    h = k32.BeginUpdateResourceW(EXE, False)
    if not h:
        raise ctypes.WinError(ctypes.get_last_error())
    ok = True
    for rtype, items in ((RT_VERSION, old_ver), (RT_GROUP_ICON, old_grp), (RT_ICON, old_ico)):
        for name, lang in items:   # delete pythonw's own version info and icons
            ok &= bool(k32.UpdateResourceW(h, rtype, name, lang, None, 0))
    vi = version_info()
    ok &= bool(k32.UpdateResourceW(h, RT_VERSION, 1, 0x0409, vi, len(vi)))
    grp = struct.pack("<HHH", 0, 1, len(frames))
    for i, (size, png) in enumerate(frames, start=1):
        ok &= bool(k32.UpdateResourceW(h, RT_ICON, i, 0x0409, png, len(png)))
        s = 0 if size >= 256 else size
        grp += struct.pack("<BBBBHHLH", s, s, 0, 0, 1, 32, len(png), i)
    ok &= bool(k32.UpdateResourceW(h, RT_GROUP_ICON, 1, 0x0409, grp, len(grp)))
    if not k32.EndUpdateResourceW(h, not ok):
        raise ctypes.WinError(ctypes.get_last_error())
    if not ok:
        raise SystemExit("Updating resources failed; exe left unchanged.")
    print(f"Built {EXE}")


if __name__ == "__main__":
    main()
