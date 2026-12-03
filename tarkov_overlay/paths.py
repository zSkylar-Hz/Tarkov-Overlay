import os
from pathlib import Path


def app_dir() -> Path:
    base = os.environ.get("APPDATA") or os.path.join(Path.home(), ".config")
    p = Path(base) / "TarkovOverlay"
    p.mkdir(parents=True, exist_ok=True)
    return p
