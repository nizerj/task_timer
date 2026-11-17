"""``--demo``: run the app on a copy of the sample data (``samples/``).

The samples are copied into ``demo_data/`` (the real ``data/`` folder is not
touched) and all their dates are moved forward by whole weeks, so the work
ends in the current week and the day/week graphs show it. Weekdays stay
weekdays. Every ``--demo`` start resets the demo folder from the samples.
"""

import os
import shutil
from datetime import date, datetime, timedelta
from typing import List, Optional

from .paths import APP_HOME, PROJECT_ROOT

SAMPLES_DIR = PROJECT_ROOT / "samples"     # bundled inside the binary
DEMO_DIR = APP_HOME / "demo_data"
SAMPLE_FILES = ("task_records.csv", "graph_data.csv")
RESET_FILES = SAMPLE_FILES + ("task_records.ods", "task_timer_settings.json")


def _parse(text: str) -> Optional[date]:
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _shift(text: str, days: int) -> str:
    """Move a 'YYYY-MM-DD...' value by ``days``; other values unchanged."""
    day = _parse(text)
    return (day + timedelta(days=days)).isoformat() + text[10:] if day else text


def prepare_demo(dest: str = str(DEMO_DIR), samples: str = str(SAMPLES_DIR), today: Optional[date] = None) -> int:
    """Reset ``dest`` from the samples with dates shifted to end this week.
    Returns the number of days the dates were moved."""
    from .storage import StorageManager

    os.makedirs(dest, exist_ok=True)
    for name in RESET_FILES:
        path = os.path.join(dest, name)
        if os.path.exists(path):
            os.remove(path)
    for name in SAMPLE_FILES:
        shutil.copyfile(os.path.join(samples, name), os.path.join(dest, name))

    storage = StorageManager(dest)
    active, ended = storage.load_all()
    orphans = storage.load_graph_data(active + ended)
    tasks: List[dict] = active + ended + orphans

    dates = [d for t in tasks for d in [_parse(t.get("date_started", "")), _parse(t.get("date_ended", ""))]
             + [_parse(e.get("date", "")) for e in t.get("log", [])] if d]
    today = today or date.today()
    days = 7 * ((today - max(dates)).days // 7) if dates else 0   # whole weeks, never into the future
    if days:
        for t in tasks:
            for key in ("date_started", "date_ended", "ended_at"):
                if t.get(key):
                    t[key] = _shift(t[key], days)
            for entry in t.get("log", []):
                entry["date"] = _shift(entry.get("date", ""), days)
    storage.save_all(active, ended, orphans)
    return days
