"""Small presentation components. Network operations are owned by the manager."""

from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from .icons import icon
from .style import AMBER, GREEN, MUTED, RED


def box(parent=None, *, horizontal=False, margins=(0, 0, 0, 0), spacing=8):
    kind = QHBoxLayout if horizontal else QVBoxLayout
    layout = kind(parent) if parent is not None else kind()
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def label(text="", style="", *, elide=False):
    widget = ShortLabel() if elide else QLabel()
    widget.setObjectName(style)
    widget.setTextFormat(Qt.PlainText)
    widget.setText(text)
    return widget


def button(text, callback, glyph="", style="", *, tip="", size=17):
    widget = QPushButton(text)
    widget.setObjectName(style)
    widget.setCursor(Qt.PointingHandCursor)
    widget.setAutoDefault(False)
    if glyph:
        widget.setIcon(
            icon(glyph, "#ffffff" if style == "primary" else "#48655f", size)
        )
        widget.setIconSize(QSize(size, size))
    if tip:
        widget.setToolTip(tip)
        widget.setAccessibleName(tip)
    if not text:
        widget.setFixedSize(34, 32)
    widget.clicked.connect(callback)
    return widget


class ShortLabel(QLabel):
    """Keep long paths, imported titles and backend errors within the window."""

    def __init__(self):
        super().__init__()
        self.full_text = ""
        self.mode = Qt.ElideRight
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def setText(self, text):
        self.full_text = " ".join(str(text).split())
        self.setAccessibleName(self.full_text)
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        clipped = self.fontMetrics().elidedText(
            self.full_text, self.mode, max(1, self.contentsRect().width())
        )
        if clipped != self.text():
            super().setText(clipped)
        self.setToolTip(
            f"<qt>{escape(self.full_text)}</qt>" if clipped != self.full_text else ""
        )


def domain(url):
    try:
        return (urlsplit(url).hostname or "").removeprefix("www.") or "视频链接"
    except ValueError:
        return "视频链接"


def human_size(size):
    value = max(float(size or 0), 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024


def open_folder(parent, path):
    folder = Path(path)
    if not folder.is_dir() or not QDesktopServices.openUrl(
        QUrl.fromLocalFile(str(folder.resolve()))
    ):
        QMessageBox.warning(
            parent, "无法打开目录", "目录不存在或无法访问，请检查保存位置。"
        )


class ClipboardSwitch(QAbstractButton):
    def __init__(self):
        super().__init__()
        self.setText("剪贴板识别")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.toggled.connect(
            lambda checked: self.setAccessibleDescription(
                "已开启" if checked else "已关闭"
            )
        )

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 56, 36)

    def paintEvent(self, _):
        on = self.isChecked()
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QColor("#3e5953"))
            p.drawText(
                self.rect().adjusted(4, 0, 0, 0),
                Qt.AlignVCenter | Qt.AlignLeft,
                self.text(),
            )
            x = self.width() - 40
            y = (self.height() - 20) / 2
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(GREEN if on else "#9db0ad"))
            p.drawRoundedRect(QRectF(x, y, 36, 20), 10, 10)
            p.setBrush(QColor("white"))
            p.drawEllipse(QRectF(x + (19 if on else 3), y + 3, 14, 14))
            if self.hasFocus():
                p.setPen(QColor("#72af9c"))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)


STATES = {
    "queued": ("等待中", "clock", MUTED),
    "resolving": ("解析中", "link", GREEN),
    "downloading": ("下载中", "download", GREEN),
    "retrying": ("正在恢复", "retry", AMBER),
    "offline": ("等待网络", "clock", AMBER),
    "merging": ("合并中", "film", GREEN),
    "verifying": ("校验中", "film", GREEN),
    "paused": ("已暂停", "pause", MUTED),
    "cancelled": ("已取消", "close", MUTED),
    "failed": ("未完成", "alert", RED),
    "done": ("已完成", "check", GREEN),
}
FINISHED = {"done", "cancelled", "failed"}


