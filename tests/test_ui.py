"""Offscreen interaction tests. All inputs are synthetic, including clipboard text."""

import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from steady.ui import MainWindow
from steady.widgets_inspect import InspectDialog

LINK = "https://clips.example.org/media"
OTHER = "https://learn.example.net/demo"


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
        }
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
