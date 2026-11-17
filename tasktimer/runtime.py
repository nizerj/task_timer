"""Running from source vs. as a compiled binary (PyInstaller).

From source, helper processes are started as ``python -m <module>`` and the
app itself as ``python main.py``. A compiled binary has no separate Python,
so it runs *itself* with ``--run-module <module> ...`` and ``main.py``
dispatches that to the module's ``main()`` (see :func:`dispatch`).
"""

import importlib
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

FROZEN = bool(getattr(sys, "frozen", False))
RUN_MODULE_FLAG = "--run-module"

# Modules that may be started as helper processes (each has ``main(argv)``).
HELPER_MODULES = {
    "tasktimer.gui.window_child",
    "tasktimer.gui.probe",
    "tasktimer.gui.diagnose",
    "tasktimer.notifications.popup",
}

SOURCE_ROOT = Path(__file__).resolve().parents[1]   # bundled files (inside the binary when frozen)
MAIN_PY = SOURCE_ROOT / "main.py"


def module_command(module: str, *args: str) -> List[str]:
    """Command line that runs ``module`` in a new process."""
    if module not in HELPER_MODULES:
        raise ValueError(f"not a helper module: {module}")
    if FROZEN:
        return [sys.executable, RUN_MODULE_FLAG, module, *args]
    return [sys.executable, "-m", module, *args]


def app_command(*args: str) -> List[str]:
    """Command line that starts the app itself (used for --detach)."""
    if FROZEN:
        return [sys.executable, *args]
    return [sys.executable, str(MAIN_PY), *args]


def independent_env(base: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Environment for a process that must outlive this one.

    A one-file binary unpacks itself to a temporary folder; processes it starts
    with its own executable reuse that folder, which is deleted when it exits.
    The detached app outlives its launcher, so it must unpack its own copy.
    """
    env = dict(os.environ if base is None else base)
    if FROZEN:
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def launcher_name() -> str:
    """How the user starts the app, for messages ("./run.sh", "./tasktimer")."""
    if not FROZEN:
        return "./run.sh"
    exe = os.path.abspath(sys.executable)
    if os.path.dirname(exe) == os.path.abspath(os.getcwd()):
        return "./" + os.path.basename(exe)
    return exe


def dispatch(argv: Sequence[str]) -> Optional[int]:
    """If ``argv`` asks for a helper module, run it and return its exit code."""
    if len(argv) < 3 or argv[1] != RUN_MODULE_FLAG:
        return None
    module = argv[2]
    if module not in HELPER_MODULES:
        print(f"unknown helper module: {module}", file=sys.stderr)
        return 2
    return importlib.import_module(module).main(list(argv[3:])) or 0
