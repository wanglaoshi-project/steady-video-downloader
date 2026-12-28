"""Choose product assets. Read copied page HTML only on explicit request."""

import queue
import sys
import threading
from collections import Counter

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QPlainTextEdit,
    QStackedWidget,
    QWidget,
)

from .links import extract_urls
from .product_download import CATEGORIES
from .products import is_product, parse_product_html
from .style import RED, apply_theme
from .widgets import box, button, label
from .widgets_clipboard import private_clipboard


def _parse_page(html, results):
    try:
        results.put((parse_product_html(html, ""), ""))
    except ValueError as error:
        results.put((None, str(error) or "没有找到商品素材，请重新复制商品页。"))
    except Exception:  # noqa: BLE001 - malformed clipboard input must not leave us busy
        results.put((None, "网页解析失败，请重新复制或改用商品链接。"))


class ProductDialog(QDialog):
    def __init__(self, parent, urls):
        super().__init__(parent)
        self.setWindowTitle("商品素材 · 稳下")
        apply_theme(self)
        self.resize(590, 398)
        self.urls = []
        self.preview = None
        self.results = queue.Queue()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.receive)
        self.finished.connect(self.timer.stop)
        root = box(self, margins=(22, 21, 22, 20), spacing=14)
        head = box(horizontal=True)
        head.addWidget(label("商品素材", "title"))
        head.addStretch()
        head.addWidget(label("淘宝  ·  天猫  ·  1688  ·  阿里巴巴国际站", "hint"))
        root.addLayout(head)

        card = QFrame()
        card.setObjectName("panel")
        body = box(card, margins=(16, 14, 16, 18), spacing=12)
        tabs = box(horizontal=True)
        self.source = QButtonGroup(self)
        self.pages = QStackedWidget()
        for index, text in enumerate(("商品链接", "导入已复制的网页")):
            tab = button(text, self.switch_source, style="tab")
            tab.setCheckable(True)
            self.source.addButton(tab, index)
            tab.setChecked(index == 0)
            tabs.addWidget(tab)
        tabs.addStretch()
        body.addLayout(tabs)
        self.pages.addWidget(self.link_page())
        self.pages.addWidget(self.clipboard_page())
        body.addWidget(self.pages, 1)

        options = box(horizontal=True, spacing=16)
        self.checks = {}
        self.preferences = dict.fromkeys(CATEGORIES, True)
        for kind, text in CATEGORIES.items():
            check = QCheckBox(text)
            check.setStyleSheet("QCheckBox:disabled {color:#899d99;}")
            check.setChecked(True)
            check.toggled.connect(self.update_count)
            self.checks[kind] = check
            options.addWidget(check)
        body.addLayout(options)
        root.addWidget(card, 1)
        end = box(horizontal=True)
        end.addWidget(label("按商品名称和素材类型分文件夹保存", "hint"), 1)
        end.addWidget(button("取消", self.reject))
        self.confirm = button("下载所选", self.accept, "download", "primary")
        end.addWidget(self.confirm)
        root.addLayout(end)
        self.entry.setPlainText("\n".join(urls))
        self.entry.textChanged.connect(self.read_links)
        self.read_links()
        self.entry.setFocus()

    def link_page(self):
        page = QWidget()
        layout = box(page)
        self.entry = QPlainTextEdit()
        self.entry.setAccessibleName("商品链接")
        self.entry.setPlaceholderText("粘贴商品链接或分享文字，支持批量添加")
        self.entry.setTabChangesFocus(True)
        self.entry.setMinimumHeight(74)
        layout.addWidget(self.entry, 1)
        self.info = label(style="hint", elide=True)
        layout.addWidget(self.info)
        return page

    def clipboard_page(self):
        page = QWidget()
        layout = box(page, spacing=10)
        key = "⌘" if sys.platform == "darwin" else "Ctrl"
        layout.addWidget(
            label(
                f"在浏览器中打开商品页，滚动加载图片，按 {key}+A 全选、{key}+C 复制。"
            )
        )
        row = box(horizontal=True)
        self.read = button("读取已复制的网页", self.import_page, "clip")
        row.addWidget(self.read)
        row.addWidget(label("只在本机解析，确认后才下载", "hint"), 1)
        layout.addLayout(row)
        self.name = label("仅能识别已复制的图片和视频链接", "name", elide=True)
        layout.addWidget(self.name)
        return page

    @property
    def manifest(self):
        return self.preview if self.pages.currentIndex() else None

    @property
    def kinds(self):
        return [k for k, c in self.checks.items() if c.isEnabled() and c.isChecked()]

    def read_links(self):
        urls = extract_urls(self.entry.toPlainText())
        self.urls = [url for url in urls if is_product(url)]
        message = (
            f"已识别 {len(self.urls)} 个商品链接"
            if self.urls
            else "需要登录或链接解析失败时，可切换到「导入已复制的网页」"
        )
        if len(urls) > len(self.urls):
            message += f"   ·   将跳过 {len(urls) - len(self.urls)} 条其他链接"
        self.info.setText(message)
        self.update_count()

    def switch_source(self):
        self.pages.setCurrentIndex(self.source.checkedId())
        self.update_count()

    def update_count(self):
        importing = self.pages.currentIndex() == 1
        counts = Counter(a["kind"] for a in (self.manifest or {}).get("assets", []))
        for kind, check in self.checks.items():
            if check.isEnabled():
                self.preferences[kind] = check.isChecked()
            enabled = not importing or bool(counts[kind])
            if check.isEnabled() != enabled:
                check.setEnabled(enabled)
                check.blockSignals(True)
                check.setChecked(enabled and self.preferences[kind])
                check.blockSignals(False)
            check.setText(
                CATEGORIES[kind] + (f" ({counts[kind]})" if importing else "")
            )
        count = sum(counts[k] for k in self.kinds) if importing else len(self.urls)
        unit = "个素材" if importing else "件商品"
        ready = bool(count and self.kinds)
        self.confirm.setEnabled(ready)
        self.confirm.setText(f"下载 {count} {unit}" if ready else "下载所选")

    def import_page(self):
        self.preview = None
        self.update_count()
        try:
            mime = QApplication.clipboard().mimeData()
            if not mime or private_clipboard(mime) or not mime.hasHtml():
                self.show_error("未找到复制的网页，请在浏览器中全选并复制商品页。")
                return
            html = mime.html()
        except (RuntimeError, PermissionError):
            self.show_error("无法读取剪贴板，请检查系统权限或改用商品链接。")
            return
        self.read.setEnabled(False)
        self.name.setStyleSheet("")
        self.name.setText("正在本机识别商品素材…")
        threading.Thread(
            target=_parse_page, args=(html, self.results), daemon=True
        ).start()
        self.timer.start(75)

    def show_error(self, message):
        self.name.setStyleSheet(f"color:{RED}")
        self.name.setText(message)

    def receive(self):
        try:
            self.preview, error = self.results.get_nowait()
        except queue.Empty:
            return
        self.timer.stop()
        self.read.setEnabled(True)
        if error:
            self.show_error(error)
        else:
            self.name.setText(self.preview["title"])
        self.update_count()
