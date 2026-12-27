"""End-to-end media tests using only local, generated video and silent audio."""

from __future__ import annotations

import json
import subprocess
import tempfile
import threading
import unittest
from collections import Counter
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from steady import media
from steady.paths import tool
from steady.transfer import RestartBudget, RestartLimit, Transfer


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        route = urlsplit(self.path).path
        self.server.hits[route] += 1
        if self.server.fail.get(route, 0):
            self.server.fail[route] -= 1
            return self.send_error(503)
        return super().do_GET()


def ffmpeg(*args):
    # On Windows FFmpeg's DASH muxer resolves segment names against cwd.
    subprocess.run(
        [tool("ffmpeg"), "-nostdin", "-v", "error", "-y", *map(str, args)],
        check=True,
        cwd=Path(args[-1]).parent,
    )


@unittest.skipUnless(tool("ffmpeg") and tool("ffprobe"), "ffmpeg and ffprobe required")
class MediaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = cls.root = Path(temp.name)
        server = cls.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(Handler, directory=str(root))
        )
        cls.url = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        source = [
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:r=25:d=3",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo:d=3",
        ]
        ffmpeg(*source, "-c:v", "mpeg4", "-c:a", "aac", root / "video.mp4")
        ffmpeg(
            *source,
            "-c:v",
            "mpeg2video",
            "-c:a",
            "aac",
            "-g",
            "12",
            "-hls_time",
            "0.48",
            "-hls_list_size",
            "0",
            "-f",
            "hls",
            root / "stream.m3u8",
        )
        ffmpeg(
            "-i",
            root / "video.mp4",
            "-map",
            "0",
            "-c",
            "copy",
            "-f",
            "dash",
            "-seg_duration",
            "1",
            root / "movie.mpd",
        )
        (root / "page.html").write_text(
            '<html><head><title>Clip</title></head><body><video src="video.mp4"></video></body></html>'
        )

    def setUp(self):
        self.server.hits, self.server.fail = Counter(), {}
        self.work = self.root / ("缓存 目录 " + self._testMethodName)
        self.log = []
        self.emit = lambda status, **attrs: self.log.append((status, attrs))
        self.restart = RestartBudget(self.work, self.emit)
        self.fetch = Transfer(self.emit, self.restart, timeout=4, backoff=0.01)

    def save(self, path, quality="best"):
        return media.download(
            self.url + "/" + path,
            quality,
            self.work,
            self.fetch,
            self.emit,
            self.restart,
        )[0]

    def test_direct(self):
        path = self.save("video.mp4")
        self.assertEqual(path.read_bytes(), (self.root / "video.mp4").read_bytes())
        self.assertEqual(self.save("video.mp4"), path)
        self.assertEqual(self.server.hits["/video.mp4"], 1)

    def test_embedded(self):
        self.assertTrue(media.inspect_url(self.url + "/page.html")[0]["title"])
        self.assertEqual(
            self.save("page.html").read_bytes(), (self.root / "video.mp4").read_bytes()
        )

    def test_embedded_playlist(self):
        (self.root / "playlist.html").write_text(
            '<title>Test</title><video src="video.mp4?a=1"></video><video src="video.mp4?a=2"></video>'
        )
        entries = media.inspect_url(self.url + "/playlist.html")
        self.assertEqual(len(entries), 2)
        self.assertNotEqual(entries[0]["url"], entries[1]["url"])
        with self.assertRaisesRegex(RuntimeError, "多个视频"):
            self.save("playlist.html")
        selected = entries[1]["url"].removeprefix(self.url + "/")
        self.assertEqual(
            self.save(selected).read_bytes(), (self.root / "video.mp4").read_bytes()
        )

    def test_quality_actual_output(self):
        lines = ["#EXTM3U"]
        for h in (720, 1080, 2160):
            width = h * 16 // 9
            ffmpeg(
                "-f",
                "lavfi",
                "-i",
                f"color=c=blue:s={width}x{h}:r=5:d=1.2",
                "-threads",
                "2",
                "-c:v",
                "mpeg2video",
                "-g",
                "5",
                "-hls_time",
                "2",
                "-f",
                "hls",
                self.root / f"q{h}.m3u8",
            )
            lines += [
                f"#EXT-X-STREAM-INF:BANDWIDTH={h * 1000},RESOLUTION={width}x{h}",
                f"q{h}.m3u8",
            ]
            (self.root / f"best{h}.m3u8").write_text("\n".join(lines) + "\n")
        choices = media.inspect_url(self.url + "/best2160.m3u8")
        self.assertEqual(choices[0]["qualities"], ["2160", "1080", "720"])
        base = self.work
        for ceiling, quality, expected in (
            (2160, "best", 2160),
            (1080, "best", 1080),
            (720, "best", 720),
            (2160, "720", 720),
        ):
            self.work = base / f"{ceiling}-{quality}"
            path = self.save(f"best{ceiling}.m3u8", quality)
            video = json.loads(
                media._run(
                    "ffprobe",
                    ["-v", "error", "-show_streams", "-of", "json", str(path)],
                    30,
                )
            )
            self.assertEqual(video["streams"][0]["height"], expected)

    def test_hls(self):
        self.server.fail["/stream2.ts"] = 1
        result = self.save("stream.m3u8")
        self.assertTrue(result.is_file())
        self.assertEqual(self.server.hits["/stream2.ts"], 2)
        self.assertEqual(self.server.hits["/stream0.ts"], 1)
        self.assertFalse(self.restart.marker.exists())

    def test_missing_fragment(self):
        self.server.fail["/stream2.ts"] = 3
        with self.assertRaisesRegex(RuntimeError, "分片未完成"):
            self.save("stream.m3u8")
        self.assertEqual(self.server.hits["/stream2.ts"], 3)
        self.assertFalse(list(self.work.glob("finished.*")))
        self.assertTrue(self.save("stream.m3u8").exists())
        self.assertEqual(self.server.hits["/stream0.ts"], 1)
        self.assertFalse(self.restart.marker.exists())

    def test_signed_urls_and_changed_order(self):
        source = (self.root / "stream.m3u8").read_text()
        manifest = self.root / "refresh.m3u8"
        manifest.write_text(source.replace(".ts", ".ts?token=one"))
        self.server.fail["/stream2.ts"] = 3
        with (
            patch("steady.streams.time.sleep"),
            self.assertRaisesRegex(RuntimeError, "分片未完成"),
        ):
            self.save("refresh.m3u8")
        # Same source, different temporary query. Check overlap without replaying all segments.
        manifest.write_text(source.replace(".ts", ".ts?token=two"))
        self.server.fail["/stream2.ts"] = 3
        with (
            patch("steady.streams.time.sleep"),
            self.assertRaisesRegex(RuntimeError, "分片未完成"),
        ):
            self.save("refresh.m3u8")
        self.assertEqual(self.server.hits["/stream0.ts"], 1)
        self.assertEqual(self.server.hits["/stream1.ts"], 2)
        self.assertFalse(self.restart.marker.exists())
        self.assertNotIn(
            "token", (self.work / "track-0.media.segments.json").read_text()
        )
        # Reordering must consume one restart. A second change must stop before truncation.
        swap = (
            source.replace("stream0.ts", "other")
            .replace("stream1.ts", "stream0.ts")
            .replace("other", "stream1.ts")
        )
        manifest.write_text(swap)
        self.server.fail["/stream2.ts"] = 3
        with (
            patch("steady.streams.time.sleep"),
            self.assertRaisesRegex(RuntimeError, "分片未完成"),
        ):
            self.save("refresh.m3u8")
        self.assertTrue(self.restart.marker.exists())
        partial = self.work / "track-0.media.segments"
        before = partial.read_bytes()
        manifest.write_text(source)
        with self.assertRaises(RestartLimit):
            self.save("refresh.m3u8")
        self.assertEqual(partial.read_bytes(), before)

    def test_dash_retry_merge(self):
        real = media._run

        def fail_merge(program, *args):
            if program == "ffmpeg":
                raise RuntimeError("合并失败")
            return real(program, *args)

        with (
            patch.object(media, "_run", side_effect=fail_merge),
            self.assertRaisesRegex(RuntimeError, "合并失败"),
        ):
            self.save("movie.mpd")
        self.assertEqual(len(list(self.work.glob("track-*.media"))), 2)
        before = self.server.hits.copy()
        result = self.save("movie.mpd")
        self.assertEqual(before, self.server.hits)
        self.assertFalse(self.restart.marker.exists())
        streams = json.loads(
            real(
                "ffprobe",
                ["-v", "error", "-show_streams", "-of", "json", str(result)],
                30,
            )
        )
        self.assertEqual(
            {s["codec_type"] for s in streams["streams"]}, {"audio", "video"}
        )

    def test_refuse_live_or_protected(self):
        for mode in ("live", "encrypted"):
            source = (self.root / "stream.m3u8").read_text()
            if mode == "live":
                source = source.replace("#EXT-X-ENDLIST", "")
            else:
                source = source.replace(
                    "#EXTM3U", '#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="unused.key"'
                )
            (self.root / f"{mode}.m3u8").write_text(source)
            with self.assertRaises(RuntimeError):
                self.save(f"{mode}.m3u8")
        self.assertEqual(self.server.hits["/stream0.ts"], 0)
        self.assertEqual(self.server.hits["/unused.key"], 0)


class FormatTest(unittest.TestCase):
    def test_resolution(self):
        def choice(h, w):
            return {
                "height": h,
                "width": w,
                "protocol": "https",
                "url": "https://example.org/a",
            }

        info = {"formats": [choice(720, 1280), choice(1080, 1920), choice(3840, 2160)]}
        self.assertEqual(
            media._description(info, "https://example.org/")["qualities"],
            ["2160", "1080", "720"],
        )
        self.assertEqual(media._choose(info, "best")[0]["width"], 2160)
        self.assertEqual(media._choose(info, "720")[0]["width"], 1280)
        with self.assertRaises(RuntimeError):
            media._choose(info, "480")

    def test_playlist_hint(self):
        self.assertTrue(media.is_playlist("https://www.youtube.com/playlist?list=123"))
        self.assertFalse(
            media.is_playlist("https://www.youtube.com/watch?v=123&list=456")
        )
        self.assertFalse(media.is_playlist("https://youtu.be/123?list=456"))
