"""Persistence of tasks to ``task_records.csv`` and ``task_records.ods``.

- ``layout``    - tasks <-> spreadsheet rows (column order, blank separator line)
- ``csv_store`` - CSV file I/O
- ``ods_store`` - ODS file I/O (with spreadsheet formatting, several tabs)
- ``graph_layout`` - the graph data tables (pay settings, dated sessions)
- ``settings_store`` - app settings (JSON)
- ``StorageManager`` (here) - ties them together for a data directory

To add another export format, write a ``<format>_store.py`` with a
``write_<format>(path, headers, rows)`` function and call it from
``StorageManager.save_all``.
"""

import os
from typing import List, Optional, Tuple

from ..models import Task
from ..pay import NO_PAY
from ..timeutils import parse_hhmmss
from .csv_store import read_csv, write_csv
from .graph_layout import build_graph_sheet, parse_graph_sheet, task_key
from .layout import BASE_HEADERS, build_sheet, parse_sheet, with_decimal_total
from .ods_store import write_ods
from .settings_store import load_settings, save_settings

CSV_FILENAME = "task_records.csv"
ODS_FILENAME = "task_records.ods"
SETTINGS_FILENAME = "task_timer_settings.json"
GRAPH_CSV_FILENAME = "graph_data.csv"
GRAPH_SHEET_NAME = "Graph Data"


class StorageManager:
    def __init__(self, data_dir: Optional[str] = None):
        from ..paths import default_data_dir

        self.data_dir = os.path.abspath(data_dir or default_data_dir())
        os.makedirs(self.data_dir, exist_ok=True)
        self.csv_path = os.path.join(self.data_dir, CSV_FILENAME)
        self.ods_path = os.path.join(self.data_dir, ODS_FILENAME)
        self.settings_path = os.path.join(self.data_dir, SETTINGS_FILENAME)
        self.graph_csv_path = os.path.join(self.data_dir, GRAPH_CSV_FILENAME)
        self.ensure_files()

    def ensure_files(self) -> None:
        """Create empty (header-only) files if they don't exist yet."""
        if not os.path.exists(self.csv_path):
            write_csv(self.csv_path, BASE_HEADERS, [])

        if not os.path.exists(self.ods_path):
            self.write_ods(*with_decimal_total(BASE_HEADERS, []))

    def write_ods(self, headers: List[str], rows: List[List[str]]) -> None:
        write_ods(self.ods_path, headers, rows)

    def save_all(self, active_tasks: List[Task], ended_tasks: List[Task], extra_graph_tasks: List[Task] = ()) -> None:
        """Write the task sheet and the graph data (CSV files + ODS with two tabs).
        ``extra_graph_tasks``: graph rows that matched no task, kept as they were."""
        headers, rows = build_sheet(active_tasks, ended_tasks)
        write_csv(self.csv_path, headers, rows)
        graph_blocks = build_graph_sheet(list(active_tasks) + list(ended_tasks) + list(extra_graph_tasks))
        write_csv_blocks(self.graph_csv_path, graph_blocks)
        ods_headers, ods_rows = with_decimal_total(headers, rows)
        write_ods(self.ods_path, ods_headers, ods_rows, extra_sheets=[(GRAPH_SHEET_NAME, graph_blocks)])

    def load_graph_data(self, tasks: List[Task]) -> List[Task]:
        """Attach pay settings and dated sessions from ``graph_data.csv`` to
        ``tasks`` (matched by name, code and start date).

        Tasks with fewer dated sessions than sessions in the task sheet
        (recorded before dates were kept, or graph file missing) get the
        missing ones as "imported" sessions dated with the task's start date.
        Returns graph entries that matched no task, as minimal task records,
        so they are preserved on the next save.
        """
        pays, logs = ({}, {})
        if os.path.exists(self.graph_csv_path):
            pays, logs = parse_graph_sheet(read_csv(self.graph_csv_path))
        for task in tasks:
            key = task_key(task)
            if key in pays:
                task["pay"] = pays.pop(key)
            task["log"] = logs.pop(key, [])
            missing = len(task.get("sessions", [])) - len(task["log"])
            if missing > 0:
                imported = [{"date": task.get("date_started", ""), "start": "", "end": "",
                             "seconds": parse_hhmmss(d), "imported": True}
                            for d in task["sessions"][:missing]]
                task["log"] = [e for e in imported if e["seconds"] > 0] + task["log"]
        orphans = []
        for key in set(pays) | set(logs):
            name, code, started = key
            orphans.append({"name": name, "code": code, "date_started": started, "is_done": True,
                            "pay": pays.get(key, dict(NO_PAY)), "log": logs.get(key, []), "orphan": True})
        return orphans

    def load_settings(self) -> dict:
        return load_settings(self.settings_path)

    def save_settings(self, settings: dict) -> None:
        save_settings(self.settings_path, settings)

    def load_all(self) -> Tuple[List[Task], List[Task]]:
        """Load ``(active_tasks, ended_tasks)`` from the CSV file."""
        if not os.path.exists(self.csv_path):
            return [], []
        return parse_sheet(read_csv(self.csv_path))


def write_csv_blocks(path: str, blocks) -> None:
    """Several tables in one CSV, separated by a blank line."""
    rows: List[List[str]] = []
    for number, (headers, block_rows) in enumerate(blocks):
        if number:
            rows.append([])
        rows.append(list(headers))
        rows.extend(block_rows)
    write_csv(path, rows[0], rows[1:])


__all__ = ["BASE_HEADERS", "CSV_FILENAME", "GRAPH_CSV_FILENAME", "ODS_FILENAME", "SETTINGS_FILENAME",
           "StorageManager"]
