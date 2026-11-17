"""The desktop window, run as a child process by the launcher (Linux).

    python -m tasktimer.gui.window_child [--data-dir DIR] [--debug]

Prints ``READY_LINE`` on stdout once the page works. If the process dies or
hangs before that, the launcher retries with other settings or falls back
to browser mode; the app's data is only opened here, so nothing is lost.
"""

import argparse
import os
import sys

READY_LINE = "TASKTIMER_WINDOW_READY"
EXIT_CLOSED_BEFORE_READY = 10  # the window was closed before the page finished loading


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)

    from .api import create_api
    from .window import open_window

    api = create_api(args.data_dir)

    became_ready = []

    def ready():
        became_ready.append(True)
        print(READY_LINE, flush=True)

    open_window(api, debug=args.debug, on_ready=ready)
    sys.stdout.flush()
    sys.stderr.flush()
    # Data is saved after every action; skip teardown, where QtWebEngine can crash.
    os._exit(0 if became_ready else EXIT_CLOSED_BEFORE_READY)


if __name__ == "__main__":
    sys.exit(main())
