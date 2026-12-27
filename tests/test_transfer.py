"""Deterministic HTTP fixture. No external network, cookies or user videos."""

import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic, sleep

import pytest

from steady.engine import Manager
from steady.links import extract_urls
from steady.selftest import make_clip
from steady.transfer import RestartBudget, RestartLimit, Transfer


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1")
    payload = make_clip(tmp_path).read_bytes()

    class Provider(BaseHTTPRequestHandler):
        def do_GET(self):
            current = self.path
            seen = hits.setdefault(current, [])
            value = self.headers.get("Range")
            seen.append((value, self.headers.get("If-Range")))
            if current == "/error-page.mp4" and len(seen) == 1:
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=UTF-8")
                self.end_headers()
                self.wfile.write(b"<html>address expired</html>")
                return
            partial = value and current not in (
                "/forget.mp4",
                "/limited.mp4",
                "/twice.mp4",
            )
            start = int(value[6:-1]) if partial else 0
            data = payload
            if current == "/changed.mp4" and len(seen) > 1:
                data = b"X" * len(payload)
            self.send_response(206 if partial else 200)
            self.send_header("Content-Length", str(len(data) - start))
            self.send_header("Content-Type", "video/mp4")
            if current != "/no-tag.mp4":
                self.send_header("ETag", '"two"' if data != payload else '"one"')
            if partial:
                self.send_header(
                    "Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}"
                )
            self.end_headers()
            cut = 7 * len(data) // 10
            if (
                current
                in (
                    "/slow.mp4",
                    "/hold.mp4",
                    "/forget.mp4",
                    "/changed.mp4",
                    "/no-tag.mp4",
                )
                and len(seen) == 1
            ) or current in ("/limited.mp4", "/twice.mp4"):
                self.wfile.write(data[:cut])
                self.wfile.flush()
                if current in ("/slow.mp4", "/hold.mp4") or (
                    current == "/twice.mp4" and len(seen) == 2
                ):
                    release.wait(100)
                return
            self.wfile.write(data[start:])

        def log_message(self, *args):
            pass

    hits = {}
    release = threading.Event()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        yield "http://127.0.0.1:" + str(server.server_port), payload, hits
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        t.join()


def wait_until(check, timeout=40):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if check():
            return
        sleep(0.06)
    raise AssertionError("queue timed out")


def test_parse_urls():
    u = "https://video.example/v?a=3&b=一"
    assert extract_urls(f"复制 {u}，({u})\n https://example.org/x.mp4。") == [
        u,
        "https://example.org/x.mp4",
    ]
    assert (
        extract_urls("file:///c:/test http://name:pass@host/x https://site:abc/a") == []
    )


def test_refresh_html_instead_of_caching_error_page(site, tmp_path):
    base, data, hits = site
    manager = Manager(tmp_path / "state")
    try:
        manager.add(base + "/error-page.mp4", str(tmp_path))
        wait_until(lambda: manager.tasks()[0]["status"] in {"failed", "done"})
        task = manager.tasks()[0]
        assert task["status"] == "done"
        assert Path(task["path"]).read_bytes() == data
        assert len(hits["/error-page.mp4"]) == 2
    finally:
        manager.shutdown()


@pytest.mark.parametrize(
    ("name", "restarted"), [("forget", True), ("changed", True), ("no-tag", False)]
)
def test_versions(site, tmp_path, name, restarted):
    base, data, hits = site
    state = []

    def emit(stage, **kwargs):
        state.append(stage)

    restart = RestartBudget(tmp_path, emit)
    src = f"/{name}.mp4"
    output = Transfer(emit, restart, backoff=0)(
        base + src, tmp_path / "output", {}, "v"
    )
    assert output.read_bytes() == (data if name != "changed" else b"X" * len(data))
    assert restart.marker.exists() == restarted
    assert hits[src][1][0].startswith("bytes=")


def test_restart_budget_survives_new_worker(site, tmp_path):
    base, payload, hits = site

    def emit(*a, **k):
        pass

    for _ in range(2):
        fetch = Transfer(emit, RestartBudget(tmp_path, emit), backoff=0)
        with pytest.raises(RestartLimit):
            fetch(base + "/limited.mp4", tmp_path / "video", {}, "v")
        assert (tmp_path / "video.part").read_bytes() == payload[
            : 7 * len(payload) // 10
        ]
    assert len(hits["/limited.mp4"]) == 4


