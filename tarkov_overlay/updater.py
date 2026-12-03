"""Self-updater: pulls the latest version from a public GitHub repo.

Standard library only, so it still works if a dependency is broken.
Configured by update_source.json in the app folder: {"repo": "owner/name", "branch": "main"}
"""
import hashlib
import io
import json
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
STATE_FILE = APP_DIR / "installed_version.json"
SOURCE_FILE = APP_DIR / "update_source.json"
KEEP = {".venv", "installed_version.json", "update_source.json"}
UA = {"User-Agent": "TarkovOverlay-updater"}


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


DEFAULT_REPO = "zSkylar-Hz/Tarkov-Overlay"


def source():
    """Repo to update from. Falls back to the default if the file is missing, empty, or names
    the repo's old (pre-rename) name, so an old install can never get stuck."""
    repo, branch = "", "main"
    try:
        src = json.loads(SOURCE_FILE.read_text(encoding="utf-8"))
        repo, branch = (src.get("repo") or "").strip(), (src.get("branch") or "main").strip()
    except Exception:
        pass
    if not repo or repo.lower() == DEFAULT_REPO.lower():
        repo = DEFAULT_REPO
    return repo, branch


def installed_sha():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8")).get("sha", "")
    except Exception:
        return ""


_FLAGS = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
REQUIRED_IMPORTS = "import requests"


def _console_python(python_exe=None):
    py = python_exe or sys.executable
    if py.lower().endswith("pythonw.exe"):
        py = py[:-5] + ".exe"  # pip needs the console interpreter
    return py


def pip_install(python_exe=None, log=print):
    r = subprocess.run([_console_python(python_exe), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        "-r", str(APP_DIR / "requirements.txt")],
                       capture_output=True, text=True, creationflags=_FLAGS, check=False)
    log("updater: dependencies installed" if r.returncode == 0 else f"updater: pip failed: {r.stderr[-500:]}")
    return r.returncode == 0


def ensure_deps(python_exe=None, log=print):
    """Make sure everything the website needs is installed; repair it if not."""
    r = subprocess.run([_console_python(python_exe), "-c", REQUIRED_IMPORTS],
                       capture_output=True, text=True, creationflags=_FLAGS, check=False)
    if r.returncode != 0:
        log(f"updater: missing dependency ({r.stderr.strip().splitlines()[-1] if r.stderr else '?'}), repairing")
        pip_install(python_exe, log)


def check_and_update(python_exe=None, log=print) -> bool:
    """Returns True if new code was installed (caller should restart)."""
    repo, branch = source()
    if not repo:
        log("updater: no repo configured, skipping")
        return False
    try:
        info = json.loads(_get(f"https://api.github.com/repos/{repo}/commits/{branch}"))
        latest = info["sha"]
    except Exception as e:
        log(f"updater: could not check GitHub ({e})")
        return False
    if latest == installed_sha():
        log(f"updater: up to date ({latest[:7]})")
        return False

    log(f"updater: downloading {repo}@{latest[:7]}")
    try:
        blob = _get(f"https://codeload.github.com/{repo}/zip/{latest}", timeout=120)
    except Exception as e:
        log(f"updater: download failed ({e})")
        return False

    old_req = _sha(APP_DIR / "requirements.txt")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        root = z.namelist()[0].split("/")[0]
        pkg = APP_DIR / "tarkov_overlay"
        if pkg.exists():
            shutil.rmtree(pkg, ignore_errors=True)  # drop modules that were deleted upstream
        for name in z.namelist():
            rel = name[len(root) + 1:]
            if not rel or rel.split("/")[0] in KEEP:
                continue
            dest = APP_DIR / rel
            if name.endswith("/"):
                dest.mkdir(parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(name))
        # drop top-level files that were deleted upstream
        shipped = {n[len(root) + 1:] for n in z.namelist()}
        for f in APP_DIR.iterdir():
            if f.is_file() and f.name not in KEEP and f.name not in shipped and \
                    f.suffix in (".py", ".png", ".bat", ".ps1", ".txt", ".md"):
                f.unlink(missing_ok=True)

    if _sha(APP_DIR / "requirements.txt") != old_req:
        log("updater: requirements changed, installing")
        pip_install(python_exe, log)

    STATE_FILE.write_text(json.dumps({"sha": latest}), encoding="utf-8")
    log(f"updater: installed {latest[:7]}")
    return True
