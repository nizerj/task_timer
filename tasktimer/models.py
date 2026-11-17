"""The task record and the helpers that operate on it.

Tasks are plain dicts (they are sent as-is to the web UI through pywebview,
which JSON-serialises them). Keys:

    id, name, code, date_started, date_ended, total_seconds, total_formatted,
    status ("idle" | "running" | "paused" | "done"), is_done, sessions, ended_at

``code`` is an optional identifier made of letters and/or digits (e.g.
"A12B", "00417"). It is always kept as text so leading zeros survive.

``pay`` is the task's pay setting (see ``pay.py``). ``log`` lists the
recorded sessions with their date and time, for the graphs:
    {"date": "YYYY-MM-DD", "start": "HH:MM:SS", "end": "HH:MM:SS",
     "seconds": float, "imported": bool}
("imported" = a session recorded before dates were kept; dated with the
task's start date). ``sessions`` (durations only) stays the source of the
main sheet's Session columns.

Creating tasks and mutating their time totals should go through this module so
the derived fields (e.g. ``total_formatted``) always stay consistent.
"""

import re
import time
import uuid
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from .pay import NO_PAY
from .timeutils import format_seconds

Task = Dict[str, Any]

STATUS_IDLE = "idle"
STATUS_RUNNING = "running"
STATUS_PAUSED = "paused"
STATUS_DONE = "done"


CODE_MAX_LENGTH = 32
_CODE_RE = re.compile(r"[A-Za-z0-9]*")


def clean_name(name: Optional[str]) -> str:
    """Validated task name (surrounding spaces removed). Raises ValueError."""
    if name is not None and not isinstance(name, str):
        raise ValueError("Task name must be text.")
    cleaned = (name or "").strip()
    if not cleaned:
        raise ValueError("Task name cannot be empty.")
    return cleaned


def clean_code(code: Optional[str]) -> str:
    """Validated task code: letters and digits only, may be empty. Raises ValueError."""
    if code is not None and not isinstance(code, str):
        raise ValueError("Task code must be text.")
    cleaned = (code or "").strip()
    if not _CODE_RE.fullmatch(cleaned):
        raise ValueError("Task code may only contain letters and numbers (no spaces or symbols).")
    if len(cleaned) > CODE_MAX_LENGTH:
        raise ValueError(f"Task code can be at most {CODE_MAX_LENGTH} characters long.")
    return cleaned


def new_task_id() -> str:
    return uuid.uuid4().hex[:8]


def make_task(
    name: str,
    date_started: str,
    code: str = "",
    date_ended: str = "",
    total_seconds: float = 0.0,
    sessions: Optional[List[str]] = None,
    is_done: bool = False,
    ended_at: str = "",
    pay: Optional[Dict[str, Any]] = None,
    log: Optional[List[Dict[str, Any]]] = None,
) -> Task:
    """Build a new task record with a fresh id."""
    return {
        "id": new_task_id(),
        "name": name,
        "code": code,
        "date_started": date_started,
        "date_ended": date_ended,
        "total_seconds": total_seconds,
        "total_formatted": format_seconds(total_seconds),
        "status": STATUS_DONE if is_done else STATUS_IDLE,
        "is_done": is_done,
        "sessions": list(sessions) if sessions else [],
        "ended_at": ended_at,
        "pay": dict(pay or NO_PAY),
        "log": list(log or []),
    }


def add_session(task: Task, seconds: float, started_at: Optional[float] = None,
                ended_at: Optional[float] = None) -> None:
    """Append a worked session to ``task`` and update its totals.

    ``started_at`` / ``ended_at`` (epoch seconds) date the session in the
    log used by the graphs. Sessions of zero (or negative) length are ignored.
    """
    if seconds > 0:
        task["sessions"].append(format_seconds(seconds))
        task["total_seconds"] += seconds
        task["total_formatted"] = format_seconds(task["total_seconds"])
        end = datetime.fromtimestamp(ended_at if ended_at is not None else time.time())
        start = datetime.fromtimestamp(started_at) if started_at is not None else end
        task.setdefault("log", []).append({
            "date": start.strftime("%Y-%m-%d"),
            "start": start.strftime("%H:%M:%S"),
            "end": end.strftime("%H:%M:%S"),
            "seconds": float(seconds),
            "imported": False,
        })


def task_view(task: Task, live_seconds: float = 0.0) -> Task:
    """Public snapshot of an active task, with ``live_seconds`` of the running
    session added to its total (used for the UI state)."""
    total = task["total_seconds"] + live_seconds
    return {
        "id": task["id"],
        "name": task["name"],
        "code": task.get("code", ""),
        "date_started": task.get("date_started", ""),
        "date_ended": task.get("date_ended", ""),
        "total_seconds": total,
        "total_formatted": format_seconds(total),
        "status": task["status"],
        "sessions": task.get("sessions", []),
        "pay": task.get("pay", NO_PAY),
    }


def ended_view(task: Task) -> Task:
    """An ended task for the UI state: everything except the (long) session log."""
    return {k: v for k, v in task.items() if k != "log"}


def display_label(task: Task) -> str:
    """'[CODE] Name', or just the name when there is no code."""
    return f"[{task['code']}] {task['name']}" if task.get("code") else task["name"]


def sort_ended_tasks(tasks: Iterable[Task]) -> List[Task]:
    """Ended tasks ordered by ended date (then exact end timestamp)."""
    return sorted(tasks, key=lambda t: (t.get("date_ended", ""), t.get("ended_at", "")))
