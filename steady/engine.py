"""Persistent, bounded desktop queue. Only the parent updates the database."""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import re
import shutil
import signal
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from .files import publish_file, safe_name
from .links import valid_url
from .paths import app_data
from .transfer import Expired, Offline, RestartBudget, Transfer, disk_error

ACTIVE = {"resolving", "downloading", "merging", "verifying", "retrying"}
FINISHED = {"done", "failed", "cancelled"}


def _folder(task):
    return Path(task["folder"]) / (".steady-" + task["id"])


def _clean_work(task):
    work = _folder(task)
    if (
        re.fullmatch(r"\.steady-[0-9a-f]{32}", work.name)
        and not work.is_symlink()
        and not work.is_junction()
    ):
        shutil.rmtree(work, ignore_errors=True)


def _publish(task, source: Path, title: str) -> str:
    """Publish a complete verified file, never overwrite another user's file."""
    work = _folder(task)
    if not source.resolve().is_relative_to(work.resolve()) or not source.is_file():
        raise RuntimeError("未找到已校验的视频文件。")
    ext = source.suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,8}", ext):
        raise RuntimeError("文件扩展名无效。")
    return str(publish_file(source, work.parent, safe_name(title, "video"), ext))


def _guard_children():
    """Keep processing tools in the worker lifetime on both desktop families."""
    if os.name != "nt":
        os.setsid()
        return
    import ctypes
    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.SetInformationJobObject.argtypes = [w.HANDLE, w.INT, w.LPVOID, w.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION. Keep the handle for the lifetime
    # of this process; JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE closes descendants.
    size = 144 if ctypes.sizeof(w.HANDLE) == 8 else 112
    info = ctypes.create_string_buffer(size)
    w.DWORD.from_buffer(info, 16).value = 0x2000
    if job and kernel.SetInformationJobObject(job, 9, info, size):
        kernel.AssignProcessToJobObject(job, w.HANDLE(-1))


def _worker(task, channel, timeout):
    def emit(status, **kwargs):
        channel.send((status, kwargs))

    try:
        _guard_children()
        work = _folder(task)
        work.mkdir(mode=0o700, parents=True, exist_ok=True)
        if work.is_symlink() or work.is_junction():
            raise RuntimeError("临时目录不可用，请重新添加任务。")
        restart = RestartBudget(work, emit)
        if task["restarts"] or restart.marker.exists():
            restart.marker.touch(exist_ok=True)
            emit("resolving", restarts=1)
        if task.get("product"):
            from .product_download import download_product

            result = download_product(task, work, emit, restart, timeout=timeout)
            emit("product_ready", **result)
            return

        from . import douyin
        from .media import download

        allowed = douyin.is_media_url if douyin._target(task["url"]) else None
        fetch = Transfer(emit, restart, timeout=timeout, allowed=allowed)
        for refresh in range(2):
            try:
                source, title = download(
                    task["url"], task["quality"], work, fetch, emit, restart
                )
                break
            except Expired:
                if refresh:
                    raise
                emit("resolving", message="正在更新视频地址", speed=0)
        emit("ready", source=str(source), title=title)
    except Offline as exc:
        emit("offline", message=str(exc))
    except (RuntimeError, ValueError) as exc:
        message = re.sub(r"https?://\S+", "[链接]", str(exc))[:300]
        emit("failed", message=message or "没有完成下载，请重试。")
    except OSError as exc:
        emit("failed", message=disk_error(exc))
    # Last boundary between the worker and the UI. Never disclose a private URL.
    except Exception as exc:  # noqa: BLE001
        emit(
            "failed",
            message=f"下载未完成（{type(exc).__name__}），请检查链接和组件版本。",
        )
    finally:
        channel.close()


class Manager:
    """A single scheduler serializes lifecycle transitions and guards late events."""

    def __init__(
        self, root: Path | None = None, parallel=3, timeout=30, *, worker=_worker
    ):
        self.root = Path(root or app_data())
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.root / "tasks.sqlite3", check_same_thread=False)
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, data TEXT NOT NULL)"
        )
        self.jobs = {}
        for ident, raw in self.db.execute("SELECT id,data FROM tasks ORDER BY rowid"):
            task = json.loads(raw)
            if task["status"] in ACTIVE | {"offline"}:
                task.update(status="queued", message="等待恢复", speed=0)
            self.jobs[ident] = task
        self.ctx = mp.get_context("spawn")
        self.running = {}
        self.parallel = max(1, min(8, parallel))
        self.timeout = timeout
        self.worker = worker
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread = threading.Thread(
            target=self._loop, name="Steady queue", daemon=True
        )
        self.thread.start()

    def _save(self, task):
        with self.db:
            self.db.execute(
                "INSERT INTO tasks(id,data) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                (task["id"], json.dumps(task, ensure_ascii=False)),
            )

    def tasks(self):
        with self.lock:
            rows = [dict(t) for t in reversed(self.jobs.values())]
            for row in rows:
                row.pop("manifest", None)
            return rows

    @staticmethod
    def inspect(url):
        from .media import inspect_url

        if not valid_url(url):
            raise RuntimeError("请输入有效的 HTTP 或 HTTPS 链接。")
        return inspect_url(url)

    @staticmethod
    def is_playlist(url):
        from .media import is_playlist
        from .products import is_product

        return not is_product(url) and is_playlist(url)

    def add(self, url: str, folder: str, quality: str = "best", title: str = ""):
        url = url.strip()
        if not valid_url(url) or not re.fullmatch(r"best|\d{1,5}", quality):
            raise ValueError("链接或画质无效。")
        from .products import is_product

        if is_product(url):
            return self.add_product(url, folder)
        return self._enqueue(url, folder, quality, title)

    def add_product(self, url, folder, kinds=None, manifest=None):
        from .product_download import CATEGORIES, select_assets
        from .products import is_product

        url = url.strip()
        if (url or manifest is None) and not is_product(url):
            raise ValueError("请粘贴淘宝、天猫、1688 或阿里巴巴国际站商品链接。")
        kinds = list(CATEGORIES) if kinds is None else list(dict.fromkeys(kinds))
        if not kinds or not set(kinds).issubset(CATEGORIES):
            raise ValueError("请选择需要下载的商品素材。")
        title = ""
        if manifest is not None:
            manifest = select_assets(manifest, kinds)
            title = manifest["title"]
        return self._enqueue(
            url,
            folder,
            "best",
            title,
            product=True,
            kinds=kinds,
            manifest=manifest,
            saved=0,
            count=len(manifest["assets"]) if manifest else 0,
        )

    def _enqueue(self, url, folder, quality, title, **extra):
        with self.lock:
            if any(
                t["url"] == url
                and t["status"] not in FINISHED
                and t.get("manifest") == extra.get("manifest")
                and set(t.get("kinds", [])) == set(extra.get("kinds", []))
                for t in self.jobs.values()
            ):
                return ""
            ident = uuid.uuid4().hex
            task = {
                "id": ident,
                "url": url,
                "title": title or urlsplit(url).hostname,
                "quality": quality,
                "folder": str(Path(folder).expanduser().absolute()),
                "status": "queued",
                "progress": 0.0,
                "downloaded": 0,
                "total": 0,
                "speed": 0,
                "message": "",
                "path": "",
                "restarts": 0,
                "stalls": 0,
                "offline_count": 0,
                **extra,
            }
            self._save(task)
            self.jobs[ident] = task
            return ident

    def _retire(self, ident):
        run = self.running.pop(ident, None)
        if not run:
            return
        proc = run["proc"]
        run["pipe"].close()
        if proc.is_alive():
            if os.name != "nt":
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except OSError:
                    proc.terminate()
            else:
                proc.terminate()
        proc.join(0.4)
        if proc.is_alive():
            proc.kill()
            proc.join(0.4)
        if not proc.is_alive():
            proc.close()

    def _control(self, ident, target):
        with self.lock:
            t = self.jobs.get(ident)
            if not t or t["status"] == "done":
                return
            if target == "queued":
                if t["status"] not in {"paused", "cancelled", "failed", "offline"}:
                    return
                t.update(stalls=0, offline_count=0)
            elif t["status"] in FINISHED:
                return
            self._retire(ident)
            t.update(status=target, speed=0, message="")
            self._save(t)

    def pause(self, ident):
        self._control(ident, "paused")

    def cancel(self, ident):
        self._control(ident, "cancelled")

    def resume(self, ident):
        self._control(ident, "queued")

    def remove(self, ident):
        with self.lock:
            t = self.jobs.get(ident)
            if not t:
                return
            self._retire(ident)
            with self.db:
                self.db.execute("DELETE FROM tasks WHERE id=?", (ident,))
            self.jobs.pop(ident)
            _clean_work(t)

    def _start(self, t):
        recv, send = self.ctx.Pipe(duplex=False)
        proc = self.ctx.Process(
            target=self.worker, args=(dict(t), send, self.timeout), daemon=True
        )
        try:
            proc.start()
        except OSError:
            recv.close()
            t.update(status="failed", message="无法启动下载任务。")
        else:
            self.running[t["id"]] = {
                "proc": proc,
                "pipe": recv,
                "last": time.monotonic(),
                "saved": 0,
            }
            t.update(status="resolving", message="正在解析链接", speed=0)
        finally:
            send.close()
        self._save(t)

    def _event(self, t, run, status, data):
        now = time.monotonic()
        changed = status != t["status"]
        if status in {"ready", "product_ready"}:
            if status == "product_ready":
                path = data["path"]
                size = data["downloaded"]
                t.update(saved=data["saved"], count=data["count"])
                t.pop("manifest", None)
            else:
                path = _publish(t, Path(data["source"]), str(data["title"]))
                size = Path(path).stat().st_size
            t.update(
                status="done",
                title=data["title"],
                progress=100.0,
                path=path,
                downloaded=size,
                total=size,
                message="",
                speed=0,
            )
            self._save(t)
            self._retire(t["id"])
            _clean_work(t)
            return
        if status == "offline":
            t["offline_count"] += 1
            if t["offline_count"] > 3:
                status = "failed"
                data["message"] = "多次连接失败，进度已保留。恢复网络后可手动重试。"
            else:
                t["next_at"] = time.time() + min(60, 10 * t["offline_count"])
        if status == "downloading" and data.get("downloaded", 0) > t["downloaded"]:
            t["stalls"] = 0
        if changed:
            t.update(speed=0, message="")
        t.update(status=status, **data)
        run["last"] = now
        if status in ("failed", "offline"):
            self._retire(t["id"])
            t["speed"] = 0
        if changed or "restarts" in data or now - run["saved"] >= 2:
            self._save(t)
            run["saved"] = now

    def _check(self, ident, run):
        task = self.jobs[ident]
        pipe = run["pipe"]
        for _ in range(100):
            if not pipe.poll():
                break
            try:
                status, data = pipe.recv()
            except EOFError:
                raise RuntimeError("下载进程已退出，已保留进度。") from None
            self._event(task, run, status, data)
            if ident not in self.running:
                return
        elapsed = time.monotonic() - run["last"]
        if task["status"] == "downloading" and elapsed > self.timeout + 2:
            self._retire(ident)
            task["stalls"] += 1
            if task["stalls"] > 2:
                raise RuntimeError("任务长时间没有进展，已保留进度。")
            task.update(
                status="retrying",
                next_at=time.time() + 1,
                speed=0,
                message="下载停滞，正在恢复",
            )
            self._save(task)
        elif task["status"] in {"resolving", "retrying"} and elapsed > 120:
            raise RuntimeError("连接超时，请检查网络或稍后重试。")
        elif not run["proc"].is_alive() and not pipe.poll():
            raise RuntimeError("下载进程意外结束，已保留进度。")

    def _tick(self):
        with self.lock:
            for ident, run in list(self.running.items()):
                try:
                    self._check(ident, run)
                except (RuntimeError, OSError, ValueError) as exc:
                    self._retire(ident)
                    t = self.jobs[ident]
                    t.update(
                        status="failed",
                        message=disk_error(exc)
                        if isinstance(exc, OSError)
                        else str(exc),
                        speed=0,
                    )
                    self._save(t)
            for t in self.jobs.values():
                if self.stop.is_set() or len(self.running) >= self.parallel:
                    break
                if t["id"] in self.running:
                    continue
                if t["status"] == "queued" or (
                    t["status"] in {"offline", "retrying"}
                    and time.time() >= t.get("next_at", 0)
                ):
                    self._start(t)

    def _loop(self):
        while not self.stop.wait(0.1):
            try:
                self._tick()
            except sqlite3.Error:
                self.stop.wait(1)

    def shutdown(self):
        if self.stop.is_set():
            return
        self.stop.set()
        self.thread.join()
        with self.lock:
            for ident in list(self.running):
                self._retire(ident)
                task = self.jobs[ident]
                task.update(status="queued", speed=0, message="等待恢复")
                self._save(task)
            self.db.close()
