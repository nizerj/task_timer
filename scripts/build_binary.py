#!/usr/bin/env python3
"""Build the standalone Task Timer executable with PyInstaller.

Run with the project's virtual environment (./build_binary.sh does that):

    .venv/bin/python scripts/build_binary.py [--onedir] [--dist DIR]

- installs PyInstaller (requirements-build.txt) from the same package source
  as setup: ./wheelhouse if present, else pip's configuration (mirror);
- builds packaging/tasktimer.spec -> dist/tasktimer (one file), or
  dist/tasktimer-app/tasktimer (--onedir: a folder, faster start);
- checks the result: runs it once and reports its size and the oldest glibc
  (Linux) it runs on.

The binary contains Python, the app and the Qt window backend installed in
this environment; it is built for the OS and CPU it is built on.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "packaging" / "tasktimer.spec"


def say(msg: str = "") -> None:
    print(msg, flush=True)


def fail(msg: str) -> None:
    say(f"\nERROR: {msg}")
    sys.exit(1)


def check_environment() -> None:
    missing = []
    for module in ("webview", "odf", "jeepney" if sys.platform.startswith("linux") else "json"):
        try:
            __import__(module)
        except ImportError:
            missing.append(module)
    if missing:
        fail(f"missing packages in this Python ({sys.executable}): {', '.join(missing)}.\n"
             "Run ./setup.sh first and build with .venv/bin/python (./build_binary.sh does this).")
    if sys.platform.startswith("linux"):
        try:
            __import__("qtpy")
        except ImportError:
            say("WARNING: no Qt window backend in this environment; the binary will only offer browser mode.")


def install_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
        return
    except ImportError:
        pass
    say("==> Installing PyInstaller")
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-r", str(ROOT / "requirements-build.txt")]
    wheelhouse = ROOT / "wheelhouse"
    if wheelhouse.is_dir():
        cmd[4:4] = ["--no-index", "--find-links", str(wheelhouse)]
    if subprocess.run(cmd).returncode != 0:
        fail("could not install PyInstaller (see above). Check your PyPI mirror (PIP_INDEX_URL) "
             "or add it to the wheelhouse with prepare_offline_install.sh.")


def glibc_needed(folder: Path) -> str:
    """Newest GLIBC symbol version required by any ELF file in ``folder``."""
    objdump = shutil.which("objdump")
    if not objdump:
        return "unknown (objdump not installed)"
    versions = set()
    for path in folder.rglob("*"):
        if path.is_file() and (".so" in path.name or path.name == "QtWebEngineProcess" or path.name == "tasktimer"):
            out = subprocess.run([objdump, "-T", str(path)], capture_output=True, text=True).stdout
            versions.update(re.findall(r"GLIBC_(\d+\.\d+)", out))
    return max(versions, key=lambda v: tuple(map(int, v.split(".")))) if versions else "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--onedir", action="store_true", help="build a folder instead of one file (faster start)")
    parser.add_argument("--dist", type=Path, default=ROOT / "dist", help="output folder (default: ./dist)")
    args = parser.parse_args()

    check_environment()
    install_pyinstaller()

    say(f"==> Building ({'folder' if args.onedir else 'single file'}) - this takes a few minutes")
    work = Path(tempfile.mkdtemp(prefix="tasktimer-build-"))
    env = {**os.environ, "TASKTIMER_ONEDIR": "1" if args.onedir else "0"}
    try:
        r = subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
                            "--distpath", str(args.dist), "--workpath", str(work), str(SPEC)], env=env, cwd=ROOT)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if r.returncode != 0:
        fail("PyInstaller failed (see above).")

    exe = args.dist / "tasktimer-app" / "tasktimer" if args.onedir else args.dist / "tasktimer"
    if os.name == "nt":
        exe = exe.with_suffix(".exe")
    say("==> Checking the binary")
    with tempfile.TemporaryDirectory() as data:
        r = subprocess.run([str(exe), "--cli", "--data-dir", data], capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or "Active tasks" not in r.stdout:
        fail(f"the binary does not start:\n{r.stdout}{r.stderr}")
    say("    starts OK")

    size = (sum(p.stat().st_size for p in exe.parent.rglob("*") if p.is_file() and not p.is_symlink())
            if args.onedir else exe.stat().st_size)
    say(f"\nBuilt: {exe}  ({size / 1e6:.0f} MB)")
    if sys.platform.startswith("linux"):
        if args.onedir:
            say(f"Runs on Linux with glibc {glibc_needed(exe.parent)} or newer "
                "(plus the usual desktop libraries: X11/xcb, fontconfig, D-Bus, NSS).")
        else:
            say("Check which glibc it needs with a --onedir build (the single file is compressed).")
    say("Copy it anywhere and run it; its data goes to a data/ folder next to it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
