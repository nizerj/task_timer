"""Multi-Task Time Tracker.

Package layout (each module owns one concern):

- ``timeutils``  - HH:MM:SS formatting/parsing and date/timestamp helpers
- ``models``     - the task record (a plain dict), name/code validation, helpers
- ``stopwatch``  - start / pause / resume / elapsed timing of one session
- ``engine``     - task management: add, switch, record, done, state snapshot
- ``pay``        - pay rates (flat first hour, hourly, limit) and payment per session
- ``reports``    - graph data: hours and payment per day/week/month
- ``storage``    - persistence: sheet layout + CSV and ODS writers/readers
- ``gui``        - pywebview window / browser mode, JS bridge (``TaskTimerAPI``) and web assets
- ``notifications`` - hourly desktop notifications (with do-not-disturb)
- ``instance``   - one running app per data folder, running detached, --stop/--status
- ``shutdown``   - save the running session when stopped while a GUI event loop runs
- ``paths``      - default data folder (data/) and moving older files there
- ``cli``        - command-line entry point (``python3 main.py``)
"""

from .timeutils import format_seconds, parse_hhmmss, get_current_date, get_current_timestamp
from .stopwatch import Stopwatch
from .storage import BASE_HEADERS, StorageManager
from .engine import TaskTimerEngine
from .gui.api import TaskTimerAPI

__all__ = [
    "BASE_HEADERS",
    "Stopwatch",
    "StorageManager",
    "TaskTimerAPI",
    "TaskTimerEngine",
    "format_seconds",
    "get_current_date",
    "get_current_timestamp",
    "parse_hhmmss",
]
