"""Hourly reminders: notify after every full hour of a running work session.

"Session" = the stopwatch run that started with Start/switch; pausing and
resuming continue it, Record/Done/switching end it. Paused time doesn't
count. With do-not-disturb on, the reminder is skipped (not sent later).
The interval is the ``reminder_interval_minutes`` setting (default 60).
"""

import sys
import threading
from typing import Any, Callable, Dict, Optional, Tuple

from .senders import send_notification

CHECK_EVERY_SECONDS = 5.0
DEFAULT_INTERVAL_MINUTES = 60


def _duration_words(minutes: int) -> str:
    if minutes % 60 == 0:
        hours = minutes // 60
        return f"{hours} hour{'s' if hours != 1 else ''}"
    return f"{minutes} minute{'s' if minutes != 1 else ''}"


class HourlyReminder:
    """Pure decision logic: given engine state, is a reminder due?"""

    def __init__(self):
        self._session_id = None
        self._notified_count = 0

    def check(self, state: Dict[str, Any]) -> Optional[Tuple[str, str]]:
        """Returns ``(title, body)`` when a reminder is due, else None.
        Each interval of a session is reported at most once."""
        if not state.get("is_running"):
            return None
        try:
            minutes = int(state.get("reminder_interval_minutes") or DEFAULT_INTERVAL_MINUTES)
        except (TypeError, ValueError):
            minutes = DEFAULT_INTERVAL_MINUTES
        minutes = max(1, minutes)

        if state.get("session_id") != self._session_id:
            self._session_id = state.get("session_id")
            self._notified_count = 0

        count = int(state.get("session_seconds", 0) // (minutes * 60))
        if count <= self._notified_count:
            return None
        self._notified_count = count

        task = state.get("active_task") or {}
        label = f"[{task['code']}] {task.get('name', '')}" if task.get("code") else task.get("name", "your task")
        worked = _duration_words(minutes * count)
        title = f"{worked[0].upper()}{worked[1:]} done"
        body = f"You have been working on \u201c{label}\u201d for {worked}. Total on this task: {task.get('total_formatted', '')}."
        return title, body


class ReminderService:
    """Checks the state every few seconds in a background thread."""

    def __init__(
        self,
        get_state: Callable[[], Dict[str, Any]],
        notify: Callable[[str, str], Tuple[bool, str]] = send_notification,
        interval: float = CHECK_EVERY_SECONDS,
        log: Callable[[str], None] = None,
    ):
        self._get_state = get_state
        self._notify = notify
        self._interval = interval
        self._reminder = HourlyReminder()
        self._stop = threading.Event()
        self._thread = None
        self._log = log or (lambda msg: print(f"[reminder] {msg}", file=sys.stderr, flush=True))

    def check_now(self) -> Optional[str]:
        """One check. Returns what happened: None, 'suppressed', 'sent' or 'failed'."""
        state = self._get_state()
        due = self._reminder.check(state)
        if not due:
            return None
        title, body = due
        if state.get("do_not_disturb"):
            self._log(f"do not disturb is on, skipped: {title}")
            return "suppressed"
        sent, detail = self._notify(title, body)
        self._log(f"{'sent via ' if sent else 'could not send: '}{detail}: {title}")
        return "sent" if sent else "failed"

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self.check_now()
            except Exception as exc:  # never let the reminder thread die
                self._log(f"error: {type(exc).__name__}: {exc}")

    def start(self) -> "ReminderService":
        self._thread = threading.Thread(target=self._run, name="reminders", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()


def start_reminders(api) -> ReminderService:
    """Start hourly reminders for a ``TaskTimerAPI`` (uses its thread-safe get_state)."""
    return ReminderService(api.get_state).start()
