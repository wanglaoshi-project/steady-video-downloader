# ruff: noqa: F821
"""One-folder distribution. Native tools live next to each other in _MEIPASS/bin."""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_submodules,
    copy_metadata,
)

root = Path(SPECPATH)
runtime = root / ".work" / "runtime"
suffix = ".exe" if sys.platform == "win32" else ""
binary_files = [
    (str(runtime / "bin" / (name + suffix)), "bin")
    for name in ("ffmpeg", "ffprobe", "deno")
]
data_files = [
    (str(runtime / "notices"), "notices"),
    (str(root / "steady" / "icon.png"), "steady"),
]
data_files += collect_data_files("yt_dlp", includes=["**/*.js"])
data_files += collect_data_files("yt_dlp_ejs", includes=["**/*.js"])
for package in ("yt-dlp", "yt-dlp-ejs"):
    data_files += copy_metadata(package)

# yt-dlp loads individual sites by name. Its hook covers the optional network
# backends. Explicitly include the lazy extractors, solver and JS resources.
hidden = collect_submodules("yt_dlp.extractor") + [
    "yt_dlp.jsinterp",
    "yt_dlp_ejs.yt.solver",
    "PySide6.QtSvg",
]
analysis = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=binary_files,
    datas=data_files,
    hiddenimports=hidden,
    excludes=["tkinter", "pytest", "ruff", "PySide6.QtWebEngineCore"],
    noarchive=False,
)
pyz = PYZ(analysis.pure)
icon_file = root / "steady" / "icon.ico"
exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="Steady",
    strip=False,
    upx=False,
    console=False,
    icon=str(icon_file) if sys.platform == "win32" and icon_file.exists() else None,
)
collection = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="Steady",
)
if sys.platform == "darwin":
    import runpy

    version = runpy.run_path(str(root / "steady" / "__init__.py"))["__version__"]
    app = BUNDLE(
        collection,
        name="Steady.app",
        icon=str(runtime / "Steady.icns"),
        bundle_identifier="io.github.wanglaoshi-project.steady",
        info_plist={
            "CFBundleDisplayName": "Steady",
            "CFBundleShortVersionString": version.split("-")[0],
            "CFBundleVersion": version.split("-")[0],
            "NSHighResolutionCapable": True,
        },
    )
