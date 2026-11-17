"""Choosing how to show the UI: a native pywebview window, or the browser.

pywebview needs a platform GUI backend. Windows (EdgeChromium) and macOS
(Cocoa) have one built in. On Linux it needs either GTK (system packages) or
Qt (installable from PyPI as ``pywebview[qt5]`` / ``pywebview[qt]``).

Qt's web engine is Chromium, which is picky on Linux VMs:
- it refuses to start as root unless its sandbox is disabled;
- on Ubuntu >= 23.10 its sandbox is blocked for programs installed with pip
  (AppArmor restricts unprivileged user namespaces);
- GPU acceleration in VMs is often broken (blank window / crash).
It also *aborts* the process on fatal errors instead of raising, so the window
is first tried in a child process (see ``launcher``), with the settings in
:func:`window_configs`, one after the other, until one works.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .. import runtime

PROBE_TIMEOUT_SECONDS = 120  # the very first start can be slow (font/GPU caches)

Config = Tuple[str, Dict[str, str]]

# Chromium's sandbox isolates untrusted web content. The window only shows this
# app's own local page (no remote content), and the sandbox is what fails as
# root and on Ubuntu 24.04 with pip-installed Qt, so it is turned off.
_NO_SANDBOX = {"QTWEBENGINE_DISABLE_SANDBOX": "1"}
_SOFTWARE_RENDERING = {"QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu", "LIBGL_ALWAYS_SOFTWARE": "1"}

# Remembers the settings that worked; per installation (venv, or next to the binary).
_CACHE_FILE = (Path(sys.executable).resolve().parent if runtime.FROZEN else Path(sys.prefix)) / ".tasktimer-window.json"


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def webview_installed() -> bool:
    return _has_module("webview")


def preferred_gui() -> Optional[str]:
    """The pywebview ``gui`` to request, or None to let pywebview decide.

    On Linux, pywebview tries GTK first and logs a long traceback when it is
    missing; when only Qt is available we ask for Qt directly.
    """
    forced = os.environ.get("PYWEBVIEW_GUI")
    if forced:
        return forced.lower()
    if sys.platform.startswith("linux") and _has_module("qtpy") and not _has_module("gi"):
        return "qt"
    return None


def needs_probe() -> bool:
    """Only Linux/BSD backends can crash the process; elsewhere errors are catchable."""
    return not (sys.platform == "win32" or sys.platform == "darwin")


# ----------------------------------------------------------- window settings


def window_configs(environ: Optional[Dict[str, str]] = None) -> List[Config]:
    """Settings to try for the window, most capable first."""
    environ = os.environ if environ is None else environ
    if not needs_probe():
        return [("native", {})]
    configs: List[Config] = [
        ("standard", dict(_NO_SANDBOX)),
        ("software-rendering", {**_NO_SANDBOX, **_SOFTWARE_RENDERING}),
    ]
    wayland = environ.get("WAYLAND_DISPLAY") or environ.get("XDG_SESSION_TYPE") == "wayland"
    if wayland and environ.get("DISPLAY") and environ.get("QT_QPA_PLATFORM") != "xcb":
        # Qt 6 uses native Wayland there; X11 (XWayland) is the more tested path.
        configs.append(("x11-software-rendering", {**_NO_SANDBOX, **_SOFTWARE_RENDERING, "QT_QPA_PLATFORM": "xcb"}))
    return configs


def config_environment(config_env: Dict[str, str], base: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """``base`` (default: os.environ) plus ``config_env``. Values the user set
    explicitly are kept; Chromium flags are combined."""
    env = dict(os.environ if base is None else base)
    for key, value in config_env.items():
        if key == "QTWEBENGINE_CHROMIUM_FLAGS" and env.get(key):
            if value not in env[key].split():
                env[key] = f"{env[key]} {value}"
        else:
            env.setdefault(key, value)
    return env


def apply_config(config_env: Dict[str, str]) -> None:
    """Apply settings to this process (before the GUI toolkit starts)."""
    os.environ.update(config_environment(config_env))


def ordered_configs() -> List[Config]:
    """``window_configs()`` with the one that worked last time first."""
    configs = window_configs()
    last = load_working_config()
    return sorted(configs, key=lambda c: c[0] != last)


def load_working_config() -> Optional[str]:
    try:
        return json.loads(_CACHE_FILE.read_text(encoding="utf-8")).get("config")
    except (OSError, ValueError, AttributeError):
        return None


def save_working_config(name: str) -> None:
    try:
        _CACHE_FILE.write_text(json.dumps({"config": name}), encoding="utf-8")
    except OSError:
        pass  # e.g. not running from a writable venv; only costs a retry next time


# --------------------------------------------------------------- diagnostics

# Lines that explain a failure better than whatever happens to come first ...
_KEY_PATTERNS = re.compile(
    r"error while loading shared libraries|cannot open shared object|is needed|not supported"
    r"|No usable sandbox|FATAL|could not connect to display|Could not load the Qt platform plugin"
    r"|did not|timed out|JavaScript check failed|Exception|Permission denied|Segmentation fault|Aborted"
)
# ... and harmless noise Chromium/Qt print on most machines.
_NOISE = re.compile(r"dbus|D-Bus|Vulkan|GpuControl|XDG_RUNTIME_DIR|QStandardPaths|libva|Fontconfig")


def summarize_failure(output: str) -> str:
    """Short, human-readable reason from a failed window attempt's output."""
    lines = [line.strip() for line in output.strip().splitlines() if line.strip()]
    if not lines:
        return ""
    if any(line.startswith("Traceback") for line in lines):
        return lines[-1]  # the exception message
    useful = [line for line in lines if not _NOISE.search(line)]
    key = [line for line in useful if _KEY_PATTERNS.search(line)]
    return "\n".join((key or useful or lines)[:3])


