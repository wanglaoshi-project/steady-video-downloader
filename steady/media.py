"""Resolve a video, save its tracks, and publish only verified local media."""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from yt_dlp import YoutubeDL
from yt_dlp.utils import YoutubeDLError

from . import douyin
from .paths import tool
from .streams import download_stream
from .transfer import metadata, write_json

_DIRECT = {
    "mp4",
    "webm",
    "mov",
    "mkv",
    "m4v",
    "flv",
    "avi",
    "ts",
    "mpeg",
    "mpg",
    "m2ts",
    "3gp",
    "ogv",
}
_HLS = {"m3u8", "m3u8_native"}
_HTTP = {"http", "https"}
_PROTOCOLS = _HTTP | _HLS | {"http_dash_segments"}
_ENTRY = re.compile(r"#steady-entry=([0-9a-f]{64})$")


class _Quiet:
    """Do not pass extracted/signed URLs, cookies or remote error text to logs."""

    def debug(self, *args, **kwargs):
        pass

    info = warning = error = debug


def _session():
    deno = tool("deno")
    options = {
        "quiet": True,
        "no_warnings": True,
        "logger": _Quiet(),
        "noprogress": True,
        "noplaylist": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
        "cachedir": False,
        "socket_timeout": 30,
        "extractor_retries": 2,
        "retries": 0,
        "fragment_retries": 0,
        "skip_unavailable_fragments": False,
        "geo_bypass": False,
        "enable_file_urls": False,
        "remote_components": set(),
        "js_runtimes": {"deno": {"path": deno}} if deno else {},
        "format": "bv*+ba/b/bv",
    }
    if ffmpeg := tool("ffmpeg"):
        options["ffmpeg_location"] = ffmpeg
    return YoutubeDL(options)


def _safe_url(url):
    try:
        parsed = urlsplit(url)
        if parsed.scheme in _HTTP and parsed.hostname and parsed.username is None:
            return url
    except (ValueError, TypeError):
        pass
    raise RuntimeError("请输入有效的 HTTP 或 HTTPS 视频链接。")


def is_playlist(url: str) -> bool:
    """Fast, offline hints only. Resolved results are checked again before transfer."""
    try:
        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        path = parsed.path.rstrip("/").lower()
        host = (parsed.hostname or "").lower()
    except (ValueError, TypeError):
        return False
    if (
        _ENTRY.search(url)
        or host == "youtu.be"
        or (query.get("v") and path == "/watch")
    ):
        return False
    if host.endswith("youtube.com") and path.startswith(("/@", "/channel/", "/user/")):
        return True
    return bool(
        re.search(
            r"/(?:playlist|playlists|collection|album|medialist|favlist|series|lists)(?:/|$)",
            path,
        )
    )


def _direct(url):
    name = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    base, dot, ext = name.rpartition(".")
    if ext.lower() in _DIRECT and dot:
        return {
            "title": base or "视频",
            "extractor_key": "Direct",
            "id": url,
            "formats": [
                {
                    "url": url,
                    "ext": ext.lower(),
                    "protocol": urlsplit(url).scheme,
                    "format_id": "direct",
                }
            ],
        }


def _entry_id(item):
    return _hash(
        [
            item.get("extractor_key"),
            item.get("id"),
            item.get("title"),
            item.get("playlist_index"),
        ]
    )


