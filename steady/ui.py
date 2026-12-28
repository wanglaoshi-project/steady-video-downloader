"""Steady desktop window. A single queue is shared by all three input paths."""

import os
import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import QDir, QSettings, QStandardPaths, Qt, QTemporaryDir, QTimer
from PySide6.QtGui import QKeySequence, QShortcut, QTextOption
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFileDialog,
    QFrame,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QWidget,
)

from . import __version__
from .icons import EMPTY, LOGO, art, icon
from .links import extract_urls
from .products import is_product
from .style import GREEN, RED, apply_theme
from .widgets import (
    FINISHED,
    ClipboardSwitch,
    TaskRow,
    box,
    button,
    human_size,
    label,
    open_folder,
)
from .widgets_clipboard import ClipboardMonitor, LinkNotice
from .widgets_inspect import InspectDialog
from .widgets_product import ProductDialog

FILTERS = ("全部", "进行中", "已完成", "未完成")


def matches(state, index):
    if index == 1:
        return state not in FINISHED and state != "paused"
    if index == 2:
        return state == "done"
    if index == 3:
        return state in {"paused", "failed", "cancelled"}
    return True


class MainWindow(QMainWindow):
    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.self_test = os.getenv("STEADY_SELF_TEST") == "1"
        if self.self_test:
            self.scratch = QTemporaryDir()
            self.settings = QSettings(
                self.scratch.filePath("test.ini"), QSettings.IniFormat
            )
        else:
            self.settings = QSettings("Steady", "Steady")
        self.rows = {}
        self.order = []
        self.shown = 60
        self.current = []
        self.monitor = ClipboardMonitor(self)
        self.monitor.links.connect(self.suggest)
        self.monitor.denied.connect(self.denied)
        self.notice = LinkNotice(self)
        self.setWindowIcon(icon("logo", size=64))
        self.setWindowTitle("稳下 Steady · 视频与商品素材下载")
        self.setMinimumSize(734, 530)
        self.resize(930, 706)
        apply_theme(self)
        central = QWidget()
        self.setCentralWidget(central)
        page = box(central, spacing=0)
        page.addWidget(self.header())
        body = box(margins=(25, 20, 25, 12), spacing=16)
        body.addWidget(self.composer())
        body.addWidget(self.queue(), 1)
        footer = box(horizontal=True)
        self.status_text = label(style="tiny", elide=True)
        footer.addWidget(self.status_text, 1)
        self.version = label(f"Steady   v{__version__}", "tiny")
        footer.addWidget(self.version)
        body.addLayout(footer)
        page.addLayout(body, 1)

        geometry = self.settings.value("window")
        if geometry:
            self.restoreGeometry(geometry)
        else:
            rect = self.screen().availableGeometry()
            self.resize(min(930, rect.width() - 32), min(706, rect.height() - 66))
        self.message_timer = QTimer(self)
        self.message_timer.setSingleShot(True)
        self.message_timer.timeout.connect(self.summary)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(450)
        self.refresh()
        self.switch.toggled.connect(self.toggle)
        self.switch.setChecked(self.settings.value("clipboard", True, type=bool))
        for key in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(key), self, activated=self.quick)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.focus_entry)
        QShortcut(QKeySequence("Ctrl+Shift+V"), self, activated=self.paste)
        self.entry.setFocus()

    def header(self):
        bar = QWidget()
        bar.setObjectName("header")
        bar.setAttribute(Qt.WA_StyledBackground)
        top = box(bar, horizontal=True, margins=(26, 14, 23, 14), spacing=10)
        logo = label()
        logo.setPixmap(art(LOGO, 37, 37))
        top.addWidget(logo)
        top.addWidget(label("稳下", "brand"))
        top.addWidget(label("Steady", "word"))
        top.addStretch()
        self.switch = ClipboardSwitch()
        self.switch.setToolTip(
            "只在本机识别复制的链接，确认后才联网。\n系统不允许后台读取时，可切回窗口或手动粘贴。"
        )
        top.addWidget(self.switch)
        line = label(style="divider")
        line.setFixedSize(1, 19)
        top.addWidget(line)
        top.addWidget(button("打开下载目录", self.open_downloads, "folder", "flat"))
        return bar

    def composer(self):
        panel = QFrame()
        panel.setObjectName("panel")
        root = box(panel, margins=(20, 13, 20, 17), spacing=11)
        row = box(horizontal=True, spacing=5)
        row.addWidget(label("视频或商品链接", "title"))
        self.link_count = label(style="pill")
        self.link_count.hide()
        row.addSpacing(4)
        row.addWidget(self.link_count)
        row.addStretch()
        self.entry = QPlainTextEdit()
        self.entry.setAccessibleName("视频或商品链接")
        self.entry.setPlaceholderText(
            "粘贴视频、淘宝、1688 或阿里巴巴商品链接，支持批量下载"
        )
        self.entry.setTabChangesFocus(True)
        self.entry.setWordWrapMode(QTextOption.WrapAnywhere)
        self.entry.setFixedHeight(78)
        self.clear = button("清空", self.entry.clear, style="flat")
        self.clear.hide()
        row.addWidget(self.clear)
        row.addWidget(
            button("粘贴", self.paste, "clip", "flat", tip="从剪贴板添加链接")
        )
        root.addLayout(row)
        root.addWidget(self.entry)
        self.entry.textChanged.connect(self.count_links)

        line = box(horizontal=True, spacing=9)
        mark = label()
        mark.setPixmap(icon("folder", size=18).pixmap(18, 18))
        line.addWidget(mark)
        self.folder_name = label(style="hint", elide=True)
        self.folder_name.mode = Qt.ElideMiddle
        default = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        self.folder = self.settings.value(
            "folder", default or str(Path.home() / "Downloads")
        )
        self.folder_name.setText(QDir.toNativeSeparators(self.folder))
        line.addWidget(self.folder_name, 1)
        line.addWidget(
            button("更改", self.choose_folder, style="flat", tip="更改新任务的保存位置")
        )
        line.addSpacing(13)
        self.select_product = button("商品素材", self.product_picker)
        self.select_product.setToolTip("选择商品图片和视频，或导入浏览器中复制的商品页")
        line.addWidget(self.select_product)
        self.select_quality = button("选视频和画质", self.manual, "tune")
        line.addWidget(self.select_quality)
        self.download = button("一键下载", self.quick, "download", "primary")
        key = "⌘ + Enter" if sys.platform == "darwin" else "Ctrl + Enter"
        self.download.setToolTip(
            f"下载最高可用画质的视频和商品页可识别的全部素材（{key}）"
        )
        line.addWidget(self.download)
        root.addLayout(line)
        return panel

    def queue(self):
        panel = QFrame()
        panel.setObjectName("panel")
        root = box(panel, margins=(1, 0, 1, 8), spacing=0)
        line = box(horizontal=True, margins=(19, 13, 15, 13), spacing=3)
        line.addWidget(label("下载任务", "title"))
        line.addSpacing(4)
        self.total_count = label("0", "pill")
        line.addWidget(self.total_count)
        line.addSpacing(16)
        self.tabs = QButtonGroup(self)
        for i, text in enumerate(FILTERS):
            tab = button(text, self.filter_changed, style="tab")
            tab.setCheckable(True)
            self.tabs.addButton(tab, i)
            tab.setChecked(i == 0)
            line.addWidget(tab)
        line.addStretch()
        self.clean = button(
            "清理记录",
            self.clear_records,
            "clear",
            "flat",
            tip="清理已完成和已取消的记录",
        )
        line.addWidget(self.clean)
        root.addLayout(line)
        self.empty = QWidget()
        empty = box(self.empty, margins=(8, 0, 8, 10), spacing=5)
        empty.addStretch()
        self.illustration = label()
        self.illustration.setPixmap(art(EMPTY, 170, 99))
        empty.addWidget(self.illustration, alignment=Qt.AlignCenter)
        self.empty_title = label("还没有下载任务", "title")
        self.empty_hint = label(style="hint")
        empty.addWidget(self.empty_title, alignment=Qt.AlignCenter)
        empty.addWidget(self.empty_hint, alignment=Qt.AlignCenter)
        empty.addStretch()
        root.addWidget(self.empty, 1)
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rows = QWidget()
        self.tasks_layout = box(rows, spacing=0)
        self.more = button("显示更多任务", self.show_more, style="flat")
        self.tasks_layout.addWidget(self.more, alignment=Qt.AlignCenter)
        self.tasks_layout.addStretch()
        self.scroller.setWidget(rows)
        root.addWidget(self.scroller, 1)
        return panel

    def focus_entry(self):
        self.entry.setFocus()
        self.entry.selectAll()

    def count_links(self):
        text = self.entry.toPlainText()
        urls = extract_urls(text)
        count = len(urls)
        products = sum(map(is_product, urls))
        self.select_quality.setVisible(not products or products < count)
        self.clear.setVisible(bool(text))
        self.link_count.setVisible(bool(text.strip()))
        note = f"{count} 条" if count else "未识别到链接"
        if products:
            note = f"{products} 件商品"
            if count > products:
                note += f"  ·  {count - products} 条其他链接"
        self.link_count.setText(note)
        self.download.setText(f"一键下载 {count} 条" if count > 1 else "一键下载")
        if count:
            self.notice.hide()

    def paste(self):
        if self.self_test:
            return
        urls = extract_urls(QApplication.clipboard().text())
        if not urls:
            self.message("剪贴板中没有可识别的 HTTP 或 HTTPS 链接", error=True)
            self.entry.setFocus()
            return
        self.entry.appendPlainText("\n".join(urls))
        self.entry.setFocus()

    def choose_folder(self):
        chosen = QFileDialog.getExistingDirectory(
            self, "选择新任务的保存位置", self.folder
        )
        if chosen:
            self.folder = chosen
            self.folder_name.setText(QDir.toNativeSeparators(chosen))
            self.settings.setValue("folder", chosen)

    def open_downloads(self):
        open_folder(self, self.folder)

    def quick(self):
        self.submit(extract_urls(self.entry.toPlainText()), False)

    def manual(self):
        self.submit(extract_urls(self.entry.toPlainText()), True)

    def product_picker(self):
        self.choose_products(extract_urls(self.entry.toPlainText()))

    def choose_products(self, urls, *, from_clipboard=False):
        self.notice.hide()
        dialog = ProductDialog(self, [url for url in urls if is_product(url)])
        try:
            if dialog.exec() != QDialog.Accepted or not dialog.kinds:
                return
            manifest = dialog.manifest
            links = [""] if manifest else dialog.urls
            count = 0
            for url in links:
                if self.manager.add_product(url, self.folder, dialog.kinds, manifest):
                    count += 1
        except sqlite3.Error:
            self.message("无法保存任务记录，请检查磁盘空间和写入权限。", error=True)
            return
        except (ValueError, RuntimeError, OSError) as exc:
            self.message(f"添加任务失败 · {exc}", error=True)
            return
        finally:
            dialog.deleteLater()
        remaining = [url for url in urls if url not in links]
        self.added(count, len(links), from_clipboard or remaining == urls, remaining)

    def submit(self, urls, manual, *, from_clipboard=False):
        if not urls:
            self.message("请先粘贴有效的视频或商品链接", error=True)
            self.entry.setFocus()
            return
        self.notice.hide()
        videos = [url for url in urls if not is_product(url)]
        if manual and not videos:
            self.choose_products(urls, from_clipboard=from_clipboard)
            return
        remaining = []
        try:
            if manual or any(self.manager.is_playlist(url) for url in videos):
                products = [url for url in urls if is_product(url)]
                chooser = InspectDialog(self, videos, products=products)
                accepted = chooser.exec() == QDialog.Accepted
                jobs = chooser.selected
                if products and not chooser.include_products.isChecked():
                    remaining = products
                chooser.deleteLater()
                if not accepted:
                    return
            else:
                jobs = [(url, "best", "") for url in urls]
            count = 0
            for url, quality, title in jobs:
                if self.manager.add(url, self.folder, quality, title):
                    count += 1
        except sqlite3.Error:
            self.message("无法保存任务记录，请检查磁盘空间和写入权限。", error=True)
            return
        except (ValueError, RuntimeError, OSError) as exc:
            self.message(f"添加任务失败 · {exc}", error=True)
            return
        self.added(count, len(jobs), from_clipboard, remaining)

    def added(self, count, total, keep_draft, remaining):
        if not keep_draft:
            self.entry.setPlainText("\n".join(remaining))
            self.entry.setFocus()
        self.tabs.button(0).setChecked(True)
        self.filter_changed()
        skipped = total - count
        note = f"已添加 {count} 条下载任务" if count else "链接已在队列中"
        if count and skipped:
            note += f"   ·   跳过 {skipped} 条重复链接"
        self.message(note)

    def toggle(self, value):
        self.settings.setValue("clipboard", value)
        if not self.self_test:
            self.monitor.enable(value)
        if not value:
            self.notice.hide()
        self.summary()

    def denied(self):
        self.switch.setChecked(False)
        self.message(
            "无法自动读取剪贴板，已关闭识别。请在输入框中手动粘贴。", error=True
        )

    def suggest(self, urls):
        if not self.switch.isChecked():
            return
        existing = {t["url"] for t in self.current if t["status"] not in FINISHED}
        existing.update(extract_urls(self.entry.toPlainText()))
        fresh = [url for url in urls if url not in existing]
        if fresh:
            self.notice.present(fresh)

    def clear_records(self):
        items = [t for t in self.current if t["status"] in {"done", "cancelled"}]
        if not items:
            return
        question = f"清理 {len(items)} 条已完成和已取消的记录？\n已保存的文件会保留，已取消任务的临时文件将被删除。"
        if (
            QMessageBox.question(
                self, "清理记录", question, defaultButton=QMessageBox.No
            )
            == QMessageBox.Yes
        ):
            try:
                for item in items:
                    self.manager.remove(item["id"])
            except (sqlite3.Error, OSError):
                self.message("部分记录无法清理，请检查磁盘空间和写入权限。", error=True)
            self.refresh()

    def act(self, action, task_id):
        if action == "remove":
            t = next((t for t in self.current if t["id"] == task_id), None)
            if not t:
                return
            if t["status"] != "done":
                question = "移除这条记录和未完成的临时文件？移除后不能再续传。"
                if (
                    QMessageBox.question(
                        self, "移除记录", question, defaultButton=QMessageBox.No
                    )
                    != QMessageBox.Yes
                ):
                    return
        try:
            getattr(self.manager, action)(task_id)
        except sqlite3.Error:
            self.message("无法更新任务记录，请检查磁盘空间和写入权限。", error=True)
        except (ValueError, OSError, RuntimeError) as exc:
            self.message(str(exc), error=True)
        if action == "resume":
            self.tabs.button(0).setChecked(True)
        self.refresh()

    def filter_changed(self):
        self.shown = 60
        self.refresh()
        self.scroller.verticalScrollBar().setValue(0)

    def show_more(self):
        self.shown += 60
        self.refresh()

    def refresh(self):
        self.current = self.manager.tasks()
        self.total_count.setText(str(len(self.current)))
        self.clean.setEnabled(
            any(t["status"] in {"done", "cancelled"} for t in self.current)
        )
        index = self.tabs.checkedId()
        visible = [t for t in self.current if matches(t["status"], index)]
        self.more.setVisible(len(visible) > self.shown)
        visible = visible[: self.shown]
        keys = [t["id"] for t in visible]
        if not keys:
            self.empty_title.setText(
                (
                    "还没有下载任务",
                    "没有进行中的任务",
                    "暂无已完成的任务",
                    "没有未完成的任务",
                )[index]
            )
            self.empty_hint.setText(
                (
                    "粘贴链接即可下载，商品图片和视频会按商品名分文件夹",
                    "开始下载后，可在这里查看进度",
                    "下载完成后，可在这里打开文件夹",
                    "已暂停、失败或取消的任务会显示在这里",
                )[index]
            )
        self.scroller.setVisible(bool(keys))
        self.empty.setVisible(not keys)
        if keys != self.order:
            for old in set(self.order) - set(keys):
                row = self.rows.pop(old)
                self.tasks_layout.removeWidget(row)
                row.hide()
                row.deleteLater()
            for i, key in enumerate(keys):
                if key not in self.rows:
                    self.rows[key] = TaskRow(self)
                row = self.rows[key]
                if self.tasks_layout.indexOf(row) != i:
                    self.tasks_layout.insertWidget(i, row)
            self.order = keys
        for task in visible:
            self.rows[task["id"]].sync(task)
        if not self.message_timer.isActive():
            self.summary()

    def message(self, text, *, error=False):
        color = RED if error else GREEN
        self.status_text.setStyleSheet(f"color:{color};font-weight:600;")
        self.status_text.setText(text)
        self.message_timer.start(5500)

    def summary(self):
        self.status_text.setStyleSheet("")
        running = [t for t in self.current if matches(t["status"], 1)]
        if running:
            speed = sum(t["speed"] for t in running)
            note = f"进行中 {len(running)} 条   ·   {human_size(speed)}/s"
        elif self.monitor.wayland and self.switch.isChecked():
            note = "Wayland 下切回窗口可识别当前链接，也可直接粘贴"
        else:
            note = "请仅下载你有权保存的内容"
        self.status_text.setText(note)

    def closeEvent(self, event):
        self.settings.setValue("window", self.saveGeometry())
        self.settings.sync()
        self.monitor.enable(False)
        self.notice.close()
        self.timer.stop()
        super().closeEvent(event)
