"""Why does (or doesn't) the desktop window open? ``python main.py --diagnose``

Prints the facts that matter for pywebview/Qt on this machine and tests the
window with each group of settings from ``backend.window_configs``. Paste the
output when reporting a problem.

``python -m tasktimer.gui.diagnose --check`` only runs the window tests and
ends with ``WINDOW_OK <settings>`` or ``WINDOW_FAILED`` (used by setup).
"""

import argparse
import importlib.metadata
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from . import backend

PACKAGES = ["pywebview", "QtPy", "PyQt5", "PyQtWebEngine", "PyQt6", "PyQt6-WebEngine", "PySide6"]


def _read(path: str) -> Optional[str]:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _os_name() -> str:
    for line in (_read("/etc/os-release") or "").splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip('"')
    return platform.platform()


def _virtualization() -> str:
    tool = shutil.which("systemd-detect-virt")
    if not tool:
        return "unknown"
    r = subprocess.run([tool], capture_output=True, text=True)
    return r.stdout.strip() or "none"


def _userns_status() -> str:
    restricted = _read("/proc/sys/kernel/apparmor_restrict_unprivileged_userns")
    if restricted == "1":
        return "restricted by AppArmor (Ubuntu 23.10+): Chromium's sandbox cannot start -> it is disabled for the window"
    if _read("/proc/sys/kernel/unprivileged_userns_clone") == "0":
        return "disabled (kernel.unprivileged_userns_clone=0) -> Chromium's sandbox is disabled for the window"
    return "allowed"


def _package_versions() -> List[str]:
    out = []
    for name in PACKAGES:
        try:
            out.append(f"{name} {importlib.metadata.version(name)}")
        except importlib.metadata.PackageNotFoundError:
            pass
    if not out:  # the compiled binary has no package metadata: ask the modules
        for module, label in (("webview", "pywebview"), ("qtpy", "QtPy"), ("PyQt5.QtCore", "PyQt5"),
                              ("PyQt6.QtCore", "PyQt6")):
            try:
                mod = importlib.import_module(module)
            except Exception:
                continue
            version = getattr(mod, "PYQT_VERSION_STR", None) or getattr(mod, "__version__", None) or "bundled"
            qt = getattr(mod, "QT_VERSION_STR", None)
            out.append(f"{label} {version}" + (f" (Qt {qt})" if qt else ""))
    return out


def qt_binaries() -> List[Path]:
    """The Qt files whose system-library dependencies matter."""
    files = []
    for pkg, qt in (("PyQt5", "Qt5"), ("PyQt6", "Qt6")):
        spec = importlib.util.find_spec(pkg)
        if not spec or not spec.submodule_search_locations:
            continue
        base = Path(list(spec.submodule_search_locations)[0]) / qt
        for rel in ("plugins/platforms/libqxcb.so", "plugins/platforms/libqwayland-generic.so",
                    "libexec/QtWebEngineProcess", "lib/libQt5WebEngineCore.so.5", "lib/libQt6WebEngineCore.so.6"):
            if (base / rel).exists():
                files.append(base / rel)
    return files


def missing_libraries(files: List[Path]) -> List[str]:
    ldd = shutil.which("ldd")
    if not ldd:
        return []
    missing = set()
    for f in files:
        r = subprocess.run([ldd, str(f)], capture_output=True, text=True)
        for line in r.stdout.splitlines():
            if "not found" in line:
                missing.add(f"{line.split()[0]}  (needed by {f.name})")
    return sorted(missing)


def run_checks(verbose: bool, timeout: float) -> Optional[str]:
    """Test each window config; returns the name of the first that works."""
    if not backend.webview_installed():
        print("  pywebview is not installed in this Python environment")
        return None
    working = None
    for name, env in backend.window_configs():
        shown = " ".join(f"{k}={v}" for k, v in env.items()) or "(no extra settings)"
        print(f"  [{name}] {shown}", flush=True)
        ok, detail, output = backend.probe_window_verbose(env, timeout)
        print(f"      -> {'OK' if ok else 'FAILED'}: {detail.splitlines()[0] if detail else ''}", flush=True)
        for line in detail.splitlines()[1:]:
            print(f"         {line}")
        if verbose and not ok and output.strip():
            print("      output (last 25 lines):")
            for line in output.strip().splitlines()[-25:]:
                print(f"        | {line}")
        if ok and working is None:
            working = name
            if not verbose:
                break
    return working


def report(timeout: float = backend.PROBE_TIMEOUT_SECONDS) -> int:
    print("Task Timer - window diagnostics")
    print(f"  OS:              {_os_name()}  (kernel {platform.release()}, {platform.machine()})")
    print(f"  Virtualization:  {_virtualization()}")
    print(f"  Python:          {platform.python_version()}  {sys.executable}")
    from .. import runtime

    if runtime.FROZEN:
        print(f"  Running from:    compiled binary {sys.executable}")
    else:
        print(f"  Virtual env:     {'yes' if sys.prefix != sys.base_prefix else 'no'}  ({sys.prefix})")
    if hasattr(os, "geteuid"):
        print(f"  User id:         {os.geteuid()}{'  (root: Chromium sandbox is disabled for the window)' if os.geteuid() == 0 else ''}")
    print("  Environment:")
    for var in ("XDG_SESSION_TYPE", "DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM", "PYWEBVIEW_GUI",
                "QTWEBENGINE_CHROMIUM_FLAGS", "QTWEBENGINE_DISABLE_SANDBOX"):
        print(f"    {var:<28} {os.environ.get(var, '(not set)')}")
    if sys.platform.startswith("linux"):
        print(f"  User namespaces: {_userns_status()}")
    print(f"  Packages:        {', '.join(_package_versions()) or 'none of ' + ', '.join(PACKAGES)}")
    print(f"  GTK bindings:    {'available' if importlib.util.find_spec('gi') else 'not available (fine: Qt is used)'}")
    print(f"  Last working:    {backend.load_working_config() or '-'}")
    from ..notifications import available_methods
    from ..notifications.senders import _session_bus_address

    methods = ", ".join(name for name, _ in available_methods()) or "none"
    bus = "found" if _session_bus_address() else "not found" if sys.platform.startswith("linux") else "-"
    print(f"  Notifications:   methods: {methods}; D-Bus session bus: {bus}  (test: --test-notification)")

    files = qt_binaries()
    if files:
        missing = missing_libraries(files)
        print("  Missing system libraries: " + ("none" if not missing else ""))
        for m in missing:
            print(f"    - {m}")

    print("\nWindow tests (each opens a hidden window; the first start can take a while):")
    working = run_checks(verbose=True, timeout=timeout)
    print()
    if working:
        print(f"Result: the window works with the '{working}' settings.")
    else:
        print("Result: the window does not work here; the app uses browser mode.")
        print("        Send this whole output to get help.")
    return 0 if working else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="only run the window tests (for setup)")
    parser.add_argument("--timeout", type=float, default=backend.PROBE_TIMEOUT_SECONDS)
    args = parser.parse_args(argv)
    if not args.check:
        return report(args.timeout)
    working = run_checks(verbose=False, timeout=args.timeout)
    if working:
        backend.save_working_config(working)
        print(f"WINDOW_OK {working}")
        return 0
    print("WINDOW_FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(main())
