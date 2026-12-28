"""Opt-out clipboard notifications; do not fetch or retain arbitrary copied text."""

import sys
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QFrame

from .links import extract_urls
from .products import is_product
from .style import apply_theme
from .widgets import box, button, domain, label


def private_clipboard(mime):
    excluded = (
        "ExcludeClipboardContentFromMonitorProcessing",
        "CanIncludeInClipboardHistory",
        "org.nspasteboard.ConcealedType",
        "x-kde-passwordmanagerhint",
    )
    return any(key in name for name in mime.formats() for key in excluded)


class LinkNotice(QFrame):
    """A non-activating notification without desktop notification history."""

    def __init__(self, owner):
        flags = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        super().__init__(owner, flags)
        apply_theme(self)
        self.setObjectName("panel")
        self.setWindowTitle("稳下 · 剪贴板")
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedWidth(360)
        root = box(self, margins=(16, 12, 14, 15), spacing=7)
        line = box(horizontal=True)
        self.title = label(style="name")
        line.addWidget(self.title, 1)
        line.addWidget(button("", self.hide, "close", "action", tip="忽略"))
        root.addLayout(line)
        self.site = label(style="hint", elide=True)
        root.addWidget(self.site)
        actions = box(horizontal=True)
        actions.addStretch()
        self.select = button("选视频和画质", lambda: self.choose(True))
        actions.addWidget(self.select)
        actions.addWidget(
            button("一键下载", lambda: self.choose(False), "download", "primary")
        )
        root.addLayout(actions)
        self.expire = QTimer(self)
        self.expire.setSingleShot(True)
        self.expire.timeout.connect(self.hide)
        self.urls = []

    def choose(self, manual):
        urls = self.urls
        self.hide()
        owner = self.parentWidget()
        if owner.isMinimized():
            owner.showNormal()
        owner.raise_()
        owner.activateWindow()
        owner.submit(urls, manual, from_clipboard=True)

    def hideEvent(self, event):
        self.expire.stop()
        self.urls = []
        super().hideEvent(event)

    def present(self, urls):
        self.urls = urls
        self.select.setText(
            "选商品素材" if all(map(is_product, urls)) else "选视频和画质"
        )
        self.title.setText(f"稳下   ·   发现 {len(urls)} 条链接")
        self.site.setText("、".join(dict.fromkeys(domain(url) for url in urls)))
        self.adjustSize()
        screen = self.parentWidget().screen().availableGeometry()
        self.move(
            screen.right() - self.width() - 22, screen.bottom() - self.height() - 22
        )
        self.show()
        self.expire.start(15000)


class ClipboardMonitor(QObject):
    links = Signal(list)
    denied = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.enabled = False
        self.recent = {}
        self.wayland = QApplication.platformName().startswith("wayland")
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.read)

    def enable(self, enabled):
        if self.enabled == enabled:
            return
        self.enabled = enabled
        clipboard = QApplication.clipboard()
        if enabled:
            clipboard.dataChanged.connect(self.changed)
            if self.wayland:
                QApplication.instance().applicationStateChanged.connect(self.activated)
        else:
            self.timer.stop()
            clipboard.dataChanged.disconnect(self.changed)
            if self.wayland:
                QApplication.instance().applicationStateChanged.disconnect(
                    self.activated
                )
            self.recent.clear()

    def activated(self, state):
        if state == Qt.ApplicationActive:
            self.changed()

    def changed(self):
        if self.enabled:
            self.timer.start(150)

    def read(self):
        if not self.enabled or QApplication.activeModalWidget() is not None:
            return
        if self.wayland and QApplication.applicationState() != Qt.ApplicationActive:
            return
        clipboard = QApplication.clipboard()
        if clipboard.ownsClipboard():
            return
        try:
            mime = clipboard.mimeData()
            if not mime or not mime.hasText():
                return
            if private_clipboard(mime):
                return
            text = mime.text()
            if sys.platform == "darwin" and not text:
                self.denied.emit()
                return
            if len(text) > 262144:
                return
            urls = extract_urls(text)
        except (RuntimeError, PermissionError):
            self.denied.emit()
            return
        if urls:
            self.filter_new(urls)

    def filter_new(self, urls):
        now = time.monotonic()
        # Short-lived hashes only. A duplicate check never needs the URL again.
        self.recent = {k: v for k, v in self.recent.items() if v > now}
        found = [u for u in urls if hash(u) not in self.recent]
        if found:
            self.recent.update((hash(u), now + 30) for u in found)
            self.links.emit(found)
