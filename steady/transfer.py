"""HTTP transfers with resumable files and a shared, durable restart budget."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import time
from pathlib import Path

import requests
from urllib3.exceptions import HTTPError as TransportError


class Expired(RuntimeError):
    """The caller may be able to refresh an expiring signed media URL."""


class Offline(RuntimeError):
    """Network temporarily unavailable; return the slot to the scheduler."""


class Retryable(RuntimeError):
    """Temporary failure before the end of a track."""


class RestartLimit(RuntimeError):
    pass


class RestartBudget:
    """An exclusive file is the source of truth even if the worker crashes."""

    def __init__(self, work: Path, emit):
        self.marker = work / "restart.used"
        self.emit = emit

    def __call__(self):
        try:
            with self.marker.open("xb") as handle:
                handle.write(b"1")
                handle.flush()
                os.fsync(handle.fileno())
        except FileExistsError:
            raise RestartLimit(
                "已经从头重下过一次，已停止自动重下。请检查网络或更换链接。"
            ) from None
        self.emit(
            "retrying",
            restarts=1,
            message="无法续传，正在从头重下（1 / 1）",
            progress=0,
            downloaded=0,
            speed=0,
        )


def write_json(path: Path, data: dict):
    stage = path.with_name(path.name + ".tmp")
    with stage.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    stage.replace(path)


def metadata(path: Path) -> dict:
    try:
        data = json.loads(path.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def disk_error(exc: OSError) -> str:
    if exc.errno == errno.ENOSPC:
        return "磁盘空间不足。清理空间后请重试。"
    if isinstance(exc, PermissionError):
        return "文件正在使用或无法写入。请检查文件权限和保存目录。"
    return "无法保存文件，请检查磁盘、文件名和保存路径。"


def _validator(headers):
    etag = headers.get("ETag", "")
    if etag.startswith('"'):
        return etag
    return headers.get("Last-Modified", "")


class _Session(requests.Session):
    """Enforce an optional asset policy on every hop including redirects."""

    def __init__(self, allowed):
        super().__init__()
        self.allowed = allowed
        self.trust_env = False

    def send(self, request, **kwargs):
        if self.allowed and not self.allowed(request.url):
            raise RuntimeError("素材地址不在支持的站点范围内。")
        return super().send(request, **kwargs)


class Transfer:
    def __init__(
        self, emit, restart, *, timeout=30, backoff=1.0, allowed=None, max_bytes=None
    ):
        self.emit, self.restart = emit, restart
        self.timeout, self.backoff = timeout, backoff
        self.allowed, self.max_bytes = allowed, max_bytes

    def __call__(self, url: str, dest: Path, headers: dict, key: str) -> Path:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(3):
            try:
                return self._once(url, dest, headers, key)
            except (requests.exceptions.SSLError, requests.exceptions.InvalidURL):
                raise RuntimeError("网址或安全证书无效，请检查原始链接。") from None
            except (requests.RequestException, TransportError, Retryable) as exc:
                if attempt == 2:
                    if isinstance(exc, requests.ConnectionError):
                        raise Offline("网络连接失败，等待恢复") from None
                    raise RuntimeError("下载中断，已保留进度，请稍后重试。") from None
                self.emit(
                    "retrying",
                    message=f"连接中断，准备续传（{attempt + 1} / 2）",
                    speed=0,
                )
                time.sleep(self.backoff * (attempt + 1))
        raise AssertionError("unreachable")

    def _once(self, url: str, dest: Path, headers: dict, key: str) -> Path:
        part = dest.with_name(dest.name + ".part")
        info = part.with_name(part.name + ".json")
        old = metadata(info)
        offset = part.stat().st_size if part.exists() else 0
        identity = hashlib.sha256(key.encode()).hexdigest()
        same = old.get("id") == identity
        total = old.get("total", 0) if same else 0
        if offset and offset == total:
            part.replace(dest)
            info.unlink(missing_ok=True)
            return dest

        # Never append unverified bytes. Without a validator, ask for a small
        # overlapping range and compare it before committing new data.
        validator = old.get("validator") if same else ""
        request_range = bool(offset and same and total and offset < total)
        overlap = 0 if validator else min(offset, 8192)
        start = offset - overlap
        req_headers = requests.structures.CaseInsensitiveDict(headers or {})
        for name in ("Range", "If-Range", "Content-Length", "Host"):
            req_headers.pop(name, None)
        req_headers["Accept-Encoding"] = "identity"
        if request_range:
            req_headers["Range"] = f"bytes={start}-"
            if validator:
                req_headers["If-Range"] = validator

        self.emit(
            "downloading",
            downloaded=offset,
            total=total,
            speed=0,
            progress=offset * 100 / total if total else 0,
            message="正在续传" if offset else "正在连接",
        )
        with _Session(self.allowed) as client:
            # Use the system proxy without implicitly forwarding .netrc secrets.
            proxies = requests.utils.get_environ_proxies(url)
            with client.get(
                url,
                headers=req_headers,
                proxies=proxies,
                stream=True,
                timeout=(min(10, self.timeout), self.timeout),
            ) as response:
                code = response.status_code
                if code in (401, 403, 404, 410):
                    raise Expired("地址失效或无访问权限，请更新原始链接。")
                if code in (408, 429) or code >= 500:
                    raise Retryable()
                invalid = code == 416 and request_range
                if not invalid and code not in (200, 206):
                    raise RuntimeError(f"服务器拒绝下载（HTTP {code}）。")
                kind = (
                    response.headers.get("Content-Type", "")
                    .partition(";")[0]
                    .strip()
                    .lower()
                )
                if code == 200 and kind in {"text/html", "application/json"}:
                    raise Expired("下载地址返回了提示页面，请刷新原始链接。")
                if (
                    response.headers.get("Content-Encoding", "identity").lower()
                    != "identity"
                ):
                    raise RuntimeError("服务器使用了不支持续传的内容编码。")
                length = response.headers.get("Content-Length", "")
                size = int(length) if length.isdecimal() else 0
                tag = _validator(response.headers)
                if code == 206:
                    match = re.fullmatch(
                        r"bytes (\d+)-(\d+)/(\d+)",
                        response.headers.get("Content-Range", ""),
                        re.IGNORECASE,
                    )
                    if not match:
                        raise RuntimeError(
                            "服务器未提供有效的分段范围，已停止以保护原文件。"
                        )
                    first, last, full = map(int, match.groups())
                    if (
                        first != (start if request_range else 0)
                        or not first <= last < full
                    ):
                        raise RuntimeError("服务器返回了错误的分段位置，已保留原进度。")
                    if size and size != last - first + 1:
                        raise RuntimeError("服务器报告的分段长度不一致。")
                    size = full
                    if request_range:
                        invalid = full != total or bool(
                            validator and tag and validator != tag
                        )
                        if not invalid and overlap:
                            with part.open("rb") as f:
                                f.seek(start)
                                invalid = response.raw.read(overlap) != f.read(overlap)
                if self.max_bytes and size > self.max_bytes:
                    raise RuntimeError("素材超过单个文件的大小限制。")
                if invalid:
                    # On the next attempt request the complete version. The
                    # original partial remains intact until a real body arrives.
                    write_json(info, {})
                    raise Retryable()
                if offset and (not request_range or code != 206):
                    self.restart()
                    offset = 0
                    with part.open("wb"):
                        pass
                write_json(
                    info,
                    {
                        "id": identity,
                        "total": size,
                        "validator": tag or (validator if offset else ""),
                    },
                )
                self._copy(response, part, offset, size)
        part.replace(dest)
        info.unlink(missing_ok=True)
        return dest

    def _copy(self, response, part, count, total):
        then, earlier = time.monotonic(), count
        first = True
        with part.open("ab" if count else "wb", buffering=0) as output:
            while True:
                # read1 returns available bytes even on very slow links.
                block = response.raw.read1(256 * 1024)
                if not block:
                    break
                if self.max_bytes and count + len(block) > self.max_bytes:
                    raise RuntimeError("素材超过单个文件的大小限制。")
                if total and count + len(block) > total:
                    raise RuntimeError("收到的内容超过文件大小，下载已停止。")
                if output.write(block) != len(block):
                    raise OSError(errno.ENOSPC, "short write")
                count += len(block)
                now = time.monotonic()
                if first or now - then >= 0.25 or count == total:
                    first = False
                    self.emit(
                        "downloading",
                        downloaded=count,
                        total=total,
                        speed=(count - earlier) / max(now - then, 0.01),
                        progress=100 * count / total if total else 0,
                        message="",
                    )
                    then, earlier = now, count
            if not count or (total and count != total):
                raise Retryable()
            os.fsync(output.fileno())
