"""Douyin public share pages, using synthetic IDs and no external requests."""

import json
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from steady import douyin, media
from steady.links import extract_urls

VIDEO_ID = "7000000000000000001"
SELECTED = f"https://www.douyin.com/jingxuan?modal_id={VIDEO_ID}"
WATCH = f"https://www.douyin.com/video/{VIDEO_ID}"
SHORT = "https://v.douyin.com/ShortCode/"
SHARE = f"https://www.iesdouyin.com/share/video/{VIDEO_ID}/"
SHARE_COPY = "https://aweme.snssdk.com/aweme/v1/playwm/?video_id=one&ratio=720p"
CDN = "https://media.zjcdn.com/"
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
            "play_addr": {"uri": "one", "url_list": [SHARE_COPY]},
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

    def sample(url, headers):
        assert headers["Referer"] == "https://www.iesdouyin.com/"
        player = urlsplit(url)
        assert player.path == "/aweme/v1/play/"
        query = parse_qs(player.query)
        assert query["video_id"] == ["one"]
        h = int(query["ratio"][0][:-1])
        return track(f"{h}.mp4", height=h)

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(requests.Session, "send", unexpected)
    monkeypatch.setattr(media.YoutubeDL, "extract_info", unexpected)
    monkeypatch.setattr(douyin, "_probe", sample)
    return routes, calls


def track(name, height=1080, size=2_000_000, duration=53.4):
    return {
        "url": CDN + name,
        "height": height,
        "width": height * 16 // 9,
        "filesize": size,
        "duration": duration,
    }


@pytest.mark.parametrize("url", [SELECTED, WATCH, SHORT])
def test_public_share_video(site, url):
    _, calls = site
    info = douyin.resolve(url)
    assert calls == ([SHORT, SHARE] if url == SHORT else [SHARE])
    assert info["id"] == VIDEO_ID
    assert info["title"] == "测试标题"
    assert info["duration"] == pytest.approx(53.4)
    (track,) = media._choose(info, "best")
    assert track["url"] == CDN + "1080.mp4"
    assert track["http_headers"]["Referer"]
    assert media._height(track) == 1080
    assert media._choose(info, "720")[0]["url"] == CDN + "720.mp4"
    with pytest.raises(RuntimeError):
        media._choose(info, "1440")


def test_inspect_keeps_original_link_and_actual_quality(site):
    (item,) = media.inspect_url(SHORT)
    assert item["url"] == SHORT
    assert item["title"] == "测试标题"
    assert item["qualities"] == ["1080", "720"]
    assert item["duration"] == pytest.approx(53.4)


def test_measured_dimensions_and_same_resolution_bitrate(site, monkeypatch):
    routes, _ = site
    routes[SHARE] = (
        200,
        page(
            video={
                "width": 2560,
                "height": 1440,
                "duration": 53400,
                "play_addr": {"uri": "one", "url_list": [SHARE_COPY, SHARE_COPY]},
                "bit_rate": [
                    {"play_addr": {"url_list": [CDN + "hi", CDN + "hi-backup"]}},
                    {"play_addr": {"url_list": [CDN + "hi"]}},
                    {"has_drm": True, "play_addr": {"url_list": [CDN + "locked"]}},
                ],
            }
        ),
    )
    probes = []

    def measure(url, _headers):
        probes.append(url)
        if url == CDN + "hi":
            return track("best.mp4", size=3_500_000)
        assert urlsplit(url).path == "/aweme/v1/play/"
        size = parse_qs(urlsplit(url).query)["ratio"][0]
        if size == "720p":
            return track("low.mp4", 720)
        return track("1080.mp4")

    monkeypatch.setattr(douyin, "_probe", measure)
    info = douyin.resolve(WATCH)
    assert len(probes) == len(set(probes)) == 4
    assert media._description(info, WATCH)["qualities"] == ["1080", "720"]
    assert media._choose(info, "best")[0]["url"] == CDN + "best.mp4"
    assert media._choose(info, "1080")[0]["format_id"] == "player-1080p"
    with pytest.raises(RuntimeError):
        media._choose(info, "1440")


def test_vertical_masks_failed_candidate_and_uses_verified_resolution(
    site, monkeypatch
):
    routes, _ = site
    routes[SHARE] = (
        200,
        page(
            video={
                "width": 1080,
                "height": 1920,
                "play_addr": {"url_list": [CDN + "expired"]},
                "play_addr_h264": {"url_list": [CDN + "vertical"]},
            }
        ),
    )

    def measure(url, _headers):
        if url.endswith("expired"):
            raise RuntimeError(f"{url}?token={SECRET}")
        return {**track("vertical", 1920), "width": 1080}

    monkeypatch.setattr(douyin, "_probe", measure)
    info = douyin.resolve(WATCH)
    assert media._description(info, WATCH)["qualities"] == ["1080"]
    assert SECRET not in repr(info)


