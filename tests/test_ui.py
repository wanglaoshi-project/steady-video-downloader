"""Offscreen interaction tests. All inputs are synthetic, including clipboard text."""

import time

import pytest
from PySide6.QtCore import QMimeData, QObject, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from steady import widgets, widgets_clipboard, widgets_product
from steady.products import is_product
from steady.ui import MainWindow
from steady.widgets_inspect import InspectDialog
from steady.widgets_product import ProductDialog

LINK = "https://clips.example.org/media"
OTHER = "https://learn.example.net/demo"
PRODUCT = "https://item.taobao.com/item.htm?id=123456789012"
OFFER = "https://detail.1688.com/offer/123456789012.html"


class FakeManager:
    def __init__(self):
        self.jobs = {}
        self.checked = []

    def tasks(self):
        return list(reversed(self.jobs.values()))

    def is_playlist(self, url):
        return "/playlist" in url

    def inspect(self, url):
        self.checked.append(url)
        if "/error" in url:
            raise RuntimeError("解析失败")
        links = [LINK, OTHER] if self.is_playlist(url) else [url]
        return [
            {
                "title": "视频 " + str(i),
                "url": link,
                "duration": 60,
                "qualities": ["1080", "720"],
            }
            for i, link in enumerate(links)
        ]

    def add(self, url, folder, quality="best", title=""):
        if any(t["url"] == url for t in self.jobs.values()):
            return ""
        key = str(len(self.jobs))
        self.jobs[key] = {
            "id": key,
            "url": url,
            "folder": folder,
            "title": title,
            "status": "queued",
            "quality": quality,
            "downloaded": 0,
            "total": 0,
            "progress": 0,
            "speed": 0,
            "path": "",
            "message": "",
            "product": is_product(url),
        }
        return key

    def add_product(self, url, folder, kinds, manifest=None):
        key = self.add(url, folder, title=manifest["title"] if manifest else "")
        if key:
            self.jobs[key].update(product=True, kinds=kinds, manifest=manifest)
        return key

    def pause(self, key):
        self.jobs[key]["status"] = "paused"

    def resume(self, key):
        self.jobs[key]["status"] = "queued"

    def cancel(self, key):
        self.jobs[key]["status"] = "cancelled"

    def remove(self, key):
        del self.jobs[key]


@pytest.fixture()
def window(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("STEADY_SELF_TEST", "1")
    app = QApplication.instance() or QApplication(["steady-test"])
    widget = MainWindow(FakeManager())
    widget.setAttribute(Qt.WA_DontShowOnScreen)
    widget.notice.setAttribute(Qt.WA_DontShowOnScreen)
    widget.show()
    app.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    app.processEvents()


def wait_for_inspection(dialog):
    deadline = time.monotonic() + 4
    while dialog.parsed < dialog.total and time.monotonic() < deadline:
        QTest.qWait(20)
    assert dialog.parsed == dialog.total


def test_quick_queue_control_filter_and_clear(window, monkeypatch):
    window.entry.setPlainText("普通文字")
    window.download.click()
    assert not window.manager.jobs
    window.entry.setPlainText(f"{LINK}\n{OTHER}\n{LINK}")
    window.download.click()
    assert [item["quality"] for item in window.manager.tasks()] == ["best", "best"]
    assert window.order == ["1", "0"]
    window.rows["1"].actions.itemAt(0).widget().click()
    assert window.manager.jobs["1"]["status"] == "paused"
    window.tabs.button(3).click()
    assert window.order == ["1"]
    window.rows["1"].actions.itemAt(0).widget().click()
    assert window.order == ["1", "0"]
    window.rows["0"].actions.itemAt(1).widget().click()
    assert window.manager.jobs["0"]["status"] == "cancelled"
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes
    )
    window.clean.click()
    assert window.order == ["1"]
    window.manager.jobs["1"].update(status="done", path="demo.mp4")
    window.refresh()
    window.tabs.button(2).click()
    assert window.order == ["1"]
    window.rows["1"].actions.itemAt(1).widget().click()
    assert not window.manager.jobs and window.empty.isVisible()


