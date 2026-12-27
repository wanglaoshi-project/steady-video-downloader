"""Douyin public share pages, using synthetic IDs and no external requests."""

import json

import pytest
import requests

from steady import douyin, media
from steady.links import extract_urls

VIDEO_ID = "7000000000000000001"
SELECTED = f"https://www.douyin.com/jingxuan?modal_id={VIDEO_ID}"
WATCH = f"https://www.douyin.com/video/{VIDEO_ID}"
SHORT = "https://v.douyin.com/ShortCode/"
SHARE = f"https://www.iesdouyin.com/share/video/{VIDEO_ID}/"
PLAY = "https://aweme.snssdk.com/aweme/v1/playwm/?video_id=one&ratio=720p"
SECRET = "private-test-parameter"


def test_share_text():
    assert extract_urls(f"看看 {SHORT}复制此链接 {WATCH} {SHORT}🎉") == [SHORT, WATCH]


def page(**changes):
    item = {
        "aweme_id": VIDEO_ID,
        "desc": "测试标题",
        "video": {
            "width": 1920,
            "height": 1080,
            "duration": 53400,
            "play_addr": {"url_list": [PLAY]},
        },
    }
    item.update(changes)
    result = {"status_code": 0, "item_list": [item]}
    data = {"loaderData": {"video_(id)/page": {"videoInfoRes": result}}}
    payload = json.dumps(data, ensure_ascii=False)
    return f"<html><script>window._ROUTER_DATA = {payload};</script></html>"


@pytest.fixture
def site(monkeypatch):
    calls = []
    routes = {SHORT: (302, SHARE), SHARE: (200, page())}

    def get(_session, url, **kwargs):
        calls.append(url)
        if url not in routes:
            pytest.fail(f"Unexpected request to {url}")
        result = routes[url]
        if isinstance(result, Exception):
            raise result
        status, value = result
        response = requests.Response()
        response.url = url
        response.status_code = status
        response.encoding = "utf-8"
        response.headers["Content-Type"] = "text/html; charset=utf-8"
        if status == 302:
            assert kwargs.get("allow_redirects") is False
            response.headers["Location"] = value
            value = ""
        response._content = value.encode()
        response._content_consumed = True
        return response

    def unexpected(*args, **kwargs):
        pytest.fail("A mocked Douyin link reached another network client")

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(requests.Session, "send", unexpected)
    monkeypatch.setattr(media.YoutubeDL, "extract_info", unexpected)
    return routes, calls


@pytest.mark.parametrize("url", [SELECTED, WATCH, SHORT])
def test_public_share_video(site, url):
    _, calls = site
    info = douyin.resolve(url)
    assert calls == ([SHORT, SHARE] if url == SHORT else [SHARE])
    assert info["id"] == VIDEO_ID
    assert info["title"] == "测试标题"
    assert info["duration"] == pytest.approx(53.4)
    (track,) = media._choose(info, "best")
    assert track["url"] == PLAY
    assert track["http_headers"]["Referer"]
    assert media._height(track) == 720
    assert media._choose(info, "720") == [track]
    with pytest.raises(RuntimeError):
        media._choose(info, "1080")


def test_inspect_keeps_original_link_and_actual_quality(site):
    (item,) = media.inspect_url(SHORT)
    assert item["url"] == SHORT
    assert item["title"] == "测试标题"
    assert item["qualities"] == ["720"]
    assert item["duration"] == pytest.approx(53.4)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.douyin.com/jingxuan",
        f"https://video.example/video/{VIDEO_ID}",
        f"https://www.douyin.com.example/video/{VIDEO_ID}",
        f"https://notdouyin.com/jingxuan?modal_id={VIDEO_ID}",
    ],
)
def test_unrelated_urls_are_left_to_other_extractors(site, url):
    _, calls = site
    assert douyin.resolve(url) is None
    assert not calls


def test_short_url_cannot_redirect_off_site(site):
    routes, calls = site
    routes[SHORT] = (
        302,
        f"https://www.iesdouyin.com.example/share/video/{VIDEO_ID}/?token={SECRET}",
    )
    with pytest.raises(RuntimeError) as error:
        douyin.resolve(SHORT)
    assert SECRET not in str(error.value)
    assert calls == [SHORT]


@pytest.mark.parametrize(
    "response",
    [
        (200, page(aweme_id="7000000000000000002", desc=SECRET)),
        (200, page(status={"allow_download": False}, desc=SECRET)),
        (200, f"<html><body>Unavailable {SECRET}</body></html>"),
        (403, f"Forbidden {SECRET}"),
        requests.Timeout(f"Timeout on {SHARE}?token={SECRET}"),
    ],
    ids=["wrong-video", "download-disabled", "error-page", "forbidden", "timeout"],
)
def test_failure_does_not_leak_private_details(site, response):
    routes, _ = site
    routes[SHARE] = response
    with pytest.raises(RuntimeError) as error:
        douyin.resolve(SELECTED)
    assert SECRET not in str(error.value)
