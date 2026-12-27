"""Stage pinned native tools and redistribution materials for the current OS."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".work" / "build-cache"
RUNTIME = ROOT / ".work" / "runtime"
BIN = RUNTIME / "bin"
NOTICES = RUNTIME / "notices"
HOST = {"win32": "windows", "linux": "linux", "darwin": "macos"}[sys.platform]
ARCH = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}[
    platform.machine().lower()
]
TARGET = f"{HOST}-{ARCH}"
SUFFIX = ".exe" if HOST == "windows" else ""

DENO_VERSION = "2.9.10"
DENO_FILES = {
    "windows-x64": (
        "x86_64-pc-windows-msvc",
        "a450f28de01bcad49005eb4a1963883e871c19a0a1f642292882e5d079f3482d",
    ),
    "linux-x64": (
        "x86_64-unknown-linux-gnu",
        "8ce63c0f2940d01c56d01c24669876398f2308ace98791f0648e882e09cb2b63",
    ),
    "macos-arm64": (
        "aarch64-apple-darwin",
        "ca251cc3a3e5372d6e3e45fe897f618b85b810996d23397d5c07c2581e7d0b85",
    ),
    "macos-x64": (
        "x86_64-apple-darwin",
        "23cf3f22b41bed39eb3b417f75420125241a6813f82d2e13c582b3d7da54f26c",
    ),
}
FFMPEG_VERSION = "8.1.2"
QT_VERSION = "6.10.3"
FFMPEG_OPTIONS = (
    "--disable-autodetect",
    "--disable-doc",
    "--disable-debug",
    "--disable-ffplay",
    "--disable-x86asm",
    "--disable-indevs",
    "--enable-indev=lavfi",
    "--disable-outdevs",
    "--disable-encoders",
    "--enable-encoder=mpeg2video,mpeg4,aac,pcm_s16le,rawvideo,wrapped_avframe,png,mjpeg",
)


def digest(path: Path) -> str:
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def fetch(url: str, expected: str) -> Path:
    """Never reuse a download (including an Actions cache hit) without checking it."""
    dest = CACHE / url.rsplit("/", 1)[-1]
    if dest.is_file() and digest(dest) == expected:
        return dest
    print(f"Fetching {dest.name}", flush=True)
    partial = dest.with_name(dest.name + ".partial")
    for attempt in range(3):
        try:
            with (
                urllib.request.urlopen(url, timeout=90) as src,
                partial.open("wb") as out,
            ):
                shutil.copyfileobj(src, out, 1024 * 1024)
            if digest(partial) != expected:
                raise ValueError(f"SHA-256 mismatch for {dest.name}")
            partial.replace(dest)
            return dest
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(2**attempt)
        finally:
            partial.unlink(missing_ok=True)
    raise AssertionError


def copy_member(archive: zipfile.ZipFile, member: str, dest: Path) -> None:
    staged = dest.with_name(dest.name + ".new")
    try:
        with archive.open(member) as src, staged.open("wb") as out:
            shutil.copyfileobj(src, out, 1024 * 1024)
        if not dest.is_file() or digest(dest) != digest(staged):
            staged.replace(dest)
    finally:
        staged.unlink(missing_ok=True)


def prepare_deno() -> None:
    triple, sha = DENO_FILES[TARGET]
    release = f"https://github.com/denoland/deno/releases/download/v{DENO_VERSION}"
    archive = fetch(f"{release}/deno-{triple}.zip", sha)
    name = "deno" + SUFFIX
    with zipfile.ZipFile(archive) as z:
        copy_member(z, name, BIN / name)
    license_file = fetch(
        f"https://raw.githubusercontent.com/denoland/deno/v{DENO_VERSION}/LICENSE.md",
        "f62497fffecc0852960c8d3e6934b9db86d16396e9b604072e923892cae3a588",
    )
    shutil.copyfile(license_file, NOTICES / "Deno-LICENSE.md")


def prepare_ffmpeg() -> None:
    src = fetch(
        f"https://ffmpeg.org/releases/ffmpeg-{FFMPEG_VERSION}.tar.xz",
        "464beb5e7bf0c311e68b45ae2f04e9cc2af88851abb4082231742a74d97b524c",
    )
    shutil.copyfile(src, NOTICES / src.name)
    if HOST == "windows":
        release = (
            f"https://github.com/GyanD/codexffmpeg/releases/download/{FFMPEG_VERSION}"
        )
        stem = f"ffmpeg-{FFMPEG_VERSION}-essentials_build"
        archive = fetch(
            f"{release}/{stem}.zip",
            "db580001caa24ac104c8cb856cd113a87b0a443f7bdf47d8c12b1d740584a2ec",
        )
        with zipfile.ZipFile(archive) as z:
            for name in ("ffmpeg.exe", "ffprobe.exe"):
                copy_member(z, f"{stem}/bin/{name}", BIN / name)
            for name in ("LICENSE", "README.txt"):
                copy_member(z, f"{stem}/{name}", NOTICES / f"FFmpeg-{name}")
        return

    # Build the local merge/probe tools natively without any Homebrew or APT codecs.
    # Never run the configure script from an unverified cached build tree.
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        with tarfile.open(src, "r:xz") as tar:
            tar.extractall(tmp, filter="data")
        work = Path(tmp) / f"ffmpeg-{FFMPEG_VERSION}"
        subprocess.run(["./configure", *FFMPEG_OPTIONS], cwd=work, check=True)
        jobs = min(8, os.cpu_count() or 2)
        subprocess.run(["make", f"-j{jobs}", "ffmpeg", "ffprobe"], cwd=work, check=True)
        for name in ("ffmpeg", "ffprobe"):
            shutil.copy2(work / name, BIN / name)
        for name in ("COPYING.LGPLv2.1", "LICENSE.md"):
            shutil.copyfile(work / name, NOTICES / f"FFmpeg-{name}")


def write_notices() -> None:
    if metadata.version("PySide6-Essentials") != QT_VERSION:
        raise RuntimeError("Check the Qt licenses and version when updating PySide6.")
    license_file = fetch(
        f"https://raw.githubusercontent.com/qt/qtbase/v{QT_VERSION}/LICENSES/LGPL-3.0-only.txt",
        "da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768",
    )
    shutil.copyfile(license_file, NOTICES / "Qt-LGPL-3.0.txt")
    for name in ("LICENSE", "THIRD_PARTY.md"):
        shutil.copyfile(ROOT / name, NOTICES / name)
    for path in (
        Path(sys.base_prefix) / "LICENSE.txt",
        Path(os.__file__).parent / "LICENSE.txt",
    ):
        if path.is_file():
            shutil.copyfile(path, NOTICES / "Python-LICENSE.txt")
            break
    else:
        shutil.copyfile(
            fetch(
                "https://raw.githubusercontent.com/python/cpython/v3.12.10/LICENSE",
                "3b2f81fe21d181c499c59a256c8e1968455d6689d269aa85373bfb6af41da3bf",
            ),
            NOTICES / "Python-LICENSE.txt",
        )

    versions = {
        "CPython": platform.python_version(),
        "FFmpeg": FFMPEG_VERSION,
        "Deno": DENO_VERSION,
    }
    # Read only wheel metadata. Do not copy private pip settings, paths or direct_url.json.
    for entry in metadata.distributions():
        if not entry.name or entry.name.lower() in {
            "pytest",
            "pluggy",
            "iniconfig",
            "ruff",
            "pip",
            "pygments",
        }:
            continue
        versions[entry.name] = entry.version
        for file in entry.files or ():
            if not file.parts[0].endswith(".dist-info"):
                continue
            if not file.name.upper().startswith(
                ("LICENSE", "LICENCE", "COPYING", "NOTICE")
            ):
                continue
            if "Commercial" in file.name:
                continue
            folder = NOTICES / entry.name
            folder.mkdir(exist_ok=True)
            shutil.copyfile(entry.locate_file(file), folder / file.name)
    (NOTICES / "versions.json").write_text(
        json.dumps(versions, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )


def prepare() -> None:
    if TARGET not in DENO_FILES:
        raise RuntimeError(f"Not a configured build target: {TARGET}")
    CACHE.mkdir(parents=True, exist_ok=True)
    RUNTIME.mkdir(parents=True, exist_ok=True)
    BIN.mkdir(exist_ok=True)
    NOTICES.mkdir(exist_ok=True)
    prepare_deno()
    prepare_ffmpeg()
    write_notices()
    for base in ("ffmpeg", "ffprobe", "deno"):
        exe = BIN / (base + SUFFIX)
        exe.chmod(0o755)
        flag = "--version" if base == "deno" else "-version"
        data = subprocess.check_output([str(exe), flag], timeout=30)
        print(data.decode().splitlines()[0], flush=True)


if __name__ == "__main__":
    prepare()