def test_batch_select_quality_error_and_keep_success(window):
    dialog = InspectDialog(window, [LINK, OTHER, OTHER + "/error"])
    wait_for_inspection(dialog)
    assert dialog.errors == 1
    assert dialog.table.rowCount() == 3
    assert len(dialog.entries) == 2
    dialog.entries[0][2].setCurrentIndex(2)
    dialog.pick()
    assert [item[1] for item in dialog.selected] == ["720", "best"]
    assert window.manager.tasks() == []


def test_playback_source_and_measured_quality(window, monkeypatch):
    inspect = window.manager.inspect

    def playback(url):
        result = inspect(url)
        if url == LINK:
            result[0].update(source_label="抖音播放版", qualities=["1080", "720"])
        return result

    monkeypatch.setattr(window.manager, "inspect", playback)
    dialog = InspectDialog(window, [LINK, OTHER])
    wait_for_inspection(dialog)
    _, item, quality = dialog.entries[0]
    assert item.text() == "抖音播放版 · 视频 0"
    assert quality.currentText() == "最高可用 · 1080p"
    assert quality.currentData() == "best"
    assert dialog.entries[1][2].currentText() == "最高画质"
    quality.setCurrentIndex(2)
    dialog.pick()
    assert dialog.selected[0] == (LINK, "720", "视频 0")

    window.submit([LINK, OTHER], False)
    window.manager.jobs["0"].update(
        title="示例", source_label="抖音播放版", actual_quality="1080", status="done"
    )
    window.refresh()
    detail = window.rows["0"].detail.full_text
    assert "抖音播放版" in detail and "1080p" in detail and "最高画质" not in detail
    assert "最高画质" in window.rows["1"].detail.full_text


def test_playlist_is_opt_in_even_for_quick_download(window, monkeypatch):
    def confirm(dialog):
        wait_for_inspection(dialog)
        assert not dialog.confirm.isEnabled()
        dialog.entries[1][1].setCheckState(Qt.Checked)
        dialog.entries[1][2].setCurrentIndex(1)
        assert dialog.confirm.isEnabled()
        dialog.confirm.click()
        return QDialog.Accepted

    monkeypatch.setattr(InspectDialog, "exec", confirm)
    window.entry.setPlainText(LINK + "/playlist")
    window.quick()
    assert len(window.manager.jobs) == 1
    assert window.manager.jobs["0"]["url"] == OTHER
    assert window.manager.jobs["0"]["quality"] == "1080"


def test_clipboard_local_prompt_ignore_repeat_and_disable(window):
    assert not window.monitor.enabled  # No system clipboard access under test.
    window.monitor.filter_new([LINK])
    assert window.notice.urls == [LINK]
    window.notice.hide()
    window.monitor.filter_new([LINK])
    assert not window.notice.urls
    assert not window.manager.checked and not window.manager.jobs
    window.entry.setPlainText("手动输入的草稿")
    window.monitor.filter_new([OTHER])
    window.notice.choose(False)
    assert window.manager.jobs["0"]["url"] == OTHER
    assert window.entry.toPlainText() == "手动输入的草稿"
    window.switch.setChecked(False)
    window.suggest([LINK])
    assert not window.notice.isVisible()
    window.switch.setChecked(True)
    window.denied()
    assert not window.switch.isChecked()
    window.submit([LINK], False)
    assert len(window.manager.jobs) == 2


def test_history_pagination_does_not_lose_tasks(window):
    for i in range(65):
        window.manager.add(LINK + str(i), "/mock", title="视频" * 80)
    window.refresh()
    assert len(window.rows) == 60
    window.more.click()
    assert len(window.rows) == 65
    window.manager.jobs["64"].update(
        status="retrying", downloaded=70, total=100, progress=70, message="恢复中"
    )
    window.refresh()
    assert window.rows["64"].bar.value() == 700
    assert "70.0%" in window.rows["64"].status.text()


