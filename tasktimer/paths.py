"""Where things live on disk.

All files the app writes (task records, graph data, settings, log, lock)
go into one data folder, by default ``data/`` inside the project, so they
are not mixed with the code. ``--data-dir`` chooses another folder.

The compiled binary keeps ``data/`` next to the executable (a portable
folder); if that place is not writable, ``~/.local/share/TaskTimer/data``.
"""

import os
import shutil
import sys
from pathlib import Path
from typing import List, Tuple

from . import runtime

PROJECT_ROOT = Path(__file__).resolve().parents[1]   # source folder (or bundled files when frozen)


def _app_home() -> Path:
    """Folder for the user's files: the project folder, or the binary's folder."""
    if not runtime.FROZEN:
        return PROJECT_ROOT
    home = Path(sys.executable).resolve().parent
    if os.access(home, os.W_OK):
        return home
    xdg = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(xdg) / "TaskTimer"


APP_HOME = _app_home()
DEFAULT_DATA_DIR = APP_HOME / "data"

# Files that older versions wrote next to the code (the default data folder
# used to be the current directory, i.e. the project folder).
LEGACY_FILES = ["task_records.csv", "task_records.ods", "task_timer_settings.json", "task_timer.log"]


def default_data_dir() -> str:
    return str(DEFAULT_DATA_DIR)


def migrate_legacy_files(old_dir: Path, new_dir: Path) -> Tuple[List[str], List[str]]:
    """Move data files from ``old_dir`` into ``new_dir``. Files that already
    exist in ``new_dir`` are left alone. Returns ``(moved, left_behind)``."""
    moved, left = [], []
    for name in LEGACY_FILES:
        src, dst = Path(old_dir) / name, Path(new_dir) / name
        if not src.is_file():
            continue
        if dst.exists():
            left.append(name)
            continue
        os.makedirs(new_dir, exist_ok=True)
        shutil.move(str(src), str(dst))
        moved.append(name)
    return moved, left
