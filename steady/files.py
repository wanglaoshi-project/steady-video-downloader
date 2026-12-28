"""Portable display names and collision-safe output for verified files."""

import re
from pathlib import Path

_BAD = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]')
_DEVICE = re.compile(r"^(?:con|prn|aux|nul|com\d|lpt\d)(?:[. ]|$)", re.IGNORECASE)


def safe_name(title: str, fallback: str, limit: int = 180) -> str:
    name = _BAD.sub("_", title).strip(". ")
    name = name.encode("utf-8", "ignore")[:limit].decode("utf-8", "ignore").rstrip(". ")
    if _DEVICE.match(name):
        name = "_" + name
    return name or fallback


def publish_file(source: Path, folder: Path, name: str, ext: str) -> Path:
    for i in range(1, 10001):
        dest = folder / (name + (f" ({i})" if i > 1 else "") + ext)
        try:
            with dest.open("xb"):
                pass
        except FileExistsError:
            continue
        try:
            source.replace(dest)
        except OSError:
            dest.unlink(missing_ok=True)
            raise
        return dest
    raise RuntimeError("目标目录下存在太多同名文件。")