def test_flat_playlist_loads_only_requested_resolution(window, monkeypatch):
    inspect = window.manager.inspect

    def flat(url):
        result = inspect(url)
        if "/playlist" in url:
            for item in result:
                item["qualities"] = []
        return result

    monkeypatch.setattr(window.manager, "inspect", flat)
    dialog = InspectDialog(window, [LINK + "/playlist"])
    wait_for_inspection(dialog)
    _, item, select = dialog.entries[1]
    item.setCheckState(Qt.Checked)
    select.setCurrentIndex(1)
    select.activated.emit(1)
    assert not dialog.confirm.isEnabled()
    deadline = time.monotonic() + 4
    while dialog.loading and time.monotonic() < deadline:
        QTest.qWait(20)
    assert select.count() == 3
    assert window.manager.checked == [LINK + "/playlist", OTHER]
    select.setCurrentIndex(2)
    dialog.confirm.click()
    assert dialog.selected[0][:2] == (OTHER, "720")


def test_synthetic_clipboard_changes_and_focus_fallback(window, monkeypatch):
    class Synthetic(QObject):
        dataChanged = Signal()
        applicationStateChanged = Signal(object)
        focused = False

        def instance(self):
            return self

        def clipboard(self):
            return self

        def activeModalWidget(self):
            return None

        def applicationState(self):
            return Qt.ApplicationActive if self.focused else Qt.ApplicationInactive

        def ownsClipboard(self):
            return False

        def mimeData(self):
            return self.mime

    synthetic = Synthetic()
    synthetic.mime = QMimeData()
    synthetic.mime.setText("ordinary text")
    monkeypatch.setattr(widgets_clipboard, "QApplication", synthetic)
    monitor = window.monitor
    monitor.wayland = True
    monitor.enable(True)
    try:
        synthetic.dataChanged.emit()
        assert monitor.timer.isActive()
        monitor.timer.stop()
        synthetic.mime.setText("分享 " + LINK)
        monitor.read()
        assert not window.notice.isVisible()
        synthetic.focused = True
        synthetic.applicationStateChanged.emit(Qt.ApplicationActive)
        assert monitor.timer.isActive()
        monitor.timer.stop()
        monitor.read()
        assert window.notice.urls == [LINK]
        window.notice.hide()
        synthetic.mime.setText(OTHER)
        synthetic.mime.setData("org.nspasteboard.ConcealedType", b"1")
        monitor.read()
        assert not window.notice.urls
        assert not window.manager.checked and not window.manager.jobs
    finally:
        monitor.enable(False)
    synthetic.dataChanged.emit()
    assert not monitor.timer.isActive()


def test_product_picker_filters_and_preserves_other_links(window, monkeypatch):
    def choose(dialog):
        assert dialog.urls == [PRODUCT, OFFER]
        assert dialog.kinds == ["main", "detail", "sku", "video"]
        for control in dialog.checks.values():
            control.click()
        assert not dialog.confirm.isEnabled()
        dialog.checks["sku"].click()
        dialog.confirm.click()
        return dialog.result()

    monkeypatch.setattr(ProductDialog, "exec", choose)
    window.entry.setPlainText(f"{PRODUCT}\n{LINK}\n{OFFER}\n{PRODUCT}")
    assert window.select_quality.isVisible()
    window.select_product.click()
    assert window.entry.toPlainText() == LINK
    jobs = list(window.manager.jobs.values())
    assert [t["url"] for t in jobs] == [PRODUCT, OFFER]
    assert all(t["kinds"] == ["sku"] for t in jobs)
    assert window.manager.checked == []
    assert "商品素材" in window.rows["0"].detail.full_text


def test_product_clipboard_notice_and_cancel(window, monkeypatch):
    def cancel(dialog):
        assert dialog.urls == [PRODUCT]
        return QDialog.Rejected

    monkeypatch.setattr(ProductDialog, "exec", cancel)
    window.entry.setPlainText("草稿")
    window.monitor.filter_new([PRODUCT])
    assert window.notice.select.text() == "选商品素材"
    window.notice.select.click()
    assert not window.manager.jobs
    assert window.entry.toPlainText() == "草稿"
    window.entry.setPlainText(PRODUCT)
    assert not window.select_quality.isVisible()
    window.download.click()
    assert window.manager.jobs["0"]["product"] and not window.manager.checked


