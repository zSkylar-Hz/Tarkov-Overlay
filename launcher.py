"""Background launcher (started at Windows login, no console window).

Waits for EscapeFromTarkov.exe. When it starts: checks for updates, then opens
the overlay. When Tarkov closes, the overlay is closed too.
"""
import ctypes
import os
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
LOG = Path(os.environ.get("APPDATA", Path.home())) / "TarkovOverlay" / "launcher.log"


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


IDLE_CHECK_EVERY_SEC = 60 * 60  # while NOT playing; never checks while Tarkov is running


def open_overlay():
    log("launcher: opening overlay")
    return subprocess.Popen([pythonw(), str(APP_DIR / "main.py"), "--minimized"],
                            cwd=APP_DIR, creationflags=CREATE_NO_WINDOW)


def restart_self(overlay=None):
    """Load the new version: close the overlay, start a fresh launcher (which reopens it
    straight away if Tarkov is running), and exit this one."""
    log("launcher: restarting to load new version")
    if overlay is not None and overlay.poll() is None:
        overlay.terminate()
    if _mutex:
        ctypes.windll.kernel32.CloseHandle(_mutex)  # let the new launcher take over
    subprocess.Popen([pythonw(), str(APP_DIR / "launcher.py")], cwd=APP_DIR, creationflags=CREATE_NO_WINDOW)
    sys.exit(0)


def main():
    if not single_instance():
        return
    log("launcher: started")
    updater.ensure_deps(sys.executable, log)

    overlay = None
    was_running = False
    last_check = 0.0
    while True:
        running = tarkov_running()

        if running and not was_running:
            # Tarkov just started: open immediately. No update checks while playing.
            overlay = open_overlay()
        elif not running and was_running:
            if overlay is not None and overlay.poll() is None:
                log("launcher: Tarkov closed, closing overlay")
                overlay.terminate()
            overlay = None
            last_check = 0.0  # game closed: grab any update now, ready for next time
        was_running = running

        if not running and time.time() - last_check > IDLE_CHECK_EVERY_SEC:
            last_check = time.time()
            if updater.check_and_update(sys.executable, log):
                updater.ensure_deps(sys.executable, log)
                restart_self()

        time.sleep(3)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        log(f"launcher: crashed: {e!r}")
        raise
