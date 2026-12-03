"""Background launcher (started at Windows login, no console window).

Keeps the flea price website (website.py, http://localhost:8787) running and installs
updates from GitHub while Tarkov is NOT running (at login, right after Tarkov closes,
and once an hour).
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))

from tarkov_overlay import updater  # noqa: E402

GAME_EXE = "EscapeFromTarkov.exe"
CREATE_NO_WINDOW = 0x08000000
DATA_DIR = Path(os.environ.get("APPDATA", Path.home())) / "TarkovOverlay"
LOG = DATA_DIR / "launcher.log"
IDLE_CHECK_EVERY_SEC = 60 * 60  # while NOT playing; never checks while Tarkov is running


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")


_mutex = None


def single_instance():
    """Named mutex so logging in twice doesn't start two launchers."""
    global _mutex
    _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "TarkovOverlayLauncherMutex")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def tarkov_running() -> bool:
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {GAME_EXE}", "/NH"],
                             capture_output=True, text=True, creationflags=CREATE_NO_WINDOW).stdout
        return GAME_EXE.lower() in out.lower()
    except Exception:
        return False


def pythonw():
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


_web = None


def ensure_website():
    """Keep the flea price website running in the background (restart it if it died)."""
    global _web
    if _web is None or _web.poll() is not None:
        log("launcher: starting price website at http://localhost:8787")
        _web = subprocess.Popen([pythonw(), str(APP_DIR / "website.py")], cwd=APP_DIR,
                                creationflags=CREATE_NO_WINDOW)


def restart_self():
    """Load the new version: stop the website, start a fresh launcher, exit this one."""
    log("launcher: restarting to load new version")
    if _web is not None and _web.poll() is None:
        _web.terminate()
        _web.wait(5)        # free the port for the new version
    if _mutex:
        ctypes.windll.kernel32.CloseHandle(_mutex)  # let the new launcher take over
    subprocess.Popen([pythonw(), str(APP_DIR / "launcher.py")], cwd=APP_DIR, creationflags=CREATE_NO_WINDOW)
    sys.exit(0)


def _ps(cmd):
    return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                          text=True, creationflags=CREATE_NO_WINDOW).stdout.strip()


def ensure_shortcuts():
    """Desktop: 'Tarkov Flea Prices' (opens the website) and 'Update Tarkov Prices'.
    Startup: this launcher. Old overlay shortcuts are removed."""
    try:
        desktop = Path(_ps("[Environment]::GetFolderPath('Desktop')"))
        startup = Path(_ps("[Environment]::GetFolderPath('Startup')"))
        for old in (desktop / "Tarkov Overlay.lnk", desktop / "Update Tarkov Overlay.lnk",
                    startup / "Tarkov Overlay (auto-start).lnk"):
            if old.exists():
                old.unlink()
                log(f"launcher: removed old shortcut {old.name}")
        url = desktop / "Tarkov Flea Prices.url"
        if not url.exists():
            url.write_text("[InternetShortcut]\nURL=http://localhost:8787/\n", encoding="utf-8")
        links = [(desktop / "Update Tarkov Prices.lnk", "update_now.py",
                  "Install the latest version of the flea price website now"),
                 (startup / "Tarkov Flea Prices (background).lnk", "launcher.py",
                  "Runs the flea price website in the background")]
        for lnk, script, desc in links:
            if lnk.exists():
                continue
            _ps(f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
                f"$s.TargetPath='{pythonw()}';$s.Arguments='\"{APP_DIR / script}\"';"
                f"$s.WorkingDirectory='{APP_DIR}';$s.Description='{desc}';$s.Save()")
            log(f"launcher: created shortcut {lnk.name}")
    except Exception as e:
        log(f"launcher: could not update shortcuts: {e}")


KEEP_PACKAGES = {"requests", "certifi", "charset-normalizer", "idna", "urllib3", "pip", "setuptools", "wheel"}


def remove_overlay_leftovers():
    """One time, after the overlay was retired: uninstall the libraries only the overlay
    used (PyQt6, OCR engine, numpy...), and delete its old files and cached data.
    Items from the overlay's Needed list move to the website's 'Items I need' list."""
    marker = DATA_DIR / "overlay_removed.txt"
    if marker.exists():
        return
    log("launcher: removing the old overlay and its libraries")
    for name in ("main.py", "overlay_demo.png", "panel_ammo.png"):
        (APP_DIR / name).unlink(missing_ok=True)
    py = updater._console_python(sys.executable)
    try:
        frozen = subprocess.run([py, "-m", "pip", "freeze", "--disable-pip-version-check"], capture_output=True,
                                text=True, creationflags=CREATE_NO_WINDOW).stdout.splitlines()
        extra = [ln.split("==")[0].split(" @ ")[0].strip() for ln in frozen if ln and not ln.startswith("-")]
        extra = [p for p in extra if p.lower().replace("_", "-") not in KEEP_PACKAGES]
        if extra:
            r = subprocess.run([py, "-m", "pip", "uninstall", "-y", "-q", *extra], capture_output=True,
                               text=True, creationflags=CREATE_NO_WINDOW)
            log(f"launcher: uninstalled {len(extra)} overlay libraries" if r.returncode == 0
                else f"launcher: pip uninstall problem: {r.stderr[-300:]}")
    except Exception as e:
        log(f"launcher: could not uninstall overlay libraries: {e}")
    # carry the overlay's Needed list over to the website
    settings = DATA_DIR / "settings.json"
    needed = DATA_DIR / "needed.json"
    try:
        if settings.exists() and not needed.exists():
            ids = json.loads(settings.read_text(encoding="utf-8")).get("needed_items") or []
            needed.write_text(json.dumps([{"id": i, "count": 1} for i in ids]), encoding="utf-8")
    except Exception:
        pass
    for p in [settings, DATA_DIR / "debug", *DATA_DIR.glob("cache_*.json"), *DATA_DIR.glob("tabbar_*.npy")]:
        try:
            shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
        except Exception:
            pass
    marker.write_text("The Tarkov overlay was removed; only the flea price website remains.\n", encoding="utf-8")
    log("launcher: overlay removed")


def main():
    if not single_instance():
        return
    log("launcher: started")
    remove_overlay_leftovers()
    updater.ensure_deps(sys.executable, log)
    ensure_shortcuts()
    ensure_website()

    was_running = False
    last_check = 0.0
    while True:
        running = tarkov_running()
        if was_running and not running:
            last_check = 0.0  # game closed: grab any update now
        was_running = running

        if not running and time.time() - last_check > IDLE_CHECK_EVERY_SEC:
            last_check = time.time()
            if updater.check_and_update(sys.executable, log):
                updater.ensure_deps(sys.executable, log)
                restart_self()

        ensure_website()
        time.sleep(3)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        log(f"launcher: crashed: {e!r}")
        raise
