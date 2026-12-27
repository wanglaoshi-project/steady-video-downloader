"""Local paths. Never pick binaries from the download folder."""

import os
import shutil
import sys
from pathlib import Path


def tool(name: str) -> str:
    binary = name + (".exe" if os.name == "nt" else "")
    if getattr(sys, "frozen", False):
        root = Path(sys._MEIPASS)
        for path in (root / "bin" / binary, root.parent / "Resources" / "bin" / binary):
            if path.is_file():
                return str(path)
        return ""
    path = Path(__file__).resolve().parents[1] / ".work" / "runtime" / "bin" / binary
    return str(path) if path.is_file() else (shutil.which(binary) or "")


def app_data() -> Path:
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / "Steady"
