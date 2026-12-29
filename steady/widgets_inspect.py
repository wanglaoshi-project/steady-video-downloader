"""The quality picker intentionally does not start downloads until confirmed."""

import math
import queue
import threading
from html import escape

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
)

from .style import RED, apply_theme
from .widgets import box, button, domain, label


def _inspect(manager, urls, output, stop):
    # Never touch any QObject from this thread, including after a dialog closes.
    for url in urls:
        if stop.is_set():
            return
        try:
            items = manager.inspect(url)
            if not items:
                raise RuntimeError("未找到可下载的视频")
            output.put((url, items, ""))
        except (OSError, ValueError, RuntimeError) as error:
            output.put((url, [], str(error) or "解析失败，请检查链接"))
        except Exception as exc:  # noqa: BLE001 - continue the batch on extractor errors
            output.put((url, [], f"解析失败（{type(exc).__name__}）"))


def duration(seconds):
    if not seconds or not math.isfinite(seconds) or seconds <= 0:
        return "—"
    mins, sec = divmod(int(seconds), 60)
    hr, mins = divmod(mins, 60)
    return (f"{hr}:" if hr else "") + f"{mins:02d}:{sec:02d}"


class InspectDialog(QDialog):
    def __init__(self, parent, urls, *, products=()):
        super().__init__(parent)
        self.setWindowTitle("选择视频和画质 · 稳下")
        apply_theme(self)
        self.setMinimumSize(550, 360)
        self.resize(710, 470)
        self.result_queue = queue.Queue()
        self.choices_queue = queue.Queue()
        self.loading = {}
        self.manager = parent.manager
        self.cancelled = threading.Event()
        self.total = len(urls)
        self.parsed = 0
        self.entries = []
        self.seen = set()
        self.errors = 0
        self.selected = []
        self.products = products
        root = box(self, margins=(22, 22, 22, 22), spacing=14)
        title = box(horizontal=True)
        title.addWidget(label("选择视频和画质", "title"))
        self.summary = label("正在解析链接…", "hint", elide=True)
        self.summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        title.addWidget(self.summary, 1)
        root.addLayout(title)
        frame = QFrame()
        frame.setObjectName("panel")
        content = box(frame, margins=(12, 10, 12, 10))
        head = box(horizontal=True)
        self.all = QCheckBox("全选")
        self.all.setEnabled(False)
        self.all.clicked.connect(self.toggle_all)
        head.addWidget(self.all)
        head.addStretch()
        head.addWidget(label("每条视频可单独调整画质", "hint"))
        content.addLayout(head)
        self.table = QTableWidget(0, 3)
        self.table.setAccessibleName("解析结果")
        self.table.setHorizontalHeaderLabels(["视频", "时长", "画质"])
        self.table.setStyleSheet("""
            QTableWidget { background: white; border: 0; outline: 0; }
            QHeaderView::section { background: #f3f7f6; color: #526966; padding: 7px;
                border: none; font-size: 13px; }
            QTableWidget::item { padding: 4px; border-bottom: 1px solid #eef3f1; }
            QTableWidget::item:focus { background: #eaf4f1; }
        """)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(47)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(
            Qt.AlignLeft | Qt.AlignVCenter
        )
        self.table.setColumnWidth(1, 90)
        self.table.setColumnWidth(2, 134)
        self.table.itemChanged.connect(self.update_count)
        content.addWidget(self.table)
        root.addWidget(frame, 1)
        if products:
            self.include_products = QCheckBox(
                f"同时下载 {len(products)} 件商品的全部可用图片和视频"
            )
            self.include_products.setChecked(True)
            self.include_products.toggled.connect(self.update_count)
            root.addWidget(self.include_products)
        end = box(horizontal=True)
        self.info = label(style="hint", elide=True)
        end.addWidget(self.info, 1)
        end.addWidget(button("取消", self.reject))
        self.confirm = button("下载所选", self.pick, "download", "primary")
        self.confirm.setDisabled(True)
        end.addWidget(self.confirm)
        root.addLayout(end)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.receive)
        self.timer.start(90)
        self.finished.connect(self._stop)
        threading.Thread(
            target=_inspect,
            args=(parent.manager, urls, self.result_queue, self.cancelled),
            daemon=True,
            name="steady-inspect",
        ).start()

    def _stop(self):
        self.cancelled.set()
        self.timer.stop()

    def receive(self):
        if self.loading:
            self.receive_choices()
        self.table.blockSignals(True)
        try:
            while not self.result_queue.empty():
                url, items, error = self.result_queue.get_nowait()
                self.parsed += 1
                if error:
                    self.errors += 1
                    row = self.table.rowCount()
                    self.table.insertRow(row)
                    err = QTableWidgetItem(f"{domain(url)} · {error}")
                    err.setForeground(QColor(RED))
                    err.setToolTip(f"<qt>{escape(error)}</qt>")
                    self.table.setItem(row, 0, err)
                    self.table.setSpan(row, 0, 1, 3)
                for info in items:
                    if info["url"] in self.seen:
                        continue
                    self.seen.add(info["url"])
                    self.append(info, len(items) > 1)
        finally:
            self.table.blockSignals(False)
        if self.parsed == self.total:
            if not self.loading:
                self.timer.stop()
            self.summary.setText(
                f"共 {len(self.entries)} 条视频"
                + (f" · {self.errors} 条链接失败" if self.errors else "")
            )
        else:
            self.summary.setText(f"正在解析链接 {self.parsed + 1} / {self.total}…")
        self.update_count()

    def set_choices(self, item, quality, info):
        heights = info.get("qualities") or []
        source = info.get("source_label")
        best = "最高画质"
        name = item.data(Qt.UserRole)
        if source:
            name = f"{source} · {name}"
            if heights:
                best = f"最高可用 · {max(map(int, heights))}p"
                self.table.setColumnWidth(2, max(172, self.table.columnWidth(2)))
        item.setText(name)
        item.setToolTip(f"<qt>{escape(name)}<br/>{escape(domain(info['url']))}</qt>")
        quality.addItem(best, "best")
        for height in heights:
            quality.addItem(f"{height}p", str(height))

    def append(self, info, playlist):
        row = self.table.rowCount()
        self.table.insertRow(row)
        name = info.get("title") or domain(info["url"])
        item = QTableWidgetItem()
        item.setData(Qt.UserRole, name)
        # No accidental mass downloads when a pasted URL resolves to a playlist.
        item.setCheckState(Qt.Unchecked if playlist else Qt.Checked)
        self.table.setItem(row, 0, item)
        self.table.setItem(row, 1, QTableWidgetItem(duration(info.get("duration"))))
        quality = QComboBox()
        quality.setAccessibleName(f"{name} 的画质")
        self.set_choices(item, quality, info)
        if playlist and not info.get("qualities"):
            # Flat playlists often omit formats. Fetch only the requested item.
            quality.addItem("查看画质…", None)
            quality.activated.connect(
                lambda index: self.load_choices(info["url"], item, quality)
            )
        self.table.setCellWidget(row, 2, quality)
        self.entries.append((info, item, quality))

    def load_choices(self, url, item, control):
        if control.currentData() is not None or url in self.loading:
            return
        if len(self.loading) >= 3:
            control.setCurrentIndex(0)
            self.info.setText("正在解析其他视频，请稍后再试")
            return
        self.loading[url] = item, control
        control.setEnabled(False)
        control.setItemText(control.currentIndex(), "正在解析…")
        self.confirm.setEnabled(False)
        self.timer.start()
        threading.Thread(
            target=_inspect,
            args=(self.manager, [url], self.choices_queue, self.cancelled),
            daemon=True,
            name="steady-quality",
        ).start()

    def receive_choices(self):
        while not self.choices_queue.empty():
            url, items, error = self.choices_queue.get_nowait()
            item, control = self.loading.pop(url)
            control.clear()
            control.setEnabled(True)
            if error:
                control.addItem("最高画质", "best")
                control.setToolTip(f"<qt>{escape(error)}</qt>")
                control.addItem("重试解析", None)
            elif len(items) == 1 and items[0].get("qualities"):
                control.setToolTip("")
                self.set_choices(item, control, items[0])
            else:
                control.addItem("仅原画质", "best")

    def toggle_all(self, checked):
        self.table.blockSignals(True)
        for _, item, _ in self.entries:
            item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.table.blockSignals(False)
        self.update_count()

    def update_count(self):
        count = sum(item.checkState() == Qt.Checked for _, item, _ in self.entries)
        self.all.setChecked(bool(self.entries) and count == len(self.entries))
        self.all.setEnabled(bool(self.entries) and self.parsed == self.total)
        if self.products and self.include_products.isChecked():
            count += len(self.products)
        self.info.setText(f"已选择 {count} 条" if self.entries or count else "")
        self.confirm.setEnabled(
            bool(count) and self.parsed == self.total and not self.loading
        )

    def pick(self):
        self.selected = [
            (info["url"], control.currentData(), info.get("title") or "")
            for info, item, control in self.entries
            if item.checkState() == Qt.Checked
        ]
        if self.products and self.include_products.isChecked():
            self.selected.extend((url, "best", "") for url in self.products)
        if self.selected:
            self.accept()