def _extract(ydl, url):
    selection = _ENTRY.search(url)
    if selection:
        url = url[: selection.start()]
    direct = _direct(_safe_url(url))
    if direct:
        return direct
    shared = douyin.resolve(url)
    if shared:
        return shared
    try:
        info = ydl.extract_info(url, download=False)
    except (YoutubeDLError, ValueError, OSError, RuntimeError) as error:
        message = str(error).lower()
        if "drm" in message:
            raise RuntimeError("该内容受保护，无法下载。") from None
        if any(
            word in message for word in ("private", "sign in", "login", "403", "401")
        ):
            raise RuntimeError(
                "视频需要登录、授权或网站拒绝访问，请确认访问权限。"
            ) from None
        if "unsupported url" in message:
            raise RuntimeError("暂不支持该网页，请尝试原视频页面或媒体直链。") from None
        if any(
            word in message
            for word in ("timed out", "connection", "network", "resolve")
        ):
            raise RuntimeError("连接网站失败，请检查网络后重新解析。") from None
        raise RuntimeError(
            "网页解析失败，请检查链接是否仍可访问，或更新下载组件。"
        ) from None
    if not info:
        raise RuntimeError("没有找到可下载的视频。")
    if selection:
        # Embedded HTML players can share the same page URL. Re-extract the page
        # instead of putting a temporary stream URL in the queue.
        info = next(
            (
                entry
                for entry in info.get("entries", [])
                if entry and _entry_id(entry) == selection[1]
            ),
            None,
        )
        if not info:
            raise RuntimeError("页面内的视频列表已更改，请重新选择视频。")
    if info.get("is_live") or info.get("live_status") in (
        "is_live",
        "is_upcoming",
        "post_live",
    ):
        raise RuntimeError("仅支持已发布的点播视频，暂不支持直播。")
    if info.get("has_drm") is True:
        raise RuntimeError("该内容受保护，无法下载。")
    return info


def _height(fmt):
    h, w = int(fmt.get("height") or 0), int(fmt.get("width") or 0)
    return min(w, h) if w and h else h


def _formats(info):
    choices = [
        f
        for f in (info.get("formats") or [info])
        if f.get("protocol") in _PROTOCOLS
        and f.get("url")
        and not f.get("has_drm")
        and not f.get("hls_aes")
    ]
    video = [f for f in choices if f.get("vcodec") != "none"]
    audio = [
        f for f in choices if f.get("vcodec") == "none" and f.get("acodec") != "none"
    ]
    return video, audio


def _choose(info, quality):
    video, audio = _formats(info)
    if not video:
        raise RuntimeError("没有可下载的普通视频轨道，暂不支持受保护或特殊协议的内容。")
    if quality and quality != "best":
        video = [f for f in video if str(_height(f)) == quality]
        if not video:
            raise RuntimeError("已选画质不可用，请重新选择画质。")
    # yt-dlp orders formats worst to best, including codec, FPS and source preferences.
    primary = max(reversed(video), key=_height)
    if primary.get("acodec") == "none" and audio:
        return [primary, audio[-1]]
    return [primary]


def _description(info, url):
    video, _ = _formats(info)
    heights = sorted({_height(f) for f in video if _height(f)}, reverse=True)
    result = {
        "url": url,
        "title": str(info.get("title") or "视频"),
        "qualities": [str(n) for n in heights],
        "duration": float(info.get("duration") or 0),
    }
    if info.get("extractor_key") == "DouyinShare":
        result["source_label"] = "抖音播放版"
    return result


def inspect_url(url: str) -> list[dict]:
    if direct := _direct(_safe_url(url)):
        return [_description(direct, url)]
    with _session() as ydl:
        info = _extract(ydl, url)
        if "entries" not in info:
            _choose(info, "best")
            return [_description(info, url)]
        items = []
        for item in info["entries"]:
            if not item:
                continue
            link = item.get("webpage_url") or item.get("url") or ""
            if link == url and item.get("formats"):
                link = f"{url}#steady-entry={_entry_id(item)}"
            if not link.startswith(("https://", "http://")) or link == url:
                continue
            items.append(_description(item, link))
        if not items:
            raise RuntimeError("未能列出合集内的视频，请粘贴单条视频的页面链接。")
        return items


