"""Opens a hidden pywebview window, runs a line of JavaScript, and exits.

Run as ``python -m tasktimer.gui.probe [--timeout SECONDS]``. Prints
``PROBE_OK <backend>`` and exits 0 when a real window with a working web
engine can be created. Used by ``backend.probe_window`` (setup, --diagnose).
"""

import argparse
import os
import sys
import threading


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=float, default=120)
    timeout = parser.parse_args(argv).timeout

    def watchdog():
        # evaluate_js can block forever on a broken web engine
        threading.Event().wait(timeout)
        print(f"probe timed out after {timeout:.0f}s (window never finished loading)", file=sys.stderr, flush=True)
        os._exit(3)

    threading.Thread(target=watchdog, daemon=True).start()

    import webview

    from .backend import preferred_gui

    window = webview.create_window("tasktimer probe", html="<p>probe</p>", hidden=True)
    result = {}

    def check():
        try:
            if window.events.loaded.wait(timeout):
                result["js"] = window.evaluate_js("6 * 7")
        finally:
            window.destroy()

    webview.start(check, gui=preferred_gui())

    if result.get("js") != 42:
        print(f"JavaScript check failed: {result!r}", file=sys.stderr, flush=True)
        return 2
    platforms = sorted(m.rsplit(".", 1)[-1] for m in sys.modules if m.startswith("webview.platforms."))
    print(f"PROBE_OK {','.join(platforms) or 'unknown'}", flush=True)
    # Skip interpreter teardown: QtWebEngine sometimes crashes there
    # ("WebEnginePage still not deleted"), which must not turn success into failure.
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
