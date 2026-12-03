"""'Update Tarkov Prices' desktop shortcut: install the latest version right now.

Only runs while Tarkov is closed. Stops the background launcher, installs the latest
version from GitHub plus any dependencies, starts the launcher again, and shows the result.
"""
import ctypes
import subprocess
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))

from tarkov_overlay import updater  # noqa: E402

CREATE_NO_WINDOW = 0x08000000
TITLE = "Tarkov Flea Prices"


def msg(text, error=False):
    ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x10 if error else 0x40)


def tarkov_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq EscapeFromTarkov.exe", "/NH"],
                         capture_output=True, text=True, creationflags=CREATE_NO_WINDOW).stdout
    return "escapefromtarkov.exe" in out.lower()


def stop_launcher():
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | "
          "Where-Object { $_.CommandLine -like '*launcher.py*' -or $_.CommandLine -like '*website.py*' } | "
          "Where-Object { $_.CommandLine -like '*TarkovOverlay*' } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=CREATE_NO_WINDOW)


def main():
    if tarkov_running():
        msg("Close Escape from Tarkov first - updates never install while you're playing.", error=True)
        return
    log_lines = []
    stop_launcher()
    try:
        changed = updater.check_and_update(sys.executable, log_lines.append)
        updater.ensure_deps(sys.executable, log_lines.append)
    finally:
        pyw = Path(sys.executable).with_name("pythonw.exe")
        subprocess.Popen([str(pyw if pyw.exists() else sys.executable), str(APP_DIR / "launcher.py")],
                         cwd=APP_DIR, creationflags=CREATE_NO_WINDOW)
    failed = [l for l in log_lines if "failed" in l or "could not" in l]
    if failed:
        msg("Update problem:\n\n" + "\n".join(failed), error=True)
    elif changed:
        msg(f"Updated to the latest version ({updater.installed_sha()[:7]}).\n\nOpen 'Tarkov Flea Prices' on your desktop.")
    else:
        msg(f"Already up to date ({updater.installed_sha()[:7]}).\n\nOpen 'Tarkov Flea Prices' on your desktop.")


if __name__ == "__main__":
    main()
