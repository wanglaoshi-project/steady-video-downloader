"""Public-player metadata from a generated MP4, without a live site."""

import io
import json
import struct

import pytest
import requests

from steady import douyin, media, mp4probe
from steady.selftest import make_clip
from steady.transfer import RestartBudget

PAGE = "https://www.douyin.com/video/7000000000000000001"
SOURCE = "https://aweme.snssdk.com/aweme/v1/play/?video_id=sample&ratio=1080p"
MEDIA = "https://media.zjcdn.com/video.mp4?private=do-not-log"


@pytest.fixture
def mp4(tmp_path):
    return make_clip(tmp_path).read_bytes()


def box(tag, data):
    return struct.pack(">I4s", 8 + len(data), tag) + data


def mock_server(monkeypatch, payload, *, redirect=MEDIA, failure=None):
    requests_seen = []

    def request(session, method, url, **options):
        assert session.trust_env is False
        assert options["allow_redirects"] is False
        assert url in {SOURCE, MEDIA}
        response = requests.Response()
        response.url = url
        response.status_code = 200
        response.raw = io.BytesIO()
        if url == SOURCE:
            response.status_code = 302
            response.headers["Location"] = redirect
        elif method.upper() == "HEAD":
            response.headers["Content-Length"] = str(len(payload))
        else:
            assert options["stream"]
            first, last = map(int, options["headers"]["Range"][6:].split("-"))
            requests_seen.append((first, last))
            response.status_code = 200 if failure == "full" else 206
            if failure == "offset":
                first += 1
            response.headers["Content-Range"] = f"bytes {first}-{last}/{len(payload)}"
            response.raw = io.BytesIO(payload[first : last + 1])
        return response

    monkeypatch.setattr(requests.Session, "request", request)
    return requests_seen


def test_measure_mp4_at_end_without_media_requests(monkeypatch, mp4):
    movie = mp4probe._child(mp4, b"moov")
    data = box(b"mdat", bytes(20000)) + box(b"moov", movie)
    reads = mock_server(monkeypatch, data)
    found = mp4probe.probe(SOURCE, {})
    assert (found["width"], found["height"]) == (320, 180)
    assert found["duration"] == pytest.approx(1, abs=0.01)
    assert found["url"] == MEDIA
    assert found["filesize"] == len(data)
    assert reads == [(0, 7), (20008, 20015), (20016, len(data) - 1)]


@pytest.mark.parametrize(
    "case", ["full", "offset", "drm", "broken", "large", "outside"]
)
def test_invalid_probe(monkeypatch, case):
    payload = box(b"moov", bytes(50))
    if case == "drm":
        payload = box(b"pssh", bytes(50))
    if case == "broken":
        payload = bytes(128)
    if case == "large":
        payload = box(b"moov", bytes(mp4probe._MAX_HEADER + 1))
    target = "https://other.invalid/private" if case == "outside" else MEDIA
    reads = mock_server(monkeypatch, payload, redirect=target, failure=case)
    with pytest.raises(RuntimeError) as error:
        mp4probe.probe(SOURCE, {})
    assert "private" not in str(error.value)
    assert all(last < 8 for _, last in reads)


def test_new_download_ignores_finished_share_copy(monkeypatch, tmp_path, mp4):
    work = tmp_path / "queue"
    work.mkdir()
    old = work / "finished.mp4"
    old.write_bytes(b"outdated")
    (work / "media.json").write_text(
        json.dumps(
            {
                "request": media._hash([PAGE, "best"]),
                "ready": True,
                "merge": False,
                "title": "old",
                "ext": "mp4",
                "duration": 1,
                "audio": False,
            }
        )
    )
    mock_server(monkeypatch, mp4)
    sample = {
        "aweme_id": "7000000000000000001",
        "desc": "sample",
        "video": {"duration": 1000, "play_addr": {"url_list": [SOURCE]}},
    }
    monkeypatch.setattr(douyin, "_page", lambda *args: ("7000000000000000001", ""))
    monkeypatch.setattr(douyin, "_item", lambda *args: sample)
    events = []

    def emit(status, **fields):
        events.append(fields)

    def fetch(url, destination, headers, key):
        assert url == MEDIA
        destination.write_bytes(mp4)

    result = media.inspect_url(PAGE)[0]
    assert result["qualities"] == ["180"]
    assert result["source_label"] == "抖音播放版"
    path, title = media.download(
        PAGE, "best", work, fetch, emit, RestartBudget(work, emit)
    )
    assert path.read_bytes() == mp4 and title == "sample"
    assert "do-not-log" not in (work / "media.json").read_text("utf-8")
    assert any(item.get("actual_quality") == "180" for item in events)
    with pytest.raises(RuntimeError, match="清晰度"):
        media._verify(path, False, 1, player={"height": 1080, "size": len(mp4)})
