"""Measure the actual public player rendition using only MP4 box metadata."""

from __future__ import annotations

import struct
import time
from urllib.parse import urljoin

import requests
from urllib3.exceptions import HTTPError

from .douyin import is_media_url

_MAX_HEADER = 6 * 1024**2
_ERROR = "无法验证抖音播放器返回的文件。"


def _boxes(data):
    pos = 0
    while pos + 8 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, pos)
        header = 8
        if length == 1:
            length = struct.unpack_from(">Q", data, pos + 8)[0]
            header = 16
        if length < header or pos + length > len(data):
            raise ValueError
        yield kind, data[pos + header : pos + length]
        pos += length


def _child(data, name):
    for tag, payload in _boxes(data):
        if tag == name:
            return payload
    raise ValueError


def _measure(movie):
    # Read the dimensions from the coded video sample entry, not the source
    # page or the requested resolution. Some players silently downscale.
    result = None
    for kind, track in _boxes(memoryview(movie)):
        if kind == b"pssh":
            raise ValueError
        if kind != b"trak":
            continue
        media = _child(track, b"mdia")
        handler = _child(media, b"hdlr")[8:12]
        if handler not in (b"vide", b"soun"):
            continue
        table = _child(_child(media, b"minf"), b"stbl")
        entries = _child(table, b"stsd")
        if entries[4:8] != b"\x00\x00\x00\x01":
            raise ValueError
        codec, description = next(_boxes(entries[8:]))
        if codec in (b"encv", b"enca"):
            raise ValueError
        if handler != b"vide":
            continue
        if codec not in (b"avc1", b"avc3", b"hvc1", b"hev1", b"av01", b"vp09", b"mp4v"):
            raise ValueError
        width, height = struct.unpack_from(">HH", description, 24)
        mdhd = _child(media, b"mdhd")
        if mdhd[0] == 1:
            scale, ticks = struct.unpack_from(">IQ", mdhd, 20)
        elif mdhd[0] == 0:
            scale, ticks = struct.unpack_from(">II", mdhd, 12)
        else:
            raise ValueError
        if (
            not scale
            or not ticks
            or not (0 < min(width, height) <= max(width, height) <= 16384)
        ):
            raise ValueError
        if result is not None:
            raise ValueError
        result = {"width": width, "height": height, "duration": ticks / scale}
    if not result:
        raise ValueError
    return result


def _request(client, url, headers):
    deadline = time.monotonic() + 20
    headers = {**headers, "Accept-Encoding": "identity"}
    for _ in range(5):
        if not is_media_url(url) or time.monotonic() > deadline:
            raise ValueError
        options = {
            "allow_redirects": False,
            "timeout": (4, 6),
            "proxies": requests.utils.get_environ_proxies(url),
        }
        with client.head(url, headers=headers, **options) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            if response.status_code != 200:
                raise ValueError
            total = int(response.headers.get("Content-Length", 0))
            if total < 32:
                raise ValueError
            break
    else:
        raise ValueError

    def read(first, length):
        if (
            length <= 0
            or length > _MAX_HEADER
            or first + length > total
            or time.monotonic() > deadline
        ):
            raise ValueError
        last = first + length - 1
        request_headers = {**headers, "Range": f"bytes={first}-{last}"}
        with client.get(url, headers=request_headers, stream=True, **options) as part:
            if (
                part.status_code != 206
                or part.headers.get("Content-Range") != f"bytes {first}-{last}/{total}"
                or part.headers.get("Content-Encoding", "identity").lower()
                != "identity"
            ):
                raise ValueError
            data = part.raw.read(length)
            if len(data) != length:
                raise ValueError
            return data

    offset = 0
    for _ in range(10):
        length, tag = struct.unpack(">I4s", read(offset, 8))
        header = 8
        if length == 1:
            length = struct.unpack(">Q", read(offset + 8, 8))[0]
            header = 16
        if length < header or offset + length > total or tag == b"pssh":
            raise ValueError
        if tag == b"moov":
            result = _measure(read(offset + header, length - header))
            return {**result, "url": url, "filesize": total}
        # Jump over media data even when the metadata is at the end.
        offset += length
    raise ValueError


def probe(url: str, headers: dict) -> dict:
    try:
        with requests.Session() as client:
            client.trust_env = False
            return _request(client, url, headers)
    except (
        ValueError,
        IndexError,
        KeyError,
        StopIteration,
        struct.error,
        OSError,
        HTTPError,
    ):
        raise RuntimeError(_ERROR) from None
