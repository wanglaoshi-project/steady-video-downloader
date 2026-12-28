"""One queue entry per product. Expose only verified files, even on partial failure."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from .files import publish_file, safe_name
from .products import inspect_product, safe_asset_url
from .transfer import Offline, Transfer, metadata, write_json

CATEGORIES = {"main": "主图", "detail": "详情图", "sku": "规格图", "video": "商品视频"}
_LIMIT_IMAGE = 64 * 1024**2
_LIMIT_VIDEO = 2 * 1024**3


def select_assets(manifest, kinds):
    """Copy allowlisted fields only. Never save the browser document or headers."""
    assets = []
    seen = set()
    for item in manifest["assets"]:
        kind, url = item["kind"], item["url"]
        if kind not in kinds or kind not in CATEGORIES or url in seen:
            continue
        if not safe_asset_url(url) or len(url) > 16384:
            raise ValueError("商品素材地址不在支持的站点范围内。")
        seen.add(url)
        assets.append(
            {
                "kind": kind,
                "url": url,
                "label": safe_name(str(item.get("label") or ""), "", 48),
            }
        )
        if len(assets) > 300:
            raise ValueError("一次最多下载 300 个商品素材，请分类型选择。")
    if not assets:
        raise ValueError("没有找到所选类型的素材，请加载对应内容后从「商品素材」导入。")
    return {
        "title": safe_name(manifest.get("title") or "", "商品", 180),
        "assets": assets,
    }


def verify_asset(file: Path, video: bool) -> str:
    """Choose a safe extension from the content, never the URL or site-provided MIME."""
    with file.open("rb") as stream:
        header = stream.read(16)
    if video or header[4:12] in (b"ftypavif", b"ftypavis"):
        from .media import _verify

        if header[4:12] in (b"ftypavif", b"ftypavis"):
            if video:
                raise RuntimeError("商品视频地址返回了图片。")
            ext = ".avif"
        elif header[4:8] == b"ftyp":
            ext = ".mp4"
        elif header.startswith(b"\x1aE\xdf\xa3"):
            ext = ".webm"
        elif header.startswith(b"FLV"):
            ext = ".flv"
        else:
            raise RuntimeError("未收到支持的商品视频文件。")
        _verify(file, False, 0)
        return ext

    from PySide6.QtGui import QImageReader

    if header.startswith(b"\xff\xd8\xff"):
        fmt, ext = b"jpeg", ".jpg"
    elif header.startswith(b"\x89PNG\r\n\x1a\n"):
        fmt, ext = b"png", ".png"
    elif header[:6] in (b"GIF87a", b"GIF89a"):
        fmt, ext = b"gif", ".gif"
    elif header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        fmt, ext = b"webp", ".webp"
    else:
        raise RuntimeError("未收到支持的商品图片，请检查访问权限。")
    reader = QImageReader(str(file), fmt)
    reader.setAutoDetectImageFormat(False)
    size = reader.size()
    if (
        min(size.width(), size.height()) < 2
        or size.width() * size.height() > 60_000_000
        or reader.read().isNull()
    ):
        raise RuntimeError("图片损坏、为空或尺寸超出限制。")
    return ext


def _subfolder(parent, name):
    path = parent / name
    if (
        not name
        or path.name != name
        or path.parent != parent
        or name in {".", ".."}
        or path.is_symlink()
        or path.is_junction()
    ):
        raise RuntimeError("商品目录不可用，请检查保存位置。")
    path.mkdir(exist_ok=True)
    return path


def _output(work, title, journal):
    name = journal.get("name")
    if name:
        if name != safe_name(name, ""):
            raise RuntimeError("商品目录记录无效，请重新添加任务。")
        return _subfolder(work.parent, name)
    base = safe_name(title, "商品", 105)
    for index in range(1, 10001):
        folder = work.parent / (base if index == 1 else f"{base} ({index})")
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        journal.update(name=folder.name, completed={})
        write_json(work / "product.json", journal)
        return folder
    raise RuntimeError("存在太多同名商品文件夹。")


def _previous_size(folder, record):
    if not record:
        return 0
    file = folder / record["file"]
    if (
        file.parent == folder
        and file.is_file()
        and not file.is_symlink()
        and file.stat().st_size == record["size"]
    ):
        return record["size"]
    return 0


def download_product(task, work, emit, restart, *, timeout):
    plan = task.get("manifest") or inspect_product(task["url"])
    plan = select_assets(plan, task["kinds"])
    journal_path = work / "product.json"
    journal = metadata(journal_path)
    output = _output(work, plan["title"], journal)
    completed = journal["completed"]
    count = len(plan["assets"])
    indexes = Counter()
    saved = size = 0
    errors = []
    headers = {"User-Agent": "Mozilla/5.0 (compatible; Steady)"}
    if task["url"]:
        headers["Referer"] = f"https://{urlsplit(task['url']).hostname}/"

    def report(status="downloading", **data):
        progress = data.pop("progress", 0)
        data.pop("total", None)
        transferred = data.pop("downloaded", 0)
        emit(
            status,
            title=plan["title"],
            count=count,
            saved=saved,
            path=str(output),
            progress=min(100, (100 * saved + progress) / count),
            downloaded=size + transferred,
            total=0,
            **data,
        )

    for item in plan["assets"]:
        kind, url = item["kind"], item["url"]
        indexes[kind] += 1
        category = CATEGORIES[kind]
        folder = _subfolder(output, category)
        key = hashlib.sha256(f"{kind}:{url}".encode()).hexdigest()
        previous = _previous_size(folder, completed.get(key))
        if previous:
            saved += 1
            size += previous
            continue
        video = kind == "video"
        file = work / (key + ".media")
        report(message=f"正在下载{category} {indexes[kind]}", speed=0)
        fetch = Transfer(
            report,
            restart,
            timeout=timeout,
            allowed=safe_asset_url,
            max_bytes=_LIMIT_VIDEO if video else _LIMIT_IMAGE,
        )
        try:
            if not file.exists():
                fetch(url, file, headers, key)
            if file.is_symlink() or not file.is_file():
                raise RuntimeError("临时素材文件不可用。")
            report("verifying", message=f"正在校验{category}", speed=0)
            ext = verify_asset(file, video)
        except Offline:
            raise
        except (RuntimeError, ValueError) as exc:
            # One broken URL should not prevent the remaining assets being saved.
            file.unlink(missing_ok=True)
            errors.append(f"{category} {indexes[kind]} · {exc}")
            continue
        name = f"{indexes[kind]:03d}"
        if kind == "sku" and item["label"]:
            name += " " + item["label"]
        dest = publish_file(file, folder, name, ext)
        length = dest.stat().st_size
        completed[key] = {"file": dest.name, "size": length}
        write_json(journal_path, journal)
        saved += 1
        size += length
    if errors:
        report(speed=0)
        raise RuntimeError(f"已保存 {saved}/{count}，{len(errors)} 个失败。{errors[0]}")
    return {
        "path": str(output),
        "title": plan["title"],
        "count": count,
        "saved": saved,
        "downloaded": size,
    }