class TaskRow(QFrame):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.task = {}
        self.setObjectName("row")
        layout = box(self, horizontal=True, margins=(20, 12, 14, 12), spacing=13)
        self.badge = label()
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setFixedSize(39, 39)
        layout.addWidget(self.badge)
        details = box(spacing=5)
        headline = box(horizontal=True)
        self.title = label(style="name", elide=True)
        headline.addWidget(self.title, 1)
        self.status = label()
        headline.addWidget(self.status)
        details.addLayout(headline)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        details.addWidget(self.bar)
        self.detail = label(style="tiny", elide=True)
        details.addWidget(self.detail)
        layout.addLayout(details, 1)
        self.actions = box(horizontal=True, spacing=3)
        layout.addLayout(self.actions)

    def _controls(self, state):
        while self.actions.count():
            widget = self.actions.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        task_id = self.task["id"]

        def add(glyph, tip, action):
            self.actions.addWidget(
                button("", action, glyph, "action", tip=tip, size=18)
            )

        def run(action):
            return lambda: self.owner.act(action, task_id)

        if self.task.get("product") and self.task.get("path"):
            add(
                "folder", "打开商品文件夹", lambda: open_folder(self, self.task["path"])
            )
        elif state == "done":
            add("folder", "打开文件夹", lambda: open_folder(self, self.task["folder"]))
        if state == "paused":
            add("play", "继续下载", run("resume"))
        elif state in {"failed", "cancelled"}:
            add("retry", "重新尝试", run("resume"))
        elif state != "done":
            add("pause", "暂停下载", run("pause"))
        if state in FINISHED:
            add("clear", "移除记录", run("remove"))
        else:
            add("close", "取消下载", run("cancel"))

    def sync(self, task):
        if self.task == task:
            return
        state = task["status"]
        product = task.get("product")
        changed = state != self.task.get("status") or (
            product and bool(task.get("path")) != bool(self.task.get("path"))
        )
        self.task = dict(task)
        desc, glyph, color = STATES.get(state, ("处理中", "clock", MUTED))
        if changed:
            self._controls(state)
            bg = {GREEN: "#e5f5ee", MUTED: "#eef2f3", AMBER: "#fcf1df", RED: "#ffefeb"}[
                color
            ]
            self.badge.setStyleSheet(f"background:{bg}; border-radius:11px;")
            self.badge.setPixmap(icon(glyph, color, 22).pixmap(QSize(22, 22), 2))
            self.status.setStyleSheet(
                f"color:{color}; font-size:13px; font-weight:600;"
            )
            self.detail.setStyleSheet(
                f"color:{color if state == 'failed' else MUTED}; font-size:12px;"
            )
            self.bar.setVisible(
                state in {"downloading", "retrying", "paused", "offline"}
                or bool(product and state == "verifying")
            )
        host = "网页导入" if product and not task["url"] else domain(task["url"])
        title = task["title"] or host
        if self.title.full_text != title:
            self.title.setText(title)
        progress = min(100.0, max(0.0, float(task["progress"] or 0)))
        self.bar.setValue(round(progress * 10))
        if self.bar.isVisibleTo(self) and (progress or task["total"]):
            desc += f"  {progress:.1f}%"
        self.status.setText(desc)
        fields = []
        message = task["message"]
        if product:
            saved, count = task.get("saved", 0), task.get("count", 0)
            fields.append(f"已保存 {saved}/{count} 个素材" if count else "商品素材")
            message = message.removeprefix(f"已保存 {saved}/{count}，")
        if state in {"failed", "offline", "retrying"}:
            fields.append(message)
        if not product and task.get("source_label"):
            fields.append(task["source_label"])
        elif title != host:
            fields.append(host)
        if not product:
            quality = task.get("actual_quality") or task["quality"]
            fields.append("最高画质" if quality == "best" else f"{quality}p")
        if task["downloaded"]:
            size = human_size(task["downloaded"])
            if task["total"] and state != "done":
                size += " / " + human_size(task["total"])
            fields.append(size)
        if state == "downloading" and task["speed"]:
            fields.append(human_size(task["speed"]) + "/s")
        if state == "done" and task["path"] and not product:
            fields.append(Path(task["path"]).name)
        elif state not in {"failed", "offline", "retrying"} and message:
            fields.append(message)
        self.detail.setText("   ·   ".join(f for f in fields if f))
