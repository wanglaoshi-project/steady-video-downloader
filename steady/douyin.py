"""Resolve Douyin public share pages, without desktop cookies or signed API calls."""

import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlsplit

import requests

from .links import valid_url

_SHARE = "https://www.iesdouyin.com/share/video/{}/"
_PLAYER = "https://aweme.snssdk.com/aweme/v1/play/"
_MAX_CANDIDATES = 8
_MOBILE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1"
)
_PAGES = {
    "www.douyin.com",
    "douyin.com",
    "m.douyin.com",
    "www.iesdouyin.com",
    "iesdouyin.com",
}
_MEDIA = (
    "snssdk.com",
    "douyinvod.com",
    "douyin.com",
    "iesdouyin.com",
    "zjcdn.com",
    "bytecdn.cn",
)
_DATA = re.compile(r"window\._ROUTER_DATA\s*=\s*")
_NO_VIDEO = "抖音分享页未提供该作品的公开视频。请确认作品可访问，或重新复制分享链接。"
_PRIVATE = "该抖音作品限制访问或保存，无法下载。"
_SHORT_ERROR = "抖音短链接无法跳转到视频。请在抖音中重新复制该作品的分享链接。"
_NO_PLAYER = "未找到可验证的抖音播放源，已跳过带水印的分享版。"


def _target(url):
    """Only canonical public video pages and short links can trigger a request."""
    p = urlsplit(url)
    if (
        p.scheme not in ("http", "https")
        or p.username is not None
        or p.port is not None
    ):
        return None
    if p.hostname == "v.douyin.com":
        match = re.fullmatch(r"/([a-zA-Z0-9_-]+)/?", p.path)
        if not match:
            raise RuntimeError(_SHORT_ERROR)
        return f"https://v.douyin.com/{match[1]}/", None
    if p.hostname not in _PAGES:
        return None
    modal = parse_qs(p.query).get("modal_id", [""])[0]
    match = re.fullmatch(r"/(?:share/)?video/([0-9]{10,24})/?", p.path)
    if re.fullmatch(r"[0-9]{10,24}", modal):
        ident = modal
    elif match:
        ident = match[1]
    else:
        return None
    return _SHARE.format(ident), ident


def _page(session, url, ident):
    for _ in range(4):
        with session.get(
            url,
            headers={"User-Agent": _MOBILE},
            allow_redirects=False,
            timeout=(8, 18),
            proxies=requests.utils.get_environ_proxies(url),
            stream=True,
        ) as response:
            if response.is_redirect:
                dest = _target(urljoin(url, response.headers["Location"]))
                if not dest or dest[0] == url or (ident and dest[1] != ident):
                    raise RuntimeError(_SHORT_ERROR if not ident else _NO_VIDEO)
                url, ident = dest
                continue
            if response.status_code in (401, 403):
                raise RuntimeError(_PRIVATE)
            if response.status_code == 429:
                raise RuntimeError("访问抖音过于频繁，请稍后重试。")
            if response.status_code != 200 or not ident:
                raise RuntimeError(_NO_VIDEO if ident else _SHORT_ERROR)
            body = bytearray()
            for block in response.iter_content(65536):
                body.extend(block)
                if len(body) > 4 * 1024 * 1024:
                    raise RuntimeError(_NO_VIDEO)
            return ident, body.decode("utf-8", errors="replace")
    raise RuntimeError(_SHORT_ERROR)


def _item(html, ident):
    # Decode only the JSON value. Never evaluate scripts in a downloaded page.
    marker = _DATA.search(html)
    if marker:
        state, _ = json.JSONDecoder().raw_decode(html, marker.end())
        for route in state["loaderData"].values():
            if not isinstance(route, dict):
                continue
            result = route.get("videoInfoRes") or {}
            if result.get("status_code", 0) != 0:
                continue
            for item in result.get("item_list") or []:
                if str(item.get("aweme_id")) == ident:
                    return item
    raise RuntimeError(_NO_VIDEO)


def is_media_url(url):
    """Validate both player candidates and each subsequent redirect."""
    if not isinstance(url, str) or not valid_url(url):
        return False
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or p.port is not None
        or not re.fullmatch(r"[a-z0-9.-]+", p.hostname)
        or not any(p.hostname == h or p.hostname.endswith("." + h) for h in _MEDIA)
        or "playwm" in unquote(p.path).lower()
    ):
        return False
    fields = parse_qs(p.query)
    return not any(
        value.lower() not in {"0", "false", "none"}
        for k, values in fields.items()
        if k.lower() in {"watermark", "is_watermark", "logo_name"}
        for value in values
    )