def _run(program, args, timeout):
    binary = tool(program)
    if not binary:
        raise RuntimeError(f"缺少 {program} 组件，请使用完整发布包。")
    try:
        proc = subprocess.run(
            [binary, *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(f"{program} 运行失败或超时，已保留下载素材。") from None
    if proc.returncode:
        if program == "ffprobe":
            raise RuntimeError("文件检查失败，内容不完整或格式不受支持。")
        raise RuntimeError(
            "合并失败，请检查可用空间和目录权限。已保留素材，重试时可继续合并。"
        )
    return proc.stdout


_INPUT = [
    "-protocol_whitelist",
    "file",
    "-format_whitelist",
    "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,mpegts,mpeg,mpegvideo,flv,avi,ogg,aac,mp3,h264,hevc",
]


def _verify(path, need_audio, duration, *, player=None):
    raw = _run(
        "ffprobe",
        [
            "-v",
            "error",
            *_INPUT,
            "-show_entries",
            "stream=codec_type,width,height:format=duration",
            "-of",
            "json",
            str(path),
        ],
        90,
    )
    meta = json.loads(raw)
    streams = meta.get("streams", [])
    if not any(
        s["codec_type"] == "video" and s.get("width") and s.get("height")
        for s in streams
    ):
        raise RuntimeError("校验未通过，文件缺少有效的视频画面。")
    if need_audio and not any(s["codec_type"] == "audio" for s in streams):
        raise RuntimeError("校验未通过，文件缺少预期的声音轨道。")
    seconds = meta.get("format", {}).get("duration")
    if player:
        heights = {_height(s) for s in streams if s["codec_type"] == "video"}
        if (
            heights != {player["height"]}
            or path.stat().st_size != player["size"]
            or seconds is None
            or abs(float(seconds) - duration) > 1.5
        ):
            raise RuntimeError("下载结果与抖音播放源的清晰度、大小或时长不符。")
    if seconds is not None:
        actual = float(seconds)
        if (
            not math.isfinite(actual)
            or actual <= 0
            or (duration and actual + max(2, duration * 0.02) < duration)
        ):
            raise RuntimeError("成品时长过短，可能有缺失的片段。")


def _finish(work, plan, emit):
    if plan.get("ext") not in _DIRECT or len(plan.get("keys", [])) not in (1, 2):
        raise RuntimeError("本地任务信息损坏，请重新添加链接。")
    tracks = [work / f"track-{i}.media" for i in range(len(plan["keys"]))]
    if not all(p.is_file() and p.stat().st_size > 0 for p in tracks):
        raise RuntimeError("下载素材不完整，请重试下载。")
    result = work / ("finished." + plan["ext"])
    if plan["merge"]:
        emit(
            "merging",
            message="正在合并音视频" if len(tracks) == 2 else "正在整理视频封装",
        )
        args = ["-nostdin", "-hide_banner", "-v", "error", "-xerror", "-y"]
        for path in tracks:
            args.extend([*_INPUT, "-i", str(path)])
        args.extend(
            [
                "-map",
                "0:v:0",
                "-map",
                "1:a:0" if len(tracks) == 2 else "0:a?",
                "-c",
                "copy",
            ]
        )
        _run("ffmpeg", [*args, str(result)], 3600)
    else:
        # Do not copy or remux a complete HTTP file, even for verification.
        result = tracks[0]
    emit("verifying", message="正在检查视频文件")
    _verify(result, plan["audio"], plan["duration"], player=plan.get("player"))
    if not plan["merge"]:
        result = result.replace(work / ("finished." + plan["ext"]))
    return result, plan["title"]


def _hash(data):
    return hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


def _key(info, track):
    return _hash(
        [
            info.get("extractor_key"),
            info.get("id"),
            track.get("format_id"),
            track.get("vcodec"),
            track.get("acodec"),
            track.get("width"),
            track.get("height"),
            track.get("protocol"),
            track.get("language"),
            track.get("filesize"),
            info.get("duration"),
        ]
    )


def _output_format(tracks):
    primary = tracks[0]
    if len(tracks) == 1 and primary["protocol"] in _HTTP:
        ext = primary.get("ext", "mp4").lower()
        return ext if ext in _DIRECT else "mkv"
    if all(f.get("ext") in {"m4a", "mp4", "m4v", "mov"} for f in tracks):
        return "mp4"
    if all(f.get("ext") in {"weba", "webm"} for f in tracks):
        return "webm"
    return "mkv"


def download(
    url: str, quality: str, work: Path, fetch, emit, restart
) -> tuple[Path, str]:
    """Use a private work directory per task. Never persist temporary track URLs."""
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    # Never publish the legacy watermarked cache after upgrading a paused job.
    is_douyin = bool(douyin._target(url)) if not _direct(url) else False
    request = _hash([url, quality, "douyin-player-v1"] if is_douyin else [url, quality])
    file = work / "media.json"
    previous = metadata(file)
    if previous.get("request") == request and previous.get("ready"):
        if previous.get("player"):
            emit(
                "verifying",
                actual_quality=str(previous["player"]["height"]),
                source_label="抖音播放版",
            )
        if not previous.get("merge") and previous.get("ext") in _DIRECT:
            done = work / ("finished." + previous["ext"])
            if done.is_file():
                emit("verifying", message="正在检查已完成的视频")
                _verify(
                    done,
                    previous["audio"],
                    previous["duration"],
                    player=previous.get("player"),
                )
                return done, previous["title"]
        if all(
            (work / f"track-{i}.media").exists() for i in range(len(previous["keys"]))
        ):
            return _finish(work, previous, emit)
    emit("resolving", message="正在解析视频")
    with nullcontext() if _direct(_safe_url(url)) else _session() as ydl:
        info = _extract(ydl, url)
        if "entries" in info:
            raise RuntimeError("该链接包含多个视频，请先解析并选择要下载的条目。")
        tracks = _choose(info, quality)
        keys = [_key(info, track) for track in tracks]
        title = str(info.get("title") or "视频")
        plan = {
            "request": request,
            "title": title,
            "keys": keys,
            "ext": _output_format(tracks),
            "audio": len(tracks) > 1 or tracks[0].get("acodec") not in (None, "none"),
            "duration": float(info.get("duration") or 0),
            "merge": (
                len(tracks) > 1
                or tracks[0]["protocol"] not in _HTTP
                or tracks[0].get("ext") not in _DIRECT
            ),
            "ready": False,
        }
        if info.get("extractor_key") == "DouyinShare":
            track = tracks[0]
            plan["player"] = {"height": _height(track), "size": track["filesize"]}
            plan["duration"] = track["duration"]
            emit(
                "resolving",
                title=title,
                actual_quality=str(_height(track)),
                source_label="抖音播放版",
            )
        old_keys = previous.get("keys", [])
        # Resolve every remote track before replacing a complete cached track.
        stale = [
            work / f"track-{i}.media"
            for i, key in enumerate(keys)
            if i >= len(old_keys)
            or old_keys[i] != key
            or previous.get("request") != request
        ]
        if any(p.exists() for p in stale):
            restart()
            for path in stale:
                path.unlink(missing_ok=True)
        write_json(file, plan)
        for i, (track, key) in enumerate(zip(tracks, keys)):
            dest = work / f"track-{i}.media"
            if dest.is_file() and dest.stat().st_size:
                continue
            phase = (
                "正在下载声音"
                if i
                else ("正在下载画面" if len(tracks) > 1 else "正在下载视频")
            )
            emit("downloading", title=title, message=phase)
            if track["protocol"] in _HTTP:
                fetch(
                    _safe_url(track["url"]),
                    dest,
                    dict(track.get("http_headers") or {}),
                    key,
                )
            else:
                download_stream(ydl, track, dest, key, emit, restart)
        plan["ready"] = True
        write_json(file, plan)
    return _finish(work, plan, emit)
