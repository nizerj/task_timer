"""App settings (e.g. do-not-disturb), kept as JSON next to the task files."""

import json
import os
from typing import Any, Dict

DEFAULT_SETTINGS: Dict[str, Any] = {
    "do_not_disturb": False,           # no hourly notifications
    "reminder_interval_minutes": 60,   # notify after every N minutes of a running session
    # pay setting pre-filled for new tasks = the last one set (see pay.py)
    "pay_defaults": {"flat": 0.0, "hourly": 0.0, "limit": None},
}


def load_settings(path: str) -> Dict[str, Any]:
    """Settings from ``path`` merged over the defaults. A missing or damaged
    file gives the defaults (the app must always start)."""
    settings = json.loads(json.dumps(DEFAULT_SETTINGS))  # deep copy
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            settings.update({k: v for k, v in data.items() if k in DEFAULT_SETTINGS})
    except (OSError, ValueError):
        pass
    return settings


def save_settings(path: str, settings: Dict[str, Any]) -> None:
    """Write atomically (temp file + rename) so a crash never leaves half a file."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)
