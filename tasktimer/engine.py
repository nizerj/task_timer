"""Task management: the core application logic, independent of GUI and files.

The engine keeps the active tasks, the ended tasks and which task is currently
selected, drives a single :class:`Stopwatch` for the selected task, and saves
through a :class:`StorageManager` after every change that affects the sheet.

Every public action returns a dict ``{"success": bool, ...}``; on success it
contains ``"state"`` (see :meth:`TaskTimerEngine.get_state`), on failure an
``"error"`` message. The web UI relies on this shape.
"""

from typing import Any, Dict, List, Optional

from .models import (
    STATUS_DONE,
    STATUS_IDLE,
    STATUS_PAUSED,
    STATUS_RUNNING,
    Task,
    add_session,
    clean_code,
    clean_name,
    ended_view,
    make_task,
    sort_ended_tasks,
    task_view,
)
from .pay import NO_PAY, clean_pay
from .reports import build_graph_data
from .stopwatch import Stopwatch
from .storage import StorageManager
import os
from datetime import datetime

from .timeutils import format_seconds, get_current_date, get_current_timestamp


class TaskTimerEngine:
    def __init__(self, storage: StorageManager, stopwatch: Optional[Stopwatch] = None):
        self.storage = storage
        self.settings: Dict[str, Any] = self.storage.load_settings()
        loaded_active, loaded_ended = self.storage.load_all()

        self.tasks: Dict[str, Task] = {t["id"]: t for t in loaded_active}
        self.ended_tasks: List[Task] = loaded_ended
        # pay settings and dated sessions for the graphs; rows of the graph
        # file that match no task are kept as they are
        self.orphans: List[Task] = self.storage.load_graph_data(loaded_active + loaded_ended)
        self.active_task_id: Optional[str] = self._first_task_id()
        self.stopwatch = stopwatch or Stopwatch()

        # First start with graph support (or file deleted): write the graph
        # data now, which also brings older task files up to the current layout.
        if not os.path.exists(self.storage.graph_csv_path):
            self.sync_storage()

    # ------------------------------------------------------------------ helpers

    @property
    def is_running(self) -> bool:
        return self.stopwatch.is_running

    @property
    def is_paused(self) -> bool:
        return self.stopwatch.is_paused

    def _first_task_id(self) -> Optional[str]:
        return next(iter(self.tasks), None)

    def _ok(self, **extra: Any) -> Dict[str, Any]:
        return {"success": True, **extra, "state": self.get_state()}

    @staticmethod
    def _error(message: str) -> Dict[str, Any]:
        return {"success": False, "error": message}

    def _commit_session(self, task: Task) -> None:
        """Add the current stopwatch session to ``task`` and stop the stopwatch."""
        add_session(task, self.get_current_live_session_seconds(),
                    started_at=self.stopwatch.session_started_at, ended_at=self.stopwatch.now())
        self.stopwatch.reset()

    def get_current_live_session_seconds(self) -> float:
        return self.stopwatch.elapsed()

    def sync_storage(self) -> None:
        self.storage.save_all(list(self.tasks.values()), self.ended_tasks, self.orphans)

    def _pay_defaults(self) -> Dict[str, Any]:
        try:
            return clean_pay(self.settings.get("pay_defaults"))
        except ValueError:
            return dict(NO_PAY)

    def _set_pay_defaults(self, pay: Dict[str, Any]) -> None:
        """The last pay setting entered becomes the default for new tasks."""
        if pay != self._pay_defaults():
            self.settings["pay_defaults"] = dict(pay)
            self.storage.save_settings(self.settings)

    # ------------------------------------------------------------------ actions

    def _find_task(self, task_id: str) -> Optional[Task]:
        """An active or ended task by id."""
        if task_id in self.tasks:
            return self.tasks[task_id]
        return next((t for t in self.ended_tasks if t["id"] == task_id), None)

    def add_task(self, name: str, code: str = "", pay: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Add a task. ``pay`` ({flat, hourly, limit}) defaults to the last pay
        setting used; a given one becomes the new default."""
        try:
            task_name = clean_name(name)
            task_code = clean_code(code)
            task_pay = clean_pay(pay) if pay is not None else self._pay_defaults()
        except ValueError as exc:
            return self._error(str(exc))

        if pay is not None:
            self._set_pay_defaults(task_pay)
        new_task = make_task(task_name, date_started=get_current_date(), code=task_code, pay=task_pay)
        task_id = new_task["id"]

        self.tasks[task_id] = new_task
        if self.active_task_id is None:
            self.active_task_id = task_id

        self.sync_storage()
        return self._ok(task_id=task_id)

    def update_task(self, task_id: str, name: Optional[str] = None, code: Optional[str] = None,
                    pay: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Change the name, code and/or pay setting of an active or ended task.

        ``None`` leaves a field unchanged; an empty code removes the code. A
        changed pay setting also becomes the default for new tasks.
        """
        task = self._find_task(task_id)
        if task is None:
            return self._error("Task not found.")
        try:
            new_name = clean_name(name) if name is not None else task["name"]
            new_code = clean_code(code) if code is not None else task.get("code", "")
            new_pay = clean_pay(pay) if pay is not None else task.get("pay", dict(NO_PAY))
        except ValueError as exc:
            return self._error(str(exc))

        task["name"] = new_name
        task["code"] = new_code
        if pay is not None:
            task["pay"] = new_pay
            self._set_pay_defaults(new_pay)
        self.sync_storage()
        return self._ok()

    def set_do_not_disturb(self, enabled: bool) -> Dict[str, Any]:
        """Turn the hourly notifications off (True) or on (False). Remembered across restarts."""
        self.settings["do_not_disturb"] = bool(enabled)
        self.storage.save_settings(self.settings)
        return self._ok()

    def start_task(self, task_id: Optional[str] = None) -> Dict[str, Any]:
        """Start or resume the selected task. Starting another task switches to it."""
        target_id = task_id or self.active_task_id
        if not target_id or target_id not in self.tasks:
            return self._error("No valid active task to start.")

        if target_id != self.active_task_id:
            return self.switch_task(target_id)

        if self.is_running:
            return self._ok()

        if self.is_paused:
            self.stopwatch.resume()
        else:
            self.stopwatch.start()
        self.tasks[target_id]["status"] = STATUS_RUNNING

        return self._ok()

    def pause_task(self) -> Dict[str, Any]:
        if not self.active_task_id or self.active_task_id not in self.tasks:
            return self._error("No active task selected.")

        if not self.is_running:
            return self._error("Active task is not currently running.")

        self.stopwatch.pause()
        self.tasks[self.active_task_id]["status"] = STATUS_PAUSED

        return self._ok()

    def record_task(self, notes: str = "") -> Dict[str, Any]:
        """Save the running/paused session to the selected task and stop timing."""
        if not self.active_task_id or self.active_task_id not in self.tasks:
            return self._error("No active task to record.")

        task = self.tasks[self.active_task_id]
        self._commit_session(task)
        task["status"] = STATUS_IDLE

        self.sync_storage()
        return self._ok()

    def record_active_session(self) -> Optional[str]:
        """Save a running or paused session (used when the app closes or is
        stopped). Returns a short description of what was saved, or None."""
        if not self.stopwatch.is_active or self.active_task_id not in self.tasks:
            return None
        seconds = self.get_current_live_session_seconds()
        name = self.tasks[self.active_task_id]["name"]
        self.record_task()
        return f"{format_seconds(seconds)} on \u201c{name}\u201d" if seconds > 0 else None

    def switch_task(self, target_task_id: str) -> Dict[str, Any]:
        """Record the current session (if any) and start timing ``target_task_id``."""
        if target_task_id not in self.tasks:
            return self._error("Target task does not exist.")

        if target_task_id == self.active_task_id and self.is_running:
            return self._ok()

        if self.active_task_id and self.stopwatch.is_active:
            prev_task = self.tasks[self.active_task_id]
            self._commit_session(prev_task)
            prev_task["status"] = STATUS_IDLE

        self.active_task_id = target_task_id
        self.stopwatch.start()
        self.tasks[target_task_id]["status"] = STATUS_RUNNING

        self.sync_storage()
        return self._ok()

    def mark_done(self, task_id: Optional[str] = None) -> Dict[str, Any]:
        """End a task (default: the selected one), recording any pending time."""
        target_id = task_id or self.active_task_id
        if not target_id or target_id not in self.tasks:
            return self._error("Task not found.")

        task = self.tasks[target_id]

        if target_id == self.active_task_id and self.stopwatch.is_active:
            self._commit_session(task)

        task["is_done"] = True
        task["status"] = STATUS_DONE
        task["date_ended"] = get_current_date()
        task["ended_at"] = get_current_timestamp()

        # Remove from active tasks map and append to ended list
        del self.tasks[target_id]
        self.ended_tasks.append(task)

        if self.active_task_id == target_id:
            self.active_task_id = self._first_task_id()

        self.sync_storage()
        return self._ok()

    # -------------------------------------------------------------------- state

    def get_state(self) -> Dict[str, Any]:
        """Snapshot of everything the UI displays (JSON-serialisable)."""
        live_session_sec = self.get_current_live_session_seconds()

        active_list = [
            task_view(task, live_session_sec if tid == self.active_task_id else 0.0)
            for tid, task in self.tasks.items()
        ]

        active_task_data = None
        if self.active_task_id and self.active_task_id in self.tasks:
            active_task_data = task_view(self.tasks[self.active_task_id], live_session_sec)

        return {
            "active_tasks": active_list,
            "ended_tasks": [ended_view(t) for t in sort_ended_tasks(self.ended_tasks)],
            "active_task_id": self.active_task_id,
            "active_task": active_task_data,
            "is_running": self.is_running,
            "is_paused": self.is_paused,
            "session_seconds": live_session_sec,
            "session_formatted": format_seconds(live_session_sec),
            "session_id": self.stopwatch.session_id,
            "do_not_disturb": bool(self.settings.get("do_not_disturb", False)),
            "reminder_interval_minutes": self.settings.get("reminder_interval_minutes", 60),
            "pay_defaults": self._pay_defaults(),
            "files": {
                "csv": self.storage.csv_path,
                "ods": self.storage.ods_path,
            },
        }

    # -------------------------------------------------------------- graphs

    def get_graph_data(self, period: str = "day") -> Dict[str, Any]:
        """Hours and expected payment per day/week/month (see ``reports``),
        including the running session."""
        live = None
        if self.stopwatch.is_active and self.active_task_id in self.tasks:
            seconds = self.get_current_live_session_seconds()
            started = self.stopwatch.session_started_at or self.stopwatch.now()
            if seconds > 0:
                start = datetime.fromtimestamp(started)
                live = {"task": self.tasks[self.active_task_id],
                        "entry": {"date": start.strftime("%Y-%m-%d"), "start": start.strftime("%H:%M:%S"),
                                  "end": "", "seconds": seconds, "imported": False}}
        try:
            data = build_graph_data(list(self.tasks.values()) + self.ended_tasks + self.orphans, period,
                                    today=datetime.fromtimestamp(self.stopwatch.now()).date(), live=live)
        except ValueError as exc:
            return self._error(str(exc))
        return {"success": True, **data}
