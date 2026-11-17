"""The spreadsheet layout shared by the CSV and ODS files.

One task per line:

    Task Name | Task Code | Date Started | Date Ended | Total Time | Status | Session 1 | Session 2 | ...

Active tasks come first, then one blank line, then ended tasks ordered by their
ended date. This module only converts between task records and rows of
strings; reading and writing files is done by ``csv_store`` / ``ods_store``.

Reading locates columns by their header names, so files written before the
"Task Code" column existed still load (they are rewritten in the current
layout on the next save).
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, Iterable, List, Sequence, Tuple

from ..models import Task, make_task, sort_ended_tasks
from ..timeutils import get_current_date, parse_hhmmss

COL_NAME = "Task Name"
COL_CODE = "Task Code"
COL_STARTED = "Date Started"
COL_ENDED = "Date Ended"
COL_TOTAL = "Total Time"
COL_STATUS = "Status"
SESSION_PREFIX = "Session "

BASE_HEADERS = [COL_NAME, COL_CODE, COL_STARTED, COL_ENDED, COL_TOTAL, COL_STATUS]

# Column index of each base column, for code that needs positions (e.g. ODS formatting)
COLUMN_INDEX = {name: i for i, name in enumerate(BASE_HEADERS)}
FIRST_SESSION_COLUMN = len(BASE_HEADERS)

# The layout before "Task Code" was added (used when a file has no header row to go by)
LEGACY_HEADERS = [COL_NAME, COL_STARTED, COL_ENDED, COL_TOTAL, COL_STATUS]

STATUS_ACTIVE = "ACTIVE"
STATUS_ENDED = "ENDED"

Row = List[str]


def task_to_row(task: Task, status: str) -> Row:
    row = [
        task.get("name", ""),
        task.get("code", ""),
        task.get("date_started", ""),
        task.get("date_ended", ""),
        task.get("total_formatted", "00:00:00"),
        status,
    ]
    row.extend(task.get("sessions", []))
    return row


COL_TOTAL_DECIMAL = "Total Time (decimal)"


def decimal_hours(hhmmss: str) -> str:
    """'06:16:00' -> '6.27' (hours, rounded to 2 decimals); '' if not a time."""
    if not hhmmss or ":" not in hhmmss:
        return ""
    hours = Decimal(int(parse_hhmmss(hhmmss))) / Decimal(3600)
    return str(hours.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def with_decimal_total(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> Tuple[Row, List[Row]]:
    """The task sheet as shown in the ODS file: a "Total Time (decimal)"
    column right after "Total Time" (e.g. 06:16:00 -> 6.27). The CSV file
    keeps the plain layout."""
    i = list(headers).index(COL_TOTAL) + 1
    new_headers = list(headers[:i]) + [COL_TOTAL_DECIMAL] + list(headers[i:])
    new_rows = [list(r[:i]) + [decimal_hours(r[i - 1])] + list(r[i:]) if r else [] for r in rows]
    return new_headers, new_rows


def build_sheet(active_tasks: List[Task], ended_tasks: List[Task]) -> Tuple[Row, List[Row]]:
    """Return ``(headers, rows)`` for the given tasks.

    An empty row separates the active and ended sections when both exist.
    """
    sorted_ended = sort_ended_tasks(ended_tasks)

    max_sessions = max((len(t.get("sessions", [])) for t in active_tasks + sorted_ended), default=0)
    headers = list(BASE_HEADERS) + [f"{SESSION_PREFIX}{i + 1}" for i in range(max_sessions)]

    rows: List[Row] = [task_to_row(t, STATUS_ACTIVE) for t in active_tasks]
    if active_tasks and sorted_ended:
        # Skip one line after the last active task
        rows.append([])
    rows.extend(task_to_row(t, STATUS_ENDED) for t in sorted_ended)

    return headers, rows


class _Columns:
    """Where each field is in a file, based on its header row."""

    def __init__(self, header: Sequence[str]):
        names = [h.strip() for h in header]
        if COL_NAME not in names or COL_STATUS not in names:
            names = list(LEGACY_HEADERS)  # no usable header: assume the original layout
        self.index: Dict[str, int] = {}
        for i, name in enumerate(names):
            self.index.setdefault(name, i)
        self.first_session = self.index[COL_STATUS] + 1

    def get(self, row: Sequence[str], column: str, default: str = "") -> str:
        i = self.index.get(column)
        return row[i].strip() if i is not None and i < len(row) else default


def row_to_task(row: Sequence[str], columns: "_Columns" = None) -> Tuple[Task, bool]:
    """Parse a data row into ``(task, is_ended)``."""
    columns = columns or _Columns(BASE_HEADERS)
    task_name = columns.get(row, COL_NAME)
    code = columns.get(row, COL_CODE)
    date_started = columns.get(row, COL_STARTED)
    date_ended = columns.get(row, COL_ENDED)
    total_time_str = columns.get(row, COL_TOTAL, "00:00:00")
    status_raw = columns.get(row, COL_STATUS, STATUS_ACTIVE).upper() or STATUS_ACTIVE

    sessions = [s.strip() for s in row[columns.first_session:] if s.strip()]

    total_sec = parse_hhmmss(total_time_str)
    if total_sec == 0.0 and sessions:
        total_sec = sum(parse_hhmmss(s) for s in sessions)

    is_ended = status_raw == STATUS_ENDED
    task = make_task(
        name=task_name,
        code=code,
        date_started=date_started or get_current_date(),
        date_ended=date_ended,
        total_seconds=total_sec,
        sessions=sessions,
        is_done=is_ended,
        ended_at=date_ended,
    )
    return task, is_ended


def parse_sheet(rows: Iterable[Sequence[str]]) -> Tuple[List[Task], List[Task]]:
    """Inverse of :func:`build_sheet`: rows (header included) -> ``(active, ended)``.

    Blank rows and rows without a task name are skipped; the first non-blank
    row is treated as the header.
    """
    active_tasks: List[Task] = []
    ended_tasks: List[Task] = []
    columns = None

    for row in rows:
        if not row or not any(field.strip() for field in row):
            continue

        if columns is None:
            columns = _Columns(row)
            continue

        if not columns.get(row, COL_NAME):
            continue

        task, is_ended = row_to_task(row, columns)
        (ended_tasks if is_ended else active_tasks).append(task)

    return active_tasks, ended_tasks
