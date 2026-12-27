"""Build, self-test and archive the host's complete Steady candidate."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from runtime import HOST, ROOT, RUNTIME, SUFFIX, TARGET, digest, prepare

DIST = ROOT / "dist"


def mac_icon() -> None:
    with tempfile.TemporaryDirectory(dir=RUNTIME) as tmp:
        folder = Path(tmp) / "Steady.iconset"
        folder.mkdir()
        for width in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                name = f"icon_{width}x{width}" + ("@2x" if scale == 2 else "") + ".png"
                subprocess.run(
                    [
                        "sips",
                        "-Z",
                        str(width * scale),
                        ROOT / "steady" / "icon.png",
                        "--out",
                        folder / name,
                    ],
                    check=True,
                )
        subprocess.run(
            ["iconutil", "-c", "icns", folder, "-o", RUNTIME / "Steady.icns"],
            check=True,
        )


def self_test() -> None:
    if HOST == "macos":
        executable = DIST / "Steady.app" / "Contents" / "MacOS" / "Steady"
    else:
        executable = DIST / "Steady" / ("Steady" + SUFFIX)
    report = ROOT / ".work" / f"self-test-{TARGET}.json"
    report.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ.copy()
        env.update(
            STEADY_TEST_REPORT=str(report),
            PYTHONUTF8="1",
            QT_QPA_PLATFORM="offscreen",
            DENO_NO_UPDATE_CHECK="1",
        )
        # Use an empty working folder and do not expose the developer's tool PATH.
        env["PATH"] = (
            os.path.join(os.environ["SYSTEMROOT"], "System32")
            if HOST == "windows"
            else "/usr/bin:/bin"
        )
        subprocess.run(
            [executable, "--startup-test"], cwd=tmp, env=env, timeout=40, check=True
        )
        print("Packaged startup, desktop lock and event loop passed", flush=True)
        subprocess.run(
            [executable, "--self-test"], cwd=tmp, env=env, timeout=180, check=True
        )
    if not report.is_file():
        raise RuntimeError(
            "The packaged application did not produce a self-test report"
        )
    print(report.read_text(encoding="utf-8"), flush=True)


def archive_candidate() -> None:
    name = DIST / f"Steady-{TARGET}"
    if HOST == "macos":
        output = name.with_suffix(".zip")
        output.unlink(missing_ok=True)
        subprocess.run(
            [
                "ditto",
                "-c",
                "-k",
                "--sequesterRsrc",
                "--keepParent",
                DIST / "Steady.app",
                output,
            ],
            check=True,
        )
    else:
        kind = "zip" if HOST == "windows" else "gztar"
        output = Path(
            shutil.make_archive(str(name), kind, root_dir=DIST, base_dir="Steady")
        )
    output.with_name(output.name + ".sha256").write_text(
        f"{digest(output)}  {output.name}\n", encoding="ascii", newline="\n"
    )
    print(f"Candidate: {output} ({output.stat().st_size // 1048576} MiB)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prepared", action="store_true", help="reuse tools/runtime.py output"
    )
    args = parser.parse_args()
    if not args.prepared:
        prepare()
    if HOST == "macos":
        mac_icon()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--log-level=WARN",
            "Steady.spec",
        ],
        cwd=ROOT,
        check=True,
    )
    self_test()
    archive_candidate()


if __name__ == "__main__":
    main()
