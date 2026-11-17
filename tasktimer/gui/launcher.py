"""Starts the UI in the best available mode.

``ui`` modes:
- ``"window"``  - native pywebview window, in this process (no fallback)
- ``"browser"`` - local server + system web browser (always available)
- ``"auto"``    - window if it works, otherwise browser

On Linux, ``auto`` runs the window in a child process (``window_child``)
because a failing Qt/Chromium aborts the whole process. The child reports
when the page is up; until then a crash or hang means "try the next settings"
(see ``backend.window_configs``), and finally browser mode.
"""

import collections
import os
import subprocess
import sys
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from .. import runtime
from . import backend, browser, window
from .api import TaskTimerAPI, create_api
from .window_child import EXIT_CLOSED_BEFORE_READY, READY_LINE

UI_MODES = ("auto", "window", "browser")

# Called with ("window", None) once the window works, or ("browser", url)
StatusCallback = Callable[[str, Optional[str]], None]
WINDOW_START_TIMEOUT = 120   # generous: the first start of the web engine can be slow
SLOW_START_NOTICE = 10
MIN_HUMAN_CLOSE_SECONDS = 3  # closing faster than this means it never really opened
CHILD_STOP_TIMEOUT = 10      # time the window process gets to save and close


def _make_api(data_dir: Optional[str]) -> TaskTimerAPI:
    return create_api(data_dir)


def _fallback_notice(reason: str) -> None:
    print("The desktop window could not be opened, using browser mode instead.")
    print("Reason: " + reason.replace("\n", "\n        "))
    if ("not installed" in reason or "QT or GTK" in reason) and not runtime.FROZEN:
        print("(./setup.sh installs a window backend.)")
    print(f"(Details: {runtime.launcher_name()} --diagnose   Skip this check: --ui browser)")
    sys.stdout.flush()


def _hopeless(reason: str) -> bool:
    """Failures that other settings cannot fix (missing packages or system libraries)."""
    markers = ("not installed", "QT or GTK", "is needed", "error while loading shared libraries",
               "cannot open shared object", "could not connect to display")
    return any(m in reason for m in markers)


def run_window_process(
    config_env: Dict[str, str],
    data_dir: Optional[str] = None,
    debug: bool = False,
    timeout: float = WINDOW_START_TIMEOUT,
    cmd: Optional[List[str]] = None,
    on_ready: Optional[Callable[[], None]] = None,
) -> Tuple[bool, str]:
    """Run the window in a child process with ``config_env`` applied.

    Returns ``(True, "")`` if the window worked (and has since been closed),
    or ``(False, reason)`` if it failed before the page was up. ``on_ready``
    is called when the page is up; ``cmd`` replaces the child command (tests).
    """
    if cmd is None:
        cmd = runtime.module_command("tasktimer.gui.window_child", "--data-dir", os.path.abspath(data_dir or os.getcwd()))
        if debug:
            cmd.append("--debug")
    # One merged stream keeps the child's messages in order relative to READY.
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
        cwd=str(runtime.SOURCE_ROOT), env=backend.config_environment(config_env),
    )
    ready = threading.Event()
    early_output = collections.deque(maxlen=200)  # kept to explain failures

    def pump(stream, sink):
        for line in stream:
            if line.strip() == READY_LINE:
                ready.set()
                if on_ready:
                    on_ready()
            elif ready.is_set():
                sink.write(line)  # after startup, pass output through
                sink.flush()
            else:
                early_output.append(line)

    readers = [threading.Thread(target=pump, args=(proc.stdout, sys.stderr), daemon=True)]
    for t in readers:
        t.start()

    started = time.monotonic()
    noticed = False
    try:
        while not ready.is_set() and proc.poll() is None:
            elapsed = time.monotonic() - started
            if elapsed > timeout:
                proc.kill()
                proc.wait()
                return False, f"the window did not finish loading within {timeout:.0f}s"
            if elapsed > SLOW_START_NOTICE and not noticed:
                print("Still starting the window (the first start can take a minute) ...", flush=True)
                noticed = True
            ready.wait(0.2)
        if not ready.is_set():  # exited: let the readers catch up (READY may be in the pipe)
            for t in readers:
                t.join(2)
        if ready.is_set():
            proc.wait()
            for t in readers:  # deliver the window's last messages
                t.join(2)
            return True, ""
        if proc.returncode == EXIT_CLOSED_BEFORE_READY and time.monotonic() - started > MIN_HUMAN_CLOSE_SECONDS:
            print("The window was closed before it finished loading. If it stayed blank, "
                  f"see {runtime.launcher_name()} --diagnose or use --ui browser.", flush=True)
            return True, ""
    except KeyboardInterrupt:
        # Asked to stop (Ctrl+C / --stop): the window process saves the
        # running session and closes itself; force it only if it hangs.
        proc.terminate()
        try:
            proc.wait(CHILD_STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        for t in readers:
            t.join(2)
        return True, ""
    return False, backend.summarize_failure("".join(early_output)) or f"exit code {proc.returncode}"


def launch(
    data_dir: Optional[str] = None,
    ui: str = "auto",
    debug: bool = False,
    port: int = 0,
    open_browser: bool = True,
    on_status: Optional[StatusCallback] = None,
) -> None:
    if ui not in UI_MODES:
        raise ValueError(f"ui must be one of {UI_MODES}, got {ui!r}")

    status = on_status or (lambda mode, url=None: None)
    window_ready = lambda: status("window", None)  # noqa: E731

    def run_browser(api):
        browser.run_browser(api, port=port, open_browser=open_browser, on_ready=lambda url: status("browser", url))

    if ui == "browser":
        run_browser(_make_api(data_dir))
        return

    if ui == "window":
        if backend.needs_probe():
            backend.apply_config(backend.window_configs()[0][1])
        window.open_window(_make_api(data_dir), debug=debug, on_ready=window_ready)
        return

    # auto
    if not backend.webview_installed():
        reason = "pywebview is not installed"
    elif not backend.needs_probe():
        # Windows/macOS: backend errors are ordinary exceptions.
        api = _make_api(data_dir)
        try:
            window.open_window(api, debug=debug, on_ready=window_ready)
            return
        except Exception as exc:  # pragma: no cover - platform specific
            _fallback_notice(f"{type(exc).__name__}: {exc}")
            run_browser(api)
            return
    else:
        reasons = []
        for attempt, (name, env) in enumerate(backend.ordered_configs()):
            if attempt:
                print(f"The window did not start; retrying with '{name}' settings ...", flush=True)
            ok, detail = run_window_process(env, data_dir=data_dir, debug=debug, on_ready=window_ready)
            if ok:
                backend.save_working_config(name)
                return
            reasons.append(f"{name}: {detail}")
            if _hopeless(detail):
                break
        reason = "\n".join(reasons)

    _fallback_notice(reason)
    run_browser(_make_api(data_dir))
