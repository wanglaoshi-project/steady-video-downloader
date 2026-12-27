"""Steady entry point. Load Qt only in the UI process."""

import multiprocessing
import os
import sys


def main():
    if "--self-test" in sys.argv:
        from steady.selftest import run

        return run()
    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox

    from steady.engine import Manager
    from steady.paths import app_data
    from steady.ui import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Steady")
    app.setOrganizationName("Steady")
    app.setApplicationDisplayName("稳下 Steady")
    root = app_data()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = QLockFile(str(root / "desktop.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock():
        QMessageBox.information(None, "稳下", "下载器已在运行，请切换到已打开的窗口。")
        return 0
    manager = Manager(root)
    try:
        window = MainWindow(manager)
        window.show()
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
