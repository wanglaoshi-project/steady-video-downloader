"""Run the actual desktop lifecycle, including the single-instance check."""

import os
import subprocess
import sys
from pathlib import Path


def test_desktop_startup(tmp_path):
    script = Path(__file__).resolve().parents[1] / "main.py"
    subprocess.run(
        [sys.executable, script, "--startup-test"],
        cwd=tmp_path,
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
        check=True,
        timeout=30,
    )
