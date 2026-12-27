"""Steady entry point. Load Qt only in the UI process."""

import multiprocessing
import os
import sys


def main():
    if "--self-test" in sys.argv:
        from steady.selftest import run

        return run()
    if "--startup-test" in sys.argv:
        from pathlib import Path
        from tempfile import TemporaryDirectory

        os.environ["STEADY_SELF_TEST"] = "1"
        with TemporaryDirectory(prefix="steady-startup-") as temp:
            return desktop(Path(temp), check_startup=True)

    from steady.paths import app_data

    return desktop(app_data())


def desktop(root, *, check_startup=False):
    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox

    from steady.engine import Manager
    from steady.ui import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Steady")
    app.setOrganizationName("Steady")
    app.setApplicationDisplayName("稳下 Steady")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = QLockFile(str(root / "desktop.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if check_startup:
            return 1
        QMessageBox.information(None, "稳下", "下载器已在运行，请切换到已打开的窗口。")
        return 0
    manager = Manager(root)
    try:
        window = MainWindow(manager)
        window.show()
        if check_startup:
            from PySide6.QtCore import QTimer

            def finish():
                result = 0 if window.isVisible() and lock.isLocked() else 1
                window.close()
                app.exit(result)

            QTimer.singleShot(250, finish)
        return app.exec()
    finally:
        manager.shutdown()
        lock.unlock()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    # A windowed PyInstaller bootloader can start without console streams.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            # sys owns these streams through interpreter shutdown.
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115
    sys.exit(main())
