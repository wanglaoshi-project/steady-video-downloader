"""Purely local parsing for paste and clipboard events."""

import re
from urllib.parse import urlsplit

_URL = re.compile(
    r"""https?://[^\s<>"'“”‘’【】。，、；！：？（）\u200b]+""", re.IGNORECASE
)
_DOUYIN_SHARE = re.compile(
    r"^https?://v\.douyin\.com/[a-z0-9_-]+/(?=[^\x00-\x7f])", re.IGNORECASE
)


def valid_url(url: str) -> bool:
    try:
        if (
            len(url) > 16384
            or "\\" in url
            or any(c.isspace() or ord(c) < 32 for c in url)
        ):
            return False
        parts = urlsplit(url)
        return (
            parts.scheme in ("http", "https")
            and bool(parts.hostname)
            and parts.username is None
            and parts.port != 0
        )
    except ValueError:
        return False


def extract_urls(text: str) -> list[str]:
    result = {}
    for match in _URL.finditer(text):
        item = match.group().rstrip(".,;!?…")
        if short := _DOUYIN_SHARE.match(item):
            item = short[0]
        for left, right in (("(", ")"), ("[", "]"), ("{", "}")):
            while item.endswith(right) and item.count(left) < item.count(right):
                item = item[:-1]
        if valid_url(item):
            result[item] = None
    return list(result)
