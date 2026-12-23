"""Build slim Portable zip and/or one-click Inno Setup Windows installer for Melee Tuner.

Usage:
    python tools/build_release.py --portable
    python tools/build_release.py --installer
    python tools/build_release.py --all --version 0.2.0
"""
import argparse
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from melee_tuner import driver  # noqa: E402

DIST = os.path.join(ROOT, "dist")
BUILD = os.path.join(ROOT, "build")
DIST_DEPS = os.path.join(ROOT, "dist_deps")
SPEC = os.path.join(ROOT, "tools", "MeleeTuner.spec")
ISS = os.path.join(ROOT, "tools", "MeleeTuner.iss")
APP_DIR = os.path.join(DIST, "MeleeTuner")
PORTABLE_ZIP = os.path.join(DIST, "MeleeTuner-Portable-windows.zip")


def find_iscc():
    """Find Inno Setup compiler (ISCC.exe) on PATH or standard Windows install directories."""
    on_path = shutil.which("iscc") or shutil.which("ISCC")
    if on_path:
        return on_path
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""),
                 os.environ.get("LOCALAPPDATA", "")):
        if not base:
            continue
        for cand in (
            os.path.join(base, "Inno Setup 6", "ISCC.exe"),
            os.path.join(base, "Programs", "Inno Setup 6", "ISCC.exe"),
        ):
            if os.path.isfile(cand):
                return cand
    return None


def dir_size_mb(path):
    total = 0
    for r, _d, files in os.walk(path):
        for fn in files:
            total += os.path.getsize(os.path.join(r, fn))
    return total / (1024 * 1024)


def build_portable():
    os.makedirs(BUILD, exist_ok=True)
    ico = os.path.join(BUILD, "app.ico")
    print("[1/3] Generating flat geometric Shine app icon...")
    subprocess.check_call([sys.executable, os.path.join(ROOT, "tools", "release_icon.py"), ico], cwd=ROOT)

    print("[2/3] Running slim PyInstaller build...")
    subprocess.check_call(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", SPEC],
        cwd=ROOT,
    )

    for doc in ("README.md", "CHANGELOG.md", "LICENSE"):
        src = os.path.join(ROOT, doc)
        if os.path.isfile(src):
            shutil.copy2(src, APP_DIR)

    # Mark portable build so data/ always stays inside the unzipped folder
    portable_flag = os.path.join(APP_DIR, "portable.flag")
    with open(portable_flag, "w", encoding="utf-8") as f:
        f.write("Keep settings, profiles, and logs in this folder.\n")

    # Bundle verified ViGEmBus installer inside drivers/ so portable zip works 100% offline too
    print(f"[2.5/3] Bundling verified ViGEmBus v{driver.VIGEM_VERSION} into portable zip...")
    vigem_src = driver.download_vigem(DIST_DEPS)
    drv_dir = os.path.join(APP_DIR, "drivers")
    os.makedirs(drv_dir, exist_ok=True)
    shutil.copy2(vigem_src, os.path.join(drv_dir, driver.VIGEM_FILENAME))

    print(f"[3/3] Creating {os.path.basename(PORTABLE_ZIP)}...")
    if os.path.exists(PORTABLE_ZIP):
        os.remove(PORTABLE_ZIP)
    with zipfile.ZipFile(PORTABLE_ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for r, _d, files in os.walk(APP_DIR):
            for fn in files:
                full = os.path.join(r, fn)
                arc = os.path.relpath(full, APP_DIR)
                zf.write(full, arc)

    # Remove portable-only files from APP_DIR so Inno Setup does not duplicate them in Program Files
    os.remove(portable_flag)
    shutil.rmtree(drv_dir, ignore_errors=True)

    raw_mb = dir_size_mb(APP_DIR)
    zip_mb = os.path.getsize(PORTABLE_ZIP) / (1024 * 1024)
    print(f"Portable build complete: {raw_mb:.1f} MB unpacked -> {zip_mb:.1f} MB zipped ({PORTABLE_ZIP})")


def build_installer(version="0.2.0"):
    if not os.path.isdir(APP_DIR):
        build_portable()
    # Ensure portable.flag is NOT inside APP_DIR when building the Program Files installer
    pf = os.path.join(APP_DIR, "portable.flag")
    if os.path.exists(pf):
        os.remove(pf)

    print(f"[Installer 1/2] Ensuring verified ViGEmBus v{driver.VIGEM_VERSION} installer in dist_deps/...")
    driver.download_vigem(DIST_DEPS, progress_cb=lambda pct, msg: print(f"  [{pct:3d}%] {msg}") if pct in (0, 100) else None)

    iscc = find_iscc()
    if not iscc:
        raise SystemExit("Inno Setup (ISCC.exe) not found. Install Inno Setup 6 first.")

    print(f"[Installer 2/2] Compiling MeleeTuner-Setup.exe (v{version}) with {iscc}...")
    subprocess.check_call([iscc, f"/DAppVersion={version}", ISS], cwd=ROOT)
    out_exe = os.path.join(DIST, "MeleeTuner-Setup.exe")
    if os.path.isfile(out_exe):
        print(f"Installer built: {os.path.getsize(out_exe) / (1024 * 1024):.1f} MB ({out_exe})")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--portable", action="store_true")
    ap.add_argument("--installer", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--version", default="0.2.0")
    args = ap.parse_args()
    if not (args.portable or args.installer or args.all):
        args.portable = True
    if args.portable or args.all:
        build_portable()
    if args.installer or args.all:
        build_installer(args.version)


if __name__ == "__main__":
    main()
