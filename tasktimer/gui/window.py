"""Creating and running the pywebview desktop window."""

import sys
from typing import Callable, Optional

from .. import shutdown

try:
    import webview
except ImportError:
    webview = None

from ..engine import TaskTimerEngine
from ..storage import StorageManager
from .api import TaskTimerAPI
from .assets import build_html
from .backend import preferred_gui

WINDOW_TITLE = "Multi-Task Time Tracker"
DEFAULT_SIZE = (1080, 760)
MIN_SIZE = (840, 620)


def open_window(
    api: TaskTimerAPI,
    width: int = DEFAULT_SIZE[0],
    height: int = DEFAULT_SIZE[1],
    debug: bool = False,
    on_ready: Optional[Callable[[], None]] = None,
):
    """Show the UI in a native window; blocks until the window is closed.

    ``on_ready`` is called (from a helper thread) once the page has loaded
    and its JavaScript runs, i.e. when the window is known to work.

    A running session is saved when the window closes, and also when the
    process is told to stop (SIGTERM/SIGINT/SIGHUP: ``--stop``, Ctrl+C,
    logout): then it is saved first and the window is closed.
    """
    if webview is None:
        sys.stderr.write("pywebview is not installed. Install it with: pip install pywebview\n")
        sys.exit(1)

    window = webview.create_window(
        title=WINDOW_TITLE,
        html=build_html(),
        js_api=api,
        width=width,
        height=height,
        min_size=MIN_SIZE,
    )

    def stop_requested(signum):
        report_saved(api._save_running_session())
        window.destroy()

    shutdown.call_on_termination(stop_requested)

    def wait_until_ready():
        window.events.loaded.wait()
        if window.evaluate_js("6 * 7") == 42:
            on_ready()

    if on_ready is None:
        webview.start(debug=debug, gui=preferred_gui())
    else:
        webview.start(wait_until_ready, debug=debug, gui=preferred_gui())
    report_saved(api._save_running_session())


def report_saved(saved: Optional[str]) -> None:
    if saved:
        print(f"Saved the running session: {saved}", flush=True)


def run_gui(data_dir: Optional[str] = None, width: int = DEFAULT_SIZE[0], height: int = DEFAULT_SIZE[1], debug: bool = False):
    """Build the app for ``data_dir`` and show it in a window (no fallback)."""
    storage = StorageManager(data_dir=data_dir)
    engine = TaskTimerEngine(storage=storage)
    open_window(TaskTimerAPI(engine=engine), width=width, height=height, debug=debug)
