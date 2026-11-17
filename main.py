"""Multi-Task Time Tracker - application entry point.

    python3 main.py [--data-dir DIR] [--cli] [--debug] ...

Also the entry point of the compiled binary (see packaging/). There, helper
processes are this same program started with ``--run-module <module>``.

The implementation lives in the ``tasktimer`` package; see its ``__init__``
for an overview of the modules. The names below are re-exported so existing
``from main import ...`` imports keep working.
"""

from tasktimer import (  # noqa: F401  (re-exported for backward compatibility)
    BASE_HEADERS,
    StorageManager,
    TaskTimerAPI,
    TaskTimerEngine,
    format_seconds,
    get_current_date,
    get_current_timestamp,
    parse_hhmmss,
)
from tasktimer.cli import main
from tasktimer.gui import run_gui  # noqa: F401

if __name__ == "__main__":
    import sys

    from tasktimer import runtime

    code = runtime.dispatch(sys.argv)
    if code is not None:
        sys.exit(code)
    main()
