"""Exercise actual transfers without contacting a shopping site."""

import os
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtGui import QImage

from steady.engine import Manager, _worker
from steady.product_download import CATEGORIES, select_assets, verify_asset
from steady.selftest import make_clip
from steady.transfer import RestartBudget, Transfer


def _local_worker(task, channel, timeout):
    """Substitute only the fixture origin in this isolated child."""
    from steady import product_download

    base = os.environ["STEADY_FIXTURE_URL"]
    manifest = task["manifest"]
    for item in manifest["assets"]:
        item["url"] = base + "/" + item["url"].rsplit("/", 1)[-1]
    with patch.object(
        product_download, "safe_asset_url", lambda url: url.startswith(base + "/")
    ):
        _worker(task, channel, timeout)


def _sample():
    return {
        "title": "示例：上衣",
        "private": "not part of the manifest",
        "assets": [
            {
                "kind": kind,
                "url": f"https://img.alicdn.com/imgextra/i1/{kind}.jpg",
                "label": "蓝/白" if kind == "sku" else "",
                "extra": "private",
            }
            for kind in CATEGORIES
        ],
    }


def _finished(manager):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        task = manager.tasks()[0]
        if task["status"] in {"done", "failed"}:
            return task
        time.sleep(0.1)
    raise AssertionError("Product task timed out")


@pytest.fixture
def product_server(tmp_path, monkeypatch):
    hits = Counter()
    image = QImage(70, 70, QImage.Format_RGB32)
    image.fill(0xFF008877)
    pic = tmp_path / "sample.webp"
    assert image.save(str(pic), "WEBP")
    clip = make_clip(tmp_path)

    class Site(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            hits[self.path] += 1
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/untrusted")
                self.end_headers()
                return
            if self.path == "/detail.jpg" and hits[self.path] == 1:
                body = b"<html>login</html>"
            else:
                body = (clip if self.path == "/video.jpg" else pic).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            if self.path != "/chunked":
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1")
    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        base = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setenv("STEADY_FIXTURE_URL", base)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield base, hits
        finally:
            server.shutdown()
            thread.join()


def test_product_queue_and_partial_retry(tmp_path, product_server):
    _, hits = product_server
    state, out = tmp_path / "state", tmp_path / "out"
    old = out / "示例：上衣"
    old.mkdir(parents=True)
    manager = Manager(state, worker=_local_worker)
    try:
        ident = manager.add_product("", out, list(CATEGORIES), _sample())
        assert ident and not manager.add_product("", out, list(CATEGORIES), _sample())
        first = _finished(manager)
        assert "manifest" not in first
        # macOS temporary paths start with /private. Test the stored fields
        # directly instead of looking for strings in unrelated file paths.
        stored = manager.jobs[ident]["manifest"]
        assert set(stored) == {"title", "assets"}
        assert len(stored["assets"]) == 4
        assert all(set(item) == {"kind", "url", "label"} for item in stored["assets"])
        assert first["status"] == "failed", first
        assert first["saved"] == 3 and first["count"] == 4
        folder = Path(first["path"])
        assert folder == out / "示例：上衣 (2)"
        assert (folder / "主图/001.webp").is_file()
        assert (folder / "规格图/001 蓝_白.webp").is_file()
        assert (folder / "商品视频/001.mp4").read_bytes() == (
            tmp_path / "sample.mp4"
        ).read_bytes()
        assert not list((folder / "详情图").iterdir())
    finally:
        manager.shutdown()
    # Same folder after a full application restart. Never overwrite external files.
    other = folder / "详情图/001.webp"
    other.write_bytes(b"user")
    manager = Manager(state, worker=_local_worker)
    try:
        manager.resume(ident)
        task = _finished(manager)
        assert task["status"] == "done", task
        assert task["saved"] == 4 and task["progress"] == 100
        assert task["path"] == first["path"]
        assert "manifest" not in manager.jobs[ident]
        assert other.read_bytes() == b"user"
        assert (folder / "详情图/001 (2).webp").is_file()
        assert hits == {
            "/main.jpg": 1,
            "/sku.jpg": 1,
            "/video.jpg": 1,
            "/detail.jpg": 2,
        }
        manager.remove(ident)
        assert folder.exists() and not list(out.glob(".steady-*"))
    finally:
        manager.shutdown()


def test_asset_policy(tmp_path, product_server):
    base, hits = product_server

    def emit(*args, **kw):
        pass

    get = Transfer(
        emit,
        RestartBudget(tmp_path, emit),
        max_bytes=20,
        allowed=lambda url: url != base + "/untrusted",
    )
    for path in ["/redirect", "/chunked", "/large"]:
        with pytest.raises(RuntimeError, match="站点|大小限制"):
            get(base + path, tmp_path / "asset", {}, path)
    assert not hits["/untrusted"]
    manifest = _sample()
    manifest["assets"][0]["url"] = "https://localhost/private.jpg"
    with pytest.raises(ValueError):
        select_assets(manifest, ["main"])
    assert [a["kind"] for a in select_assets(manifest, ["sku"])["assets"]] == ["sku"]
    for content in (b"<html>", b"GIF89a", b"\xff\xd8\xffjunk"):
        file = tmp_path / "img"
        file.write_bytes(content)
        with pytest.raises(RuntimeError):
            verify_asset(file, False)


def test_auto_route(tmp_path):
    url = "https://item.taobao.com/item.htm?id=12345678"
    manager = Manager(tmp_path / "state")
    try:
        with manager.lock:
            ident = manager.add(url, str(tmp_path))
            assert manager.jobs[ident]["product"]
            assert set(manager.jobs[ident]["kinds"]) == set(CATEGORIES)
            assert not manager.add(url, str(tmp_path))
            manager.pause(ident)
            with pytest.raises(ValueError):
                manager.add_product(url, tmp_path, [])
    finally:
        manager.shutdown()
