"""Strict finite, unencrypted HLS/DASH transfers with committed fragment boundaries."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, urlencode, urljoin, urlsplit

from urllib3.exceptions import HTTPError as TransportFailure
from yt_dlp.networking import Request
from yt_dlp.networking.exceptions import HTTPError, RequestError
from yt_dlp.utils import parse_m3u8_attributes, update_url_query

from .transfer import Expired, Offline, metadata, write_json


@dataclass(frozen=True)
class Piece:
    url: str
    offset: int = 0
    size: int = 0
    duration: float = 0


def _web(url):
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
    ):
        raise RuntimeError("分片地址无效，仅支持 HTTP 或 HTTPS 视频。")
    return url


def _get(ydl, url, headers):
    try:
        return ydl.urlopen(Request(_web(url), headers=headers))
    except HTTPError as error:
        error.response.close()
        if error.status in (401, 403, 410):
            raise Expired("分片地址已过期或没有访问权限，请重新解析原链接。") from None
        raise


def _hls(ydl, track, headers):
    source = track["url"]
    data = track.get("hls_media_playlist_data")
    if not data:
        with _get(ydl, source, headers) as response:
            source = response.url
            body = response.read(16 * 1024 * 1024 + 1)
            if len(body) > 16 * 1024 * 1024:
                raise RuntimeError("分片清单过大，请检查链接。")
            data = body.decode("utf-8-sig")
    lines = [s.strip() for s in data.splitlines() if s.strip()]
    if not lines or lines[0] != "#EXTM3U":
        raise RuntimeError("没有获取到有效的 HLS 视频清单。")
    if "#EXT-X-ENDLIST" not in lines:
        raise RuntimeError("该链接是直播或未结束的播放流，仅支持点播视频。")
    extra = parse_qs(track.get("extra_param_to_segment_url") or "")
    pieces = []
    span, duration, sequence = "", 0.0, ""
    for line in lines:
        if (
            line.startswith(("#EXT-X-KEY:", "#EXT-X-SESSION-KEY:"))
            and parse_m3u8_attributes(line.partition(":")[2]).get("METHOD") != "NONE"
        ):
            raise RuntimeError("暂不支持加密或受保护的视频。")
        if line == "#EXT-X-GAP":
            raise RuntimeError("清单标明存在缺失分片，视频未完成。")
        if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            sequence = line
        if line.startswith("#EXTINF:"):
            duration = float(line.partition(":")[2].partition(",")[0])
        if line.startswith("#EXT-X-BYTERANGE:"):
            span = line.partition(":")[2]
        init = line.startswith("#EXT-X-MAP:")
        if init:
            fields = parse_m3u8_attributes(line.partition(":")[2])
            line, span = fields["URI"], fields.get("BYTERANGE", "")
        elif line.startswith("#"):
            continue
        url = _web(urljoin(source, line))
        if extra:
            url = update_url_query(url, extra)
        offset = size = 0
        if span:
            length, _, start = span.partition("@")
            size = int(length)
            if start:
                offset = int(start)
            elif pieces and pieces[-1].url == url and pieces[-1].size:
                offset = pieces[-1].offset + pieces[-1].size
            else:
                raise RuntimeError("分片清单缺少有效的字节范围。")
            if size <= 0 or offset < 0:
                raise RuntimeError("分片清单的字节范围无效。")
        pieces.append(Piece(url, offset, size, 0 if init else duration))
        span, duration = "", 0.0
    return sequence, pieces


def _dash(track):
    fragments = track.get("fragments")
    if not isinstance(fragments, (tuple, list)):
        raise TypeError("无法取得完整的点播分片列表。")
    base = track.get("fragment_base_url") or track["url"]
    extra = parse_qs(track.get("extra_param_to_segment_url") or "")
    pieces = []
    for fragment in fragments:
        path = fragment.get("url") or fragment.get("path")
        if not path or fragment.get("byte_range"):
            raise RuntimeError("不支持该 DASH 分片格式。")
        url = _web(urljoin(base, path))
        if extra:
            url = update_url_query(url, extra)
        pieces.append(Piece(url, duration=float(fragment.get("duration") or 0)))
    return "", pieces


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, separators=(",", ":")).encode()).hexdigest()


def _stable_url(url):
    # Never drop arbitrary query fields. They often select the clip or segment.
    parsed = urlsplit(url)
    ephemeral = {
        "expires",
        "expire",
        "token",
        "sig",
        "signature",
        "policy",
        "key-pair-id",
        "x-amz-signature",
        "x-amz-date",
        "x-amz-expires",
    }
    query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in ephemeral
    ]
    return parsed._replace(query=urlencode(query), fragment="").geturl()


def _piece(ydl, piece, headers, output, report):
    """Write exactly one fragment. Never append a whole 200 reply to a byte range."""
    request_headers = {**headers, "Accept-Encoding": "identity"}
    if piece.size:
        end = piece.offset + piece.size - 1
        request_headers["Range"] = f"bytes={piece.offset}-{end}"
    with _get(ydl, piece.url, request_headers) as response:
        if piece.size:
            expected = rf"bytes {piece.offset}-{end}/(?:[0-9]+|\*)"
            if response.status != 206 or not re.fullmatch(
                expected, response.headers.get("Content-Range", "")
            ):
                raise RuntimeError(
                    "服务器没有返回所请求的分片范围，已停止以免文件损坏。"
                )
        elif response.status != 200:
            raise RuntimeError("服务器返回的分片不完整。")
        mime = response.headers.get("Content-Type", "").split(";")[0].lower()
        if mime in ("text/html", "application/json", "application/xml"):
            raise RuntimeError("服务器返回的内容不是视频分片。")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise RuntimeError("分片传输编码不可用，请更换链接。")
        size = piece.size or int(response.headers.get("Content-Length") or 0)
        digest, n = hashlib.sha256(), 0
        # A slow server may send only a few bytes every ten seconds. Surface
        # those bytes to the watchdog rather than waiting for a full buffer.
        read = getattr(response.fp, "read1", response.read)
        while chunk := read(64 * 1024):
            n += len(chunk)
            if size and n > size:
                raise RequestError("分片大小不符")
            digest.update(chunk)
            if output is not None:
                output.write(chunk)
            report(n, size)
        if not n or (size and n != size):
            raise RequestError("分片传输不完整")
        return digest.hexdigest()


def download_stream(ydl, track: dict, dest: Path, key: str, emit, restart) -> Path:
    """Only checkpoint complete pieces. The journal contains no URLs or access tokens."""
    headers = dict(track.get("http_headers") or {})
    hls = track["protocol"] in ("m3u8", "m3u8_native")
    try:
        sequence, pieces = _hls(ydl, track, headers) if hls else _dash(track)
    except (KeyError, TypeError, ValueError, RequestError):
        raise RuntimeError("分片清单读取失败，请检查网络和链接后重试。") from None
    if not pieces:
        raise RuntimeError("未找到可下载的分片。")
    count = len(pieces)
    identity = _digest(
        [
            key,
            sequence,
            [(_stable_url(p.url), p.offset, p.size, p.duration) for p in pieces],
        ]
    )
    urls = _digest([p.url for p in pieces])
    data = dest.with_name(dest.name + ".segments")
    journal = dest.with_name(dest.name + ".segments.json")
    state = metadata(journal)
    last_hash = state.get("last_hash")
    committed = state.get("count", 0)
    length = state.get("length", 0)
    available = data.stat().st_size if data.is_file() else 0
    if available or committed:
        matches = (
            state.get("identity") == identity
            and 0 < committed <= count
            and 0 < length <= available
        )
        if matches and state.get("urls") != urls:
            # Only signatures changed. Check the overlap before using a refreshed URL.
            emit("resolving", message="正在核对刷新后的分片")
            try:
                matches = last_hash == _piece(
                    ydl, pieces[committed - 1], headers, None, lambda *_: None
                )
            except (RequestError, TransportFailure):
                raise RuntimeError("无法核对已下载的分片，已保留原有进度。") from None
        if not matches:
            # A first fragment interrupted before its commit is a piece retry.
            if committed or (available and not state):
                restart()
            committed = length = 0
    else:
        committed = length = 0

    def checkpoint():
        write_json(
            journal,
            {
                "identity": identity,
                "urls": urls,
                "count": committed,
                "length": length,
                "last_hash": last_hash,
            },
        )

    start, initial = time.monotonic(), length
    with data.open("r+b" if data.exists() else "w+b") as out:
        out.truncate(length)
        checkpoint()
        for index in range(committed, count):
            last_event = 0.0

            def report(n, size, index=index, length=length):
                nonlocal last_event
                now = time.monotonic()
                if now - last_event < 0.25:
                    return
                last_event = now
                emit(
                    "downloading",
                    downloaded=length + n,
                    progress=100 * (index + (n / size if size else 0)) / count,
                    speed=(length + n - initial) / max(0.1, now - start),
                    message=f"正在下载分片 {index + 1}/{count}",
                )

            for attempt in range(3):
                out.seek(length)
                out.truncate()
                report(0, 0)
                try:
                    last_hash = _piece(ydl, pieces[index], headers, out, report)
                except (RequestError, TransportFailure) as exc:
                    out.truncate(length)
                    if attempt == 2:
                        if isinstance(exc, TransportFailure):
                            raise Offline("分片连接中断，正在等待网络恢复。") from None
                        raise RuntimeError(
                            f"第 {index + 1}/{count} 个分片未完成，已保留之前的进度。"
                        ) from None
                    emit(
                        "retrying",
                        message=f"分片 {index + 1}/{count} 请求失败，正在重试 {attempt + 1}/2",
                    )
                    time.sleep(0.5 * (attempt + 1))
                    last_event = 0.0
                    continue
                out.flush()
                length, committed = out.tell(), index + 1
                checkpoint()
                break
    os.replace(data, dest)
    journal.unlink(missing_ok=True)
    return dest
