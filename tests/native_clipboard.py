"""Exercise a real OS clipboard on fresh, disposable hosted desktops only."""

import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from steady.ui import MainWindow
from tests.test_ui import LINK, OTHER, FakeManager


def wait_for(predicate):
    deadline = time.monotonic() + 8
    while not predicate():
        assert time.monotonic() < deadline, "Desktop event did not arrive"
        QTest.qWait(50)


@contextmanager
def external_copy(text):
    # X11 requires a live process to keep ownership and answer data requests.
    with TemporaryDirectory() as temp:
        ready = Path(temp) / "ready"
        writer = subprocess.Popen(
            [sys.executable, "-m", "tests.native_clipboard", "--writer", ready, text]
        )
        try:
            wait_for(ready.exists)
            wait_for(lambda: QApplication.clipboard().text() == text)
            QTest.qWait(500)
            yield
        finally:
            writer.terminate()
            writer.wait(timeout=5)


def check_window():
    window = MainWindow(FakeManager())
    window.show()
    window.switch.setChecked(True)
    QTest.qWait(200)
    batch = f"分享视频 {LINK}\n{OTHER}\n{LINK}"
    with external_copy(batch):
        wait_for(window.notice.isVisible)
        assert window.notice.urls == [LINK, OTHER]
        assert not window.manager.checked and not window.manager.jobs
        window.notice.hide()
    with external_copy(batch):
        assert not window.notice.isVisible()
    window.switch.setChecked(False)
    disabled = f"{LINK}/muted"
    with external_copy(disabled):
        assert not window.notice.isVisible()
        window.paste()
        assert window.entry.toPlainText() == disabled
    window.switch.setChecked(True)
    with external_copy(f"{OTHER}/new"):
        wait_for(window.notice.isVisible)
        assert window.notice.urls == [f"{OTHER}/new"]
        assert not window.manager.checked and not window.manager.jobs
    window.close()
    print("PASS: external copy, batch detection, deduplication, opt-out, paste, opt-in")


if __name__ == "__main__":
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
    ):
        raise SystemExit("Use the isolated GitHub Actions desktop workflow.")
    app = QApplication(["steady-clipboard-check"])
    if "--writer" in sys.argv:
        app.clipboard().setText(sys.argv[-1])
        Path(sys.argv[-2]).touch()
        QTimer.singleShot(20000, app.quit)
        sys.exit(app.exec())
    print("Desktop backend", app.platformName())
    assert app.platformName() in {"windows", "xcb"}
    check_window()
