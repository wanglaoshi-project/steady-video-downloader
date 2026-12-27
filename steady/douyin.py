"""Resolve Douyin public share pages, without desktop cookies or signed API calls."""

import json
import re
from urllib.parse import parse_qs, urljoin, urlsplit

import requests

_SHARE = "https://www.iesdouyin.com/share/video/{}/"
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


def _format(video):
    for url in (video.get("play_addr") or {}).get("url_list") or []:
        p = urlsplit(url)
        if (
            p.scheme != "https"
            or not p.hostname
            or p.username is not None
            or p.port is not None
        ):
            continue
        if not any(p.hostname == d or p.hostname.endswith("." + d) for d in _MEDIA):
            continue
        # The dimensions on the work itself may describe the original upload.
        # Prefer the rendition advertised by the public player.
        ratio = parse_qs(p.query).get("ratio", [""])[0]
        match = re.fullmatch(r"([0-9]{2,4})p", ratio)
        return {
            "format_id": "share-" + (ratio if match else "default"),
            "url": url,
            "protocol": "https",
            "ext": "mp4",
            "height": int(match[1]) if match else None,
            "http_headers": {
                "User-Agent": _MOBILE,
                "Referer": "https://www.iesdouyin.com/",
            },
        }
    raise RuntimeError(_NO_VIDEO)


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
                obj.get("allow_download") in (False, 0)
                for obj in (item, status, control)
            )
            or item.get("prevent_download")
            or video.get("has_drm")
        ):
            raise RuntimeError(_PRIVATE)
        if item.get("images"):
            raise RuntimeError("该抖音链接为图文作品，请复制视频作品的链接。")
        caption = (item.get("desc") or "").strip()
        title = caption.splitlines()[0].partition(" #")[0].strip() if caption else ""
        return {
            "id": ident,
            "extractor_key": "DouyinShare",
            "title": title or f"抖音视频 {ident}",
            "duration": int(video.get("duration") or 0) / 1000,
            "formats": [_format(video)],
        }
    except requests.RequestException:
        raise RuntimeError("连接抖音分享页失败，请检查网络后重试。") from None
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise RuntimeError(_NO_VIDEO) from None