def _text(data) -> str:
    if data is None:
        return ""
    return data.decode("utf-8", "replace") if isinstance(data, bytes) else data


def probe_window(config_env: Optional[Dict[str, str]] = None, timeout: float = PROBE_TIMEOUT_SECONDS) -> Tuple[bool, str]:
    """Open a hidden window in a subprocess with ``config_env`` applied.

    Returns ``(works, detail)``: on failure ``detail`` explains why, on
    success it names the backend.
    """
    ok, detail, _ = probe_window_verbose(config_env, timeout)
    return ok, detail


def probe_window_verbose(config_env=None, timeout: float = PROBE_TIMEOUT_SECONDS) -> Tuple[bool, str, str]:
    """Like :func:`probe_window`, plus the probe's full output."""
    if not webview_installed():
        return False, "pywebview is not installed", ""
    try:
        result = subprocess.run(
            runtime.module_command("tasktimer.gui.probe", "--timeout", str(int(timeout))),
            capture_output=True,
            text=True,
            timeout=timeout + 15,
            cwd=str(runtime.SOURCE_ROOT),
            env=config_environment(config_env or {}),
        )
    except subprocess.TimeoutExpired as exc:
        output = "".join(_text(part) for part in (exc.stderr, exc.stdout))
        return False, f"the test window did not open within {timeout:.0f}s", output
    output = result.stderr + result.stdout
    for line in result.stdout.splitlines():  # success counts even if Qt crashes while exiting
        if line.startswith("PROBE_OK"):
            return True, line, output
    return False, summarize_failure(output) or f"exit code {result.returncode}", output


def find_working_config(timeout: float = PROBE_TIMEOUT_SECONDS) -> Tuple[Optional[Config], List[str]]:
    """Probe each config; returns ``(first working config or None, failure reasons)``."""
    reasons = []
    for name, env in ordered_configs():
        ok, detail = probe_window(env, timeout)
        if ok:
            save_working_config(name)
            return (name, env), reasons
        reasons.append(f"{name}: {detail}")
    return None, reasons
