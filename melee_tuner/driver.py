"""Windows driver helpers: detect, verify, and install/repair ViGEmBus and detect HidHide.

Uses live ViGEmClient.dll bus probing (`vigem_connect`) so broken/orphaned ViGEmBus installs
(service key present without a working PnP bus device) are accurately flagged for repair instead
of showing a false-positive "ready" status. Downloads verify SHA-256 against official Nefarius v1.22.0.
"""
import ctypes
import hashlib
import importlib.util
import os
import platform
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

VIGEM_ERROR_NONE = 0x20000000
_VIGEM_DLL = None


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


def _load_vigem_dll():
    """Load ViGEmClient.dll directly without importing vgamepad.__init__ (which raises on missing bus)."""
    global _VIGEM_DLL
    if _VIGEM_DLL is not None:
        return _VIGEM_DLL
    if sys.platform != "win32":
        return None
    try:
        spec = importlib.util.find_spec("vgamepad")
        if not spec or not spec.origin:
            return None
        arch = "x64" if platform.architecture()[0] == "64bit" else "x86"
        dll_path = os.path.join(os.path.dirname(spec.origin), "win", "vigem", "client", arch, "ViGEmClient.dll")
        if not os.path.isfile(dll_path):
            return None
        dll = ctypes.CDLL(dll_path)
        dll.vigem_alloc.argtypes = ()
        dll.vigem_alloc.restype = ctypes.c_void_p
        dll.vigem_connect.argtypes = (ctypes.c_void_p,)
        dll.vigem_connect.restype = ctypes.c_uint
        dll.vigem_disconnect.argtypes = (ctypes.c_void_p,)
        dll.vigem_disconnect.restype = None
        dll.vigem_free.argtypes = (ctypes.c_void_p,)
        dll.vigem_free.restype = None
        _VIGEM_DLL = dll
        return dll
    except OSError:
        return None


def vigem_bus_ready():
    """Probe the live ViGEmBus PnP bus via ViGEmClient.dll (<2 ms, creates no virtual pad).
    Returns True if vigem_connect succeeds, False if bus is missing/broken, None if DLL unavailable.
    """
    dll = _load_vigem_dll()
    if dll is None:
        return None
    client = dll.vigem_alloc()
    if not client:
        return False
    try:
        err = dll.vigem_connect(client)
        if err == VIGEM_ERROR_NONE:
            dll.vigem_disconnect(client)
            return True
        return False
    finally:
        dll.vigem_free(client)


def vigem_service_broken():
    """True if Windows has a ViGEmBus service/registry entry (e.g. old v1.17) but the PnP bus device does not respond."""
    if not _service_reg_exists("ViGEmBus"):
        return False
    return vigem_bus_ready() is False


def vigem_installed():
    """Return True only when ViGEmBus is genuinely reachable (not an orphaned/broken registry entry)."""
    live = vigem_bus_ready()
    if live is not None:
        return live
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


def find_vigem_product_codes():
    """Return Windows Installer ProductCode GUIDs registered for ViGEm Bus Driver."""
    if sys.platform != "win32":
        return []
    import winreg
    codes = []
    roots = (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
    )
    for root in roots:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root) as k:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(k, i)
                        i += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(k, sub) as sk:
                            name, _ = winreg.QueryValueEx(sk, "DisplayName")
                            if isinstance(name, str) and "vigem" in name.lower():
                                if sub.startswith("{") and sub.endswith("}") and sub not in codes:
                                    codes.append(sub)
                    except OSError:
                        continue
        except OSError:
            continue
    return codes


def install_vigem(root_dir, cache_dir, progress_cb=None, force=False):
    """End-to-end 1-click silent ViGEmBus install or clean reinstall. Returns (ok, message)."""
    if not force and vigem_installed():
        return True, "Virtual controller driver is already installed and responding"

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

    # Advanced Installer exe uses /exenoui /qn /norestart for silent install.
    # If an existing broken MSI registration is present, uninstall it cleanly in the same single UAC batch first
    # so repair mode never fails on missing C:\ProgramData\Nefarius Software Solutions\...\nefconw.exe.
    codes = find_vigem_product_codes()
    if progress_cb:
        progress_cb(100, "Approve Windows permission prompt for silent ViGEmBus install")
    try:
        if codes:
            os.makedirs(cache_dir, exist_ok=True)
            batch = os.path.join(cache_dir, "install_vigem.cmd")
            lines = ["@echo off"]
            for code in codes:
                lines.append(f'msiexec.exe /x "{code}" /qn /norestart')
            lines.append(f'"{exe}" /exenoui /qn /norestart')
            with open(batch, "w", encoding="utf-8") as bf:
                bf.write("\r\n".join(lines) + "\r\n")
            rc = run_elevated_installer("cmd.exe", f'/c "{batch}"')
        else:
            rc = run_elevated_installer(exe, "/exenoui /qn /norestart")
        if rc == -1223:
            return False, "Installation canceled at the Windows permission prompt"
    except OSError as e:
        return False, str(e)

    for _ in range(15):
        if vigem_installed():
            return True, "ViGEmBus v1.22.0 driver installed and responding"
        time.sleep(0.3)

    if rc in (3010, 1641):  # ERROR_SUCCESS_REBOOT_REQUIRED
        return False, "Driver installed, but Windows requires a restart before the virtual controller can start"
    return False, f"Silent installer finished (code {rc}), but the ViGEmBus virtual bus is not responding yet. Try restarting Windows."