@pytest.mark.parametrize("include", [True, False])
def test_product_and_video_selection(window, monkeypatch, include):
    def choose(dialog):
        wait_for_inspection(dialog)
        assert dialog.products == [PRODUCT]
        assert window.manager.checked == [LINK]
        dialog.include_products.setChecked(include)
        dialog.entries[0][2].setCurrentIndex(1)
        dialog.confirm.click()
        return dialog.result()

    monkeypatch.setattr(InspectDialog, "exec", choose)
    window.entry.setPlainText(f"{LINK}\n{PRODUCT}")
    window.select_quality.click()
    assert window.manager.jobs["0"]["quality"] == "1080"
    assert len(window.manager.jobs) == (2 if include else 1)
    assert window.entry.toPlainText() == ("" if include else PRODUCT)


def test_explicit_page_import_preview_then_confirm(window, monkeypatch):
    class Synthetic:
        calls = 0
        mime = QMimeData()

        def clipboard(self):
            self.calls += 1
            return self

        def mimeData(self):
            return self.mime

    synthetic = Synthetic()
    monkeypatch.setattr(widgets_product, "QApplication", synthetic)
    fake_page = """
      <h1>样品</h1><p>private text</p>
      <div class="gallery"><img src="https://img.alicdn.com/a.jpg"></div>
      <div class="sku"><img src="https://img.alicdn.com/b.jpg"></div>
    """

    def choose(dialog):
        dialog.source.button(1).click()
        assert not dialog.confirm.isEnabled()
        assert not synthetic.calls
        synthetic.mime.setHtml(fake_page)
        synthetic.mime.setData("org.nspasteboard.ConcealedType", b"1")
        dialog.read.click()
        assert not dialog.timer.isActive()
        assert not dialog.confirm.isEnabled()
        synthetic.mime.removeFormat("org.nspasteboard.ConcealedType")
        dialog.read.click()
        deadline = time.monotonic() + 4
        while dialog.timer.isActive() and time.monotonic() < deadline:
            QTest.qWait(20)
        assert not window.manager.jobs
        assert dialog.name.full_text == "样品"
        assert dialog.kinds == ["main", "sku"]
        assert dialog.checks["sku"].text() == "规格图 (1)"
        assert not dialog.checks["video"].isEnabled()
        assert not dialog.checks["video"].isChecked()
        dialog.checks["main"].click()
        dialog.source.button(0).click()
        assert dialog.kinds == ["detail", "sku", "video"]
        dialog.source.button(1).click()
        assert "1 个素材" in dialog.confirm.text()
        dialog.confirm.click()
        return dialog.result()

    monkeypatch.setattr(ProductDialog, "exec", choose)
    window.entry.setPlainText(LINK)
    window.select_product.click()
    assert window.entry.toPlainText() == LINK
    item = window.manager.jobs["0"]
    assert item["kinds"] == ["sku"]
    assert item["manifest"]["title"] == "样品"
    assert len(item["manifest"]["assets"]) == 2
    assert "private text" not in repr(item)
    assert "网页导入" in window.rows["0"].detail.full_text


@pytest.mark.parametrize("status", ["failed", "done"])
def test_product_folder_for_completed_or_partial_task(window, status, monkeypatch):
    window.submit([PRODUCT], False)
    task = window.manager.jobs["0"]
    task.update(
        title="样品" * 100,
        status=status,
        path="/mock/样品",
        count=3,
        saved=2 if status == "failed" else 3,
        message="已保存 2/3，部分失败" if status == "failed" else "",
    )
    window.refresh()
    row = window.rows["0"]
    assert f"已保存 {task['saved']}/3 个素材" in row.detail.full_text
    assert row.detail.full_text.count("已保存") == 1
    assert "最高画质" not in row.detail.full_text
    opened = []
    monkeypatch.setattr(widgets, "open_folder", lambda _, path: opened.append(path))
    row.actions.itemAt(0).widget().click()
    assert opened == [task["path"]]
    if status == "failed":
        assert "部分失败" in row.detail.full_text
        row.actions.itemAt(1).widget().click()
        assert task["status"] == "queued"