@pytest.mark.parametrize(
    "bad",
    [
        SHARE_COPY,
        "https://attacker.invalid/file.mp4",
        "https://media.zjcdn.com.invalid/video",
        "https://user@media.zjcdn.com/video",
        "https://media.zjcdn.com:9080/video",
        "https://media.zjcdn.com/video?watermark=1",
        "https://media.zjcdn.com/aweme/v1/pl%61ywm",
        "https://[",
        "http://media.zjcdn.com/video",
    ],
)
def test_reject_bad_media_before_and_after_probe(site, monkeypatch, bad):
    assert not douyin.is_media_url(bad)
    monkeypatch.setattr(douyin, "_probe", lambda *args: {**track("x"), "url": bad})
    with pytest.raises(RuntimeError, match="播放源"):
        douyin.resolve(WATCH)


@pytest.mark.parametrize(
    "uri,source",
    [
        (None, SHARE_COPY),
        ("different", SHARE_COPY),
        ("different", SHARE_COPY.replace("/playwm/", "/play/")),
        ("one", SHARE_COPY + "&token=" + SECRET),
        ("one", SHARE_COPY.replace("aweme.snssdk.com", "untrusted.invalid")),
    ],
)
def test_no_unverified_fallback_or_rewriting_private_sources(
    site, monkeypatch, uri, source
):
    routes, _ = site
    routes[SHARE] = 200, page(video={"play_addr": {"uri": uri, "url_list": [source]}})
    monkeypatch.setattr(douyin, "_probe", lambda *args: pytest.fail("Unexpected probe"))
    with pytest.raises(RuntimeError, match="分享版") as error:
        douyin.resolve(WATCH)
    assert SECRET not in str(error.value)


def test_preview_outro_or_failed_probe_do_not_fall_back_to_share_copy(
    site, monkeypatch
):
    routes, _ = site
    routes[SHARE] = (
        200,
        page(
            video={
                "duration": 53400,
                "play_addr": {"uri": "one", "url_list": [SHARE_COPY]},
                "bit_rate": [
                    {"play_addr": {"url_list": [CDN + "short"]}},
                    {"play_addr": {"url_list": [CDN + "tail"]}},
                ],
            }
        ),
    )

    def measure(url, _headers):
        if url.endswith("short"):
            return track("preview", duration=12)
        if url.endswith("tail"):
            return track("share", duration=56.4)
        raise requests.Timeout(f"{url}?token={SECRET}")

    monkeypatch.setattr(douyin, "_probe", measure)
    with pytest.raises(RuntimeError, match="分享版") as error:
        douyin.resolve(WATCH)
    assert SECRET not in str(error.value)


def test_candidate_limit(site, monkeypatch):
    routes, _ = site
    routes[SHARE] = (
        200,
        page(
            video={
                "bit_rate": [
                    {"play_addr": {"url_list": [CDN + str(i)]}} for i in range(1000)
                ]
            }
        ),
    )
    calls = []

    def measure(url, _headers):
        calls.append(url)
        return track("test")

    monkeypatch.setattr(douyin, "_probe", measure)
    douyin.resolve(WATCH)
    assert len(calls) == douyin._MAX_CANDIDATES


@pytest.mark.parametrize(
    "flags",
    [
        {"video_control": {"prevent_download": True}},
        {"video": {"has_drm": True}},
        {"video": {"play_addr": {"allow_download": "0"}}},
        {"status": {"is_private": True}},
        {"status": {"is_delete": True}},
        {"allow_download": False},
    ],
)
def test_access_limits_stop_before_probing(site, monkeypatch, flags):
    routes, _ = site
    routes[SHARE] = 200, page(**flags)
    monkeypatch.setattr(douyin, "_probe", lambda *args: pytest.fail("Unexpected probe"))
    with pytest.raises(RuntimeError, match="限制访问"):
        douyin.resolve(WATCH)


def test_native_formats_skip_restricted_or_marked_assets(site, monkeypatch):
    routes, _ = site
    addr = {"url_list": [CDN + "forbidden.mp4"]}
    routes[SHARE] = (
        200,
        page(
            video={
                "bit_rate": [
                    {"allow_download": False, "play_addr": addr},
                    {"play_addr": {**addr, "has_drm": True}},
                    {"play_addr": {"url_list": [SHARE_COPY]}},
                    {"play_addr": {"url_list": [CDN + "public.mp4"]}},
                ],
            }
        ),
    )

    def measure(url, _headers):
        assert url == CDN + "public.mp4"
        return track("public.mp4")

    monkeypatch.setattr(douyin, "_probe", measure)
    assert douyin.resolve(WATCH)["formats"][0]["url"] == CDN + "public.mp4"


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
