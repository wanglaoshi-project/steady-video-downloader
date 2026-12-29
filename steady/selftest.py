"""Smoke-test the actual release in a private temp directory, without internet."""

from __future__ import annotations

import functools
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from .engine import Manager
from .paths import tool


class Local(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def command(name, *args):
    path = tool(name)
    if not path:
        raise RuntimeError(f"Missing {name}")
    return subprocess.run(
        [path, *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
        timeout=40,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout


def make_clip(folder, name="sample.mp4"):
    source = folder / name
    command(
        "ffmpeg",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x180:r=12",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=stereo",
        "-t",
        "1",
        "-c:v",
        "mpeg4",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(source),
    )
    return source


def check(temp, report):
    import yt_dlp_ejs
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from yt_dlp.version import __version__ as downloader

    from steady.media import inspect_url
    from steady.mp4probe import _child, _measure
    from steady.product_download import verify_asset
    from steady.ui import MainWindow

    report.update(engine=downloader, ejs=bool(yt_dlp_ejs))
    report["deno"] = command("deno", "--version").decode().splitlines()[0]
    sample = make_clip(temp)
    measured = _measure(_child(memoryview(sample.read_bytes()), b"moov"))
    if (measured["width"], measured["height"]) != (320, 180):
        raise RuntimeError("Player quality measurement failed")
    report["player_probe"] = True
    (temp / "index.html").write_text(
        '<title>Steady Test</title><video controls src="/sample.mp4"></video>',
        encoding="utf8",
    )
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Local, directory=str(temp))
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    manager = Manager(temp / "state")
    try:
        if not inspect_url(base + "/index.html"):
            raise RuntimeError("No playable video detected")
        report["embedded"] = True
        manager.add(base + "/sample.mp4", str(temp / "out"))
        end = time.monotonic() + 90
        while time.monotonic() < end:
            task = manager.tasks()[0]
            if task["status"] in ("done", "failed"):
                break
            time.sleep(0.15)
        if task["status"] != "done":
            raise RuntimeError(f"{task['status']} {task['message']}")
        dest = Path(task["path"])
        if dest.read_bytes() != sample.read_bytes():
            raise RuntimeError("Sample data mismatch")
        tracks = command(
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "json",
            str(dest),
        )
        if {s["codec_type"] for s in json.loads(tracks)["streams"]} != {
            "video",
            "audio",
        }:
            raise RuntimeError("Expected video and audio")
        report["download"] = True
        # A complete package must also handle separate video and audio tracks
        # with the bundled tools when no system FFmpeg is available.
        subprocess.run(
            [
                tool("ffmpeg"),
                "-loglevel",
                "error",
                "-nostdin",
                "-i",
                sample.name,
                "-map",
                "0",
                "-c",
                "copy",
                "-f",
                "dash",
                "tracks.mpd",
            ],
            cwd=temp,
            timeout=40,
            check=True,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        manager.add(base + "/tracks.mpd", str(temp / "out"))
        end = time.monotonic() + 90
        while time.monotonic() < end:
            merged = manager.tasks()[0]
            if merged["status"] in ("done", "failed"):
                break
            time.sleep(0.1)
        if merged["status"] != "done":
            raise RuntimeError("DASH merge failed: " + merged["message"])
        tracks = command(
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "json",
            merged["path"],
        )
        if {s["codec_type"] for s in json.loads(tracks)["streams"]} != {
            "video",
            "audio",
        }:
            raise RuntimeError("Missing track after DASH merge")
        report["dash_merge"] = True
        app = QApplication.instance() or QApplication(["steady-test"])
        # Verify the frozen app includes the codecs used by product CDN images.
        from PySide6.QtGui import QImage

        frame = QImage(32, 32, QImage.Format_RGB32)
        frame.fill(0xFF196F61)
        for fmt, ext in (("JPEG", ".jpg"), ("PNG", ".png"), ("WEBP", ".webp")):
            file = temp / "product.media"
            if not frame.save(str(file), fmt) or verify_asset(file, False) != ext:
                raise RuntimeError(f"Product image codec unavailable: {fmt}")
        if verify_asset(sample, True) != ".mp4":
            raise RuntimeError("Product video check failed")
        report["product_media"] = True
        QSettings.setDefaultFormat(QSettings.IniFormat)
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(temp))
        window = MainWindow(manager)
        window.show()
        app.processEvents()
        window.close()
        report["gui"] = True
    finally:
        manager.shutdown()
        server.shutdown()
        server.server_close()
        thread.join()


def run():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["STEADY_SELF_TEST"] = "1"
    os.environ["DENO_NO_UPDATE_CHECK"] = "1"
    os.environ["NO_PROXY"] = "localhost,127.0.0.1"
    report = {"ok": False, "frozen": bool(getattr(sys, "frozen", False))}
    try:
        with TemporaryDirectory(prefix="steady-check-") as folder:
            check(Path(folder), report)
        report["ok"] = True
    # The packaged smoke test must write a report even on unexpected failures.
    except Exception:  # noqa: BLE001
        report["error"] = traceback.format_exc()
    result = json.dumps(report, ensure_ascii=False, indent=2)
    if dest := os.getenv("STEADY_TEST_REPORT"):
        Path(dest).write_text(result, encoding="utf-8")
    print(result)
    return 0 if report["ok"] else 1
