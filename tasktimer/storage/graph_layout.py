"""Layout of the graph data (``graph_data.csv`` and the ODS "Graph Data" tab).

Two tables, separated by a blank line:

1. One row per task - pay setting and totals:
   Task Name | Task Code | Task Started | Status | Flat Rate (1st hour) | Hour Rate |
   Limit (hours) | Hours Worked | Payable Hours | Expected Payment

2. One row per recorded session - what the graphs are built from:
   Date | Start | End | Task Name | Task Code | Task Started | Duration | Hours | Payment | Note

Rows are linked to tasks by (Task Name, Task Code, Task Started), since the
task sheet has no ID column. Sessions recorded before dates were kept are
written with Note "imported" and the task's start date. Totals and payments
are recalculated on every save; only the pay settings and the session dates,
times and durations are read back.
"""

from typing import Any, Dict, Iterable, List, Sequence, Tuple

from ..pay import NO_PAY, format_amount, payable_hours, session_payments
from ..timeutils import format_seconds, parse_hhmmss

TASK_HEADERS = ["Task Name", "Task Code", "Task Started", "Status", "Flat Rate (1st hour)", "Hour Rate",
                "Limit (hours)", "Hours Worked", "Payable Hours", "Expected Payment"]
SESSION_HEADERS = ["Date", "Start", "End", "Task Name", "Task Code", "Task Started", "Duration", "Hours",
                   "Payment", "Note"]
IMPORTED_NOTE = "imported"

Key = Tuple[str, str, str]
Row = List[str]


def task_key(task: Dict[str, Any]) -> Key:
    return (task.get("name", ""), task.get("code", ""), task.get("date_started", ""))


def ordered_log(task: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Sessions in the order worked (imported ones, being older, first)."""
    return sorted(task.get("log", []), key=lambda e: (not e.get("imported"), e.get("date", ""), e.get("start", "")))


def _hours(seconds: float) -> str:
    return f"{seconds / 3600:.2f}"


def _money(value: float) -> str:
    return f"{value:.2f}"


def build_graph_sheet(tasks: Iterable[Dict[str, Any]]) -> List[Tuple[Row, List[Row]]]:
    """``[(task headers, task rows), (session headers, session rows)]``."""
    task_rows: List[Row] = []
    session_rows: List[Tuple[Tuple[str, str], Row]] = []
    for task in tasks:
        pay = task.get("pay") or NO_PAY
        log = ordered_log(task)
        payments = session_payments([e["seconds"] for e in log], pay)
        worked = sum(e["seconds"] for e in log)
        name, code, started = task_key(task)
        status = "ENDED" if task.get("is_done") else "ACTIVE"
        task_rows.append([
            name, code, started, status,
            format_amount(pay.get("flat") or 0.0), format_amount(pay.get("hourly") or 0.0),
            format_amount(pay.get("limit")),
            _hours(worked), f"{payable_hours(worked / 3600, pay):.2f}", _money(sum(payments)),
        ])
        for entry, payment in zip(log, payments):
            row = [entry.get("date", ""), entry.get("start", ""), entry.get("end", ""), name, code, started,
                   format_seconds(entry["seconds"]), _hours(entry["seconds"]), _money(payment),
                   IMPORTED_NOTE if entry.get("imported") else ""]
            session_rows.append(((entry.get("date", ""), entry.get("start", "")), row))
    session_rows.sort(key=lambda item: item[0])
    return [(list(TASK_HEADERS), task_rows), (list(SESSION_HEADERS), [r for _, r in session_rows])]


def parse_graph_sheet(rows: Iterable[Sequence[str]]) -> Tuple[Dict[Key, Dict[str, Any]], Dict[Key, List[Dict[str, Any]]]]:
    """Rows of ``graph_data.csv`` -> ``(pay by task key, sessions by task key)``.

    Tables are recognised by their header rows, in any order. Unreadable
    rows are skipped.
    """
    from ..pay import clean_pay

    pays: Dict[Key, Dict[str, Any]] = {}
    logs: Dict[Key, List[Dict[str, Any]]] = {}
    columns: Dict[str, int] = {}
    table = None

    for row in rows:
        if not row or not any(c.strip() for c in row):
            continue
        first = row[0].strip()
        if first == TASK_HEADERS[0] and "Flat Rate (1st hour)" in row:
            table, columns = "tasks", {h.strip(): i for i, h in enumerate(row)}
            continue
        if first == SESSION_HEADERS[0] and "Duration" in row:
            table, columns = "sessions", {h.strip(): i for i, h in enumerate(row)}
            continue

        def get(name: str) -> str:
            i = columns.get(name)
            return row[i].strip() if i is not None and i < len(row) else ""

        key = (get("Task Name"), get("Task Code"), get("Task Started"))
        if not key[0]:
            continue
        if table == "tasks":
            try:
                pays[key] = clean_pay({"flat": get("Flat Rate (1st hour)"), "hourly": get("Hour Rate"),
                                       "limit": get("Limit (hours)")})
            except ValueError:
                continue
        elif table == "sessions":
            seconds = parse_hhmmss(get("Duration"))
            if seconds <= 0:
                continue
            logs.setdefault(key, []).append({
                "date": get("Date"), "start": get("Start"), "end": get("End"),
                "seconds": seconds, "imported": get("Note") == IMPORTED_NOTE,
            })
    return pays, logs