def _player_choices(video, address):
    """Use only a matching, public video ID from the standard Douyin player."""
    uri = address.get("uri")
    if not isinstance(uri, str) or not re.fullmatch(r"[\w-]{1,128}", uri, re.ASCII):
        return
    for source in address.get("url_list") or []:
        if not isinstance(source, str) or not valid_url(source):
            continue
        p = urlsplit(source)
        if (
            p.scheme != "https"
            or p.netloc != "aweme.snssdk.com"
            or p.path.rstrip("/") not in {"/aweme/v1/playwm", "/aweme/v1/play"}
        ):
            continue
        query = parse_qs(p.query, keep_blank_values=True)
        if query.get("video_id") != [uri] or query.keys() - {
            "video_id",
            "ratio",
            "line",
            "logo_name",
        }:
            continue
        short = min(int(video.get(key) or 0) for key in ("width", "height"))
        for size in (720, 1080, 1440, 2160):
            if size == 720 or short >= size:
                params = {"video_id": uri, "ratio": f"{size}p", "line": 0}
                yield _PLAYER + "?" + urlencode(params)
        return


def _restricted(entry):
    return (
        entry.get("allow_download") in (False, 0, "0", "false")
        or entry.get("prevent_download")
        or entry.get("has_drm")
    )


def _candidates(video):
    """Bound network work and select only one mirror per published rendition."""
    primary = video.get("play_addr") or {}
    choices = dict.fromkeys(_player_choices(video, primary))
    addresses = [
        primary,
        video.get("play_addr_h264"),
        video.get("play_addr_265"),
        video.get("play_addr_h265"),
    ]
    for rate in video.get("bit_rate") or []:
        if isinstance(rate, dict) and not _restricted(rate):
            addresses.append(rate.get("play_addr"))
    for address in addresses:
        if not isinstance(address, dict) or _restricted(address):
            continue
        for url in address.get("url_list") or []:
            if not is_media_url(url):
                continue
            parsed = urlsplit(url)
            if parsed.hostname == "aweme.snssdk.com" and address.get("uri"):
                ids = parse_qs(parsed.query).get("video_id")
                if ids and ids != [address["uri"]]:
                    continue
            choices[url] = None
            break
        if len(choices) >= _MAX_CANDIDATES:
            break
    return list(choices)


def _probe(url, headers):
    from .mp4probe import probe

    return probe(url, headers)


def _formats(video):
    candidates = _candidates(video)
    if not candidates:
        raise RuntimeError(_NO_PLAYER)
    duration = int(video.get("duration") or 0) / 1000
    headers = {"User-Agent": _MOBILE, "Referer": "https://www.iesdouyin.com/"}

    def measure(url):
        try:
            info = _probe(url, headers.copy())
            if not is_media_url(info["url"]):
                return None
            if min(info["width"], info["height"], info["filesize"]) <= 0:
                return None
            seconds = info["duration"]
            if not math.isfinite(seconds) or seconds <= 0:
                return None
            # Exclude previews and renditions with an appended platform outro.
            if duration and abs(seconds - duration) > 1.5:
                return None
            return info
        except (
            RuntimeError,
            requests.RequestException,
            ValueError,
            TypeError,
            KeyError,
        ):
            return None

    # A requested 1440p variant can deliver the same 1080p track as a lower
    # request. Keep one verified file per actual short side, favouring bitrate.
    by_size = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for item in pool.map(measure, candidates):
            if not item:
                continue
            size = min(item["width"], item["height"])
            previous = by_size.get(size)
            if previous and (
                previous["filesize"] / previous["duration"]
                >= item["filesize"] / item["duration"]
            ):
                continue
            by_size[size] = item
    if not by_size:
        raise RuntimeError(_NO_PLAYER)
    return [
        {
            "format_id": f"player-{size}p",
            "url": item["url"],
            "protocol": "https",
            "ext": "mp4",
            "width": item["width"],
            "height": item["height"],
            "filesize": item["filesize"],
            "duration": item["duration"],
            "http_headers": headers,
        }
        for size, item in sorted(by_size.items())
    ]


def resolve(url):
    try:
        target = _target(url)
        if not target:
            return None
        with requests.Session() as session:
            session.trust_env = False
            ident, html = _page(session, *target)
        item = _item(html, ident)
        status = item.get("status") or {}
        control = item.get("video_control") or {}
        video = item.get("video") or {}
        if (
            status.get("is_private")
            or status.get("is_delete")
            or any(
                _restricted(obj)
                for obj in (item, status, control, video, video.get("play_addr") or {})
            )
        ):
            raise RuntimeError(_PRIVATE)
        if item.get("images"):
            raise RuntimeError("该抖音链接为图文作品，请复制视频作品的链接。")
        caption = (item.get("desc") or "").strip()
        title = caption.splitlines()[0].partition(" #")[0].strip() if caption else ""
        formats = _formats(video)
        return {
            "id": ident,
            "extractor_key": "DouyinShare",
            "title": title or f"抖音视频 {ident}",
            "duration": formats[-1]["duration"],
            "formats": formats,
        }
    except requests.RequestException:
        raise RuntimeError("连接抖音分享页失败，请检查网络后重试。") from None
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise RuntimeError(_NO_VIDEO) from None
