"""The bridge between the web UI and the engine.

An instance is passed to pywebview as ``js_api``; each public method becomes
callable from JavaScript as ``window.pywebview.api.<method>(...)`` (see
``web/js/api.js``). Return values must be JSON-serialisable. Browser mode
exposes exactly the same methods over HTTP.

pywebview runs every JavaScript call in its own thread and the reminder
thread reads the state too, so all calls are serialised with a lock.

To expose a new feature to the UI: implement it in the engine (or another
backend module), add a thin method here, then call it from JS with
``callApi('<method>', ...)``. Anything that must *not* be callable from JS
goes in an attribute or function whose name starts with ``_``.
"""

import threading
from typing import Any, Dict, Optional

from ..engine import TaskTimerEngine
from ..storage import StorageManager


class TaskTimerAPI:
    def __init__(self, engine: TaskTimerEngine):
        self.engine = engine
        self._lock = threading.RLock()

    def get_state(self) -> Dict[str, Any]:
        with self._lock:
            return self.engine.get_state()

    def add_task(self, name: str, code: str = "", pay: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        with self._lock:
            return self.engine.add_task(name, code, pay)

    def update_task(self, task_id: str, name: Optional[str] = None, code: Optional[str] = None,
                    pay: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        with self._lock:
            return self.engine.update_task(task_id, name=name, code=code, pay=pay)

    def get_graph_data(self, period: str = "day") -> Dict[str, Any]:
        with self._lock:
            return self.engine.get_graph_data(period)

    def switch_task(self, task_id: str) -> Dict[str, Any]:
        with self._lock:
            return self.engine.switch_task(task_id)

    def start_task(self, task_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            return self.engine.start_task(task_id)

    def pause_task(self) -> Dict[str, Any]:
        with self._lock:
            return self.engine.pause_task()

    def record_task(self, notes: str = "") -> Dict[str, Any]:
        with self._lock:
            return self.engine.record_task(notes)

    def mark_done(self, task_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            return self.engine.mark_done(task_id)

    def set_do_not_disturb(self, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            return self.engine.set_do_not_disturb(enabled)

    def _save_running_session(self) -> Optional[str]:
        """Record the running/paused session before the app closes (not
        callable from JS: private name). Returns what was saved, if anything."""
        with self._lock:
            return self.engine.record_active_session()

    def get_file_paths(self) -> Dict[str, str]:
        return {
            "csv": self.engine.storage.csv_path,
            "ods": self.engine.storage.ods_path,
        }


def create_api(data_dir: Optional[str] = None, reminders: bool = True) -> TaskTimerAPI:
    """The app for ``data_dir``: storage, engine and bridge, plus the hourly
    reminder thread (unless ``reminders`` is False)."""
    api = TaskTimerAPI(TaskTimerEngine(StorageManager(data_dir=data_dir)))
    if reminders:
        from ..notifications import start_reminders

        start_reminders(api)
    return api