def test_batch_recovers_seventy_percent(site, tmp_path):
    base, payload, hits = site
    dest = tmp_path / "中文 路径"
    dest.mkdir()
    (dest / "1.mp4").write_bytes(b"existing")
    timeout = float(os.environ.get("STEADY_TEST_STALL", "1.0"))
    manager = Manager(tmp_path / "state", timeout=timeout)
    try:
        for name in ["slow", *range(1, 10)]:
            manager.add(f"{base}/{name}.mp4", str(dest))
        assert not manager.add(f"{base}/slow.mp4", str(dest))
        wait_until(
            lambda: (
                manager.tasks()[-1]["progress"] > 60
                or manager.tasks()[-1]["status"] == "failed"
            )
        )
        stalled = monotonic()
        wait_until(
            lambda: (
                len(hits.get("/slow.mp4", [])) > 1
                or manager.tasks()[-1]["status"] == "failed"
            ),
            timeout + 10,
        )
        elapsed = monotonic() - stalled
        completed = sum(t["status"] == "done" for t in manager.tasks())
        print(
            f"elapsed to recovery {elapsed:.1f}s, {completed}/9 other jobs already finished"
        )
        assert elapsed < timeout + 5
        wait_until(
            lambda: all(t["status"] in {"done", "failed"} for t in manager.tasks()), 90
        )
        results = manager.tasks()
        assert len(results) == 10
        assert not [
            (t["title"], t["message"]) for t in results if t["status"] != "done"
        ]
        assert hits["/slow.mp4"] == [
            (None, None),
            (f"bytes={len(payload) * 7 // 10}-", '"one"'),
        ]
        assert all(
            Path(t["path"]).read_bytes() == payload and t["restarts"] == 0
            for t in results
        )
        assert (dest / "1.mp4").read_bytes() == b"existing"
        assert (dest / "1 (2).mp4").read_bytes() == payload
        manager.remove(results[0]["id"])
        assert Path(results[0]["path"]).exists()
    finally:
        manager.shutdown()


def test_pause_cancel_shutdown(site, tmp_path):
    base, payload, hits = site

    def wait_for_partial(task_id):
        # A fast local transfer can split the first write across two reads.
        # The UI throttles progress notifications; observe the actual partial
        # before the socket timeout can trigger an automatic retry.
        part = tmp_path / f".steady-{task_id}" / "track-0.media.part"
        cut = 7 * len(payload) // 10
        wait_until(lambda: part.is_file() and part.stat().st_size == cut)
        assert part.read_bytes() == payload[:cut]

    manager = Manager(tmp_path / "state", timeout=90)
    try:
        ident = manager.add(base + "/hold.mp4", str(tmp_path))
        wait_for_partial(ident)
        manager.pause(ident)
        assert manager.tasks()[0]["status"] == "paused"
        manager.shutdown()
        manager = Manager(tmp_path / "state", timeout=90)
        assert manager.tasks()[0]["status"] == "paused"
        manager.resume(ident)
        wait_until(lambda: manager.tasks()[0]["status"] == "done")
        assert Path(manager.tasks()[0]["path"]).read_bytes() == payload
        item = manager.add(base + "/slow.mp4", str(tmp_path))
        wait_for_partial(item)
        manager.cancel(item)
        assert manager.tasks()[0]["status"] == "cancelled"
        manager.shutdown()
        manager = Manager(tmp_path / "state")
        sleep(0.4)
        assert manager.tasks()[0]["status"] == "cancelled"
        assert len(hits["/slow.mp4"]) == 1
    finally:
        manager.shutdown()


def test_auto_restart_only_once_even_on_relaunch(site, tmp_path):
    base, _, hits = site
    manager = Manager(tmp_path / "state")
    try:
        manager.add(base + "/twice.mp4", str(tmp_path))
        wait_until(
            lambda: (
                manager.tasks()[0]["restarts"] == 1
                and manager.tasks()[0]["downloaded"] > 0
            )
        )
        manager.shutdown()
        manager = Manager(tmp_path / "state")
        wait_until(lambda: manager.tasks()[0]["status"] == "failed")
        assert manager.tasks()[0]["restarts"] == 1
        assert "重下过一次" in manager.tasks()[0]["message"]
        assert len(hits["/twice.mp4"]) == 3
    finally:
        manager.shutdown()
