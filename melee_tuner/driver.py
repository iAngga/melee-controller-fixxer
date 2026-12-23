"""Windows driver helpers: detect and install ViGEmBus (virtual Xbox 360 pad) and detect HidHide.

All checks use the Windows Registry first (<1 ms, zero subprocesses) and gracefully return False
on non-Windows platforms. Downloads verify SHA-256 against the official Nefarius release before
launching elevated UAC setup.
"""
import ctypes
import hashlib
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

VIGEM_VERSION = "1.22.0"
VIGEM_FILENAME = "ViGEmBus_1.22.0_x64_x86_arm64.exe"
VIGEM_URL = (
    "https://github.com/nefarius/ViGEmBus/releases/download/"
    f"v{VIGEM_VERSION}/{VIGEM_FILENAME}"
)
VIGEM_SHA256 = "89220a7865076b342892f98865f3499fb7c4cfd673159e89d352c360fd014c6a"
VIGEM_RELEASES_PAGE = "https://github.com/nefarius/ViGEmBus/releases"
HIDHIDE_RELEASES_PAGE = "https://github.com/nefarius/HidHide/releases"


def _service_reg_exists(service_name):
    """Fast (<1 ms) registry check for a Windows kernel driver service."""
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Services\{service_name}"):
            return True
    except OSError:
        return False


def vigem_installed():
    """Return True if the ViGEmBus virtual controller driver is installed."""
    if _service_reg_exists("ViGEmBus"):
        return True
    if sys.platform != "win32":
        return False
    try:
        r = subprocess.run(
            ["sc", "query", "ViGEmBus"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
            timeout=3,
        )
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def hidhide_installed():
    """Return True if Nefarius HidHide is installed (used to hide the physical pad from Dolphin)."""
    return _service_reg_exists("HidHide")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def find_bundled_installer(root_dir):
    """Locate a bundled ViGEmBus installer next to the app, if packaged."""
    candidates = [
        os.path.join(root_dir, "drivers", VIGEM_FILENAME),
        os.path.join(root_dir, VIGEM_FILENAME),
        os.path.join(root_dir, "dist_deps", VIGEM_FILENAME),
    ]
    for path in candidates:
        if os.path.isfile(path) and sha256_file(path) == VIGEM_SHA256:
            return path
    return None


def download_vigem(dest_dir, progress_cb=None, url=VIGEM_URL, expected_sha256=VIGEM_SHA256):
    """Download the official ViGEmBus installer and verify its SHA-256 hash."""
    os.makedirs(dest_dir, exist_ok=True)
    target = os.path.join(dest_dir, VIGEM_FILENAME)
    if os.path.isfile(target) and (not expected_sha256 or sha256_file(target) == expected_sha256):
        if progress_cb:
            progress_cb(100, "Using cached driver installer")
        return target

    tmp = target + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "MeleeTuner/1.0"})
    if progress_cb:
        progress_cb(0, "Downloading ViGEmBus driver")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp, open(tmp, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                buf = resp.read(65536)
                if not buf:
                    break
                out.write(buf)
                done += len(buf)
                if progress_cb and total > 0:
                    pct = min(99, int(done * 100 / total))
                    progress_cb(pct, f"Downloading driver ({done // 1024} KB / {total // 1024} KB)")
    except Exception:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise

    if expected_sha256:
        actual = sha256_file(tmp)
        if actual != expected_sha256:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise ValueError(f"Driver checksum mismatch (expected {expected_sha256[:12]}, got {actual[:12]})")

    os.replace(tmp, target)
    if progress_cb:
        progress_cb(100, "Driver verified")
    return target


def run_elevated_installer(exe_path, args="/quiet /norestart"):
    """Launch an installer with Windows UAC elevation and wait for completion. Returns exit code."""
    if sys.platform != "win32":
        raise OSError("Elevated driver installation is only supported on Windows")

    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIconOrMonitor", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    SEE_MASK_NOCLOSEPROCESS = 0x00000040
    SW_SHOWNORMAL = 1
    sei = SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(SHELLEXECUTEINFOW)
    sei.fMask = SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb = "runas"
    sei.lpFile = exe_path
    sei.lpParameters = args
    sei.nShow = SW_SHOWNORMAL

    shell32 = ctypes.windll.shell32
    k32 = ctypes.windll.kernel32
    if not shell32.ShellExecuteExW(ctypes.byref(sei)):
        err = ctypes.get_last_error()
        if err == 1223:  # ERROR_CANCELLED (user declined UAC)
            return -1223
        raise OSError(f"Could not launch installer (Windows error {err})")

    try:
        if sei.hProcess:
            k32.WaitForSingleObject(sei.hProcess, 180_000)
            code = wintypes.DWORD(0)
            k32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
            return int(code.value)
        return 0
    finally:
        if sei.hProcess:
            k32.CloseHandle(sei.hProcess)


def install_vigem(root_dir, cache_dir, progress_cb=None):
    """End-to-end 1-click ViGEmBus install. Returns (ok, message)."""
    if vigem_installed():
        return True, "Virtual controller driver is already installed"

    try:
        exe = find_bundled_installer(root_dir)
        if exe:
            if progress_cb:
                progress_cb(60, "Found bundled ViGEmBus installer")
        else:
            exe = download_vigem(cache_dir, progress_cb=progress_cb)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return False, f"Could not download ViGEmBus ({e}). Check your internet connection or install it manually."
    except ValueError as e:
        return False, str(e)

    if progress_cb:
        progress_cb(100, "Approve Windows permission prompt to install driver")
    try:
        rc = run_elevated_installer(exe, "/quiet /norestart")
        if rc == -1223:
            return False, "Installation canceled at the Windows permission prompt"
        if rc != 0 and not vigem_installed():
            # Some systems prefer the interactive setup UI when silent returns non-zero
            if progress_cb:
                progress_cb(100, "Opening interactive ViGEmBus setup")
            rc = run_elevated_installer(exe, "")
            if rc == -1223:
                return False, "Installation canceled at the Windows permission prompt"
    except OSError as e:
        return False, str(e)

    # Give Windows PnP / service manager a moment to register the bus
    for _ in range(10):
        if vigem_installed():
            return True, "ViGEmBus driver installed and ready"
        time.sleep(0.3)

    if rc in (3010, 1641):  # ERROR_SUCCESS_REBOOT_REQUIRED
        return False, "Driver installed, but Windows requires a restart before the virtual controller can start"
    return False, "Installer finished, but ViGEmBus was not detected yet. Try restarting your PC if needed."
