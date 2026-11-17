"""End-to-end tests of the task timer: engine + storage (CSV/ODS layout).

These are the original ``test_task_timer.py`` tests. Since the "Task Code"
column was added after "Task Name", the column positions they check moved one
to the right; the ``temp_dir`` fixture lives in ``conftest.py``.
"""

import os
import csv
import time

import odf.opendocument
from odf.table import Table, TableRow

from tasktimer import StorageManager, TaskTimerEngine, format_seconds, parse_hhmmss


def test_format_and_parse_helpers():
    assert format_seconds(0) == "00:00:00"
    assert format_seconds(59) == "00:00:59"
    assert format_seconds(3665) == "01:01:05"

    assert parse_hhmmss("00:00:00") == 0.0
    assert parse_hhmmss("01:01:05") == 3665.0
    assert parse_hhmmss("10:30") == 630.0


def test_storage_init(temp_dir):
    storage = StorageManager(temp_dir)
    assert os.path.exists(storage.csv_path)
    assert os.path.exists(storage.ods_path)

    active, ended = storage.load_all()
    assert active == []
    assert ended == []


def test_add_task_and_sheet_layout(temp_dir):
    storage = StorageManager(temp_dir)
    engine = TaskTimerEngine(storage)

    # Adding tasks
    res1 = engine.add_task("Feature Engineering")
    res2 = engine.add_task("Model Evaluation")
    assert res1["success"]
    assert res2["success"]

    # Verify CSV file structure
    with open(storage.csv_path, "r", encoding="utf-8") as f:
        reader = list(csv.reader(f))

    # Header check: NO ID column, starts with Task Name, then Task Code
    header = reader[0]
    assert header[0] == "Task Name"
    assert header[1] == "Task Code"
    assert header[2] == "Date Started"
    assert header[3] == "Date Ended"
    assert header[4] == "Total Time"
    assert header[5] == "Status"
    assert "ID" not in header

    # Row 1: Task 1
    row1 = reader[1]
    assert row1[0] == "Feature Engineering"
    assert row1[1] == ""  # no code given
    assert len(row1[2].split("-")) == 3  # YYYY-MM-DD
    assert row1[3] == ""  # Date ended is empty while active
    assert row1[4] == "00:00:00"
    assert row1[5] == "ACTIVE"

    # Row 2: Task 2 goes down a line
    row2 = reader[2]
    assert row2[0] == "Model Evaluation"
    assert row2[5] == "ACTIVE"


def test_time_worked_occupies_columns_across_line(temp_dir):
    storage = StorageManager(temp_dir)
    engine = TaskTimerEngine(storage)

    t1 = engine.add_task("Writing Tests")["task_id"]

    # Session 1: run and record
    engine.start_task(t1)
    time.sleep(1.05)
    engine.record_task()

    # Session 2: run again and record
    engine.start_task(t1)
    time.sleep(1.05)
    engine.record_task()

    # Verify that sessions are appended as columns on that task's row
    with open(storage.csv_path, "r", encoding="utf-8") as f:
        reader = list(csv.reader(f))

    header = reader[0]
    assert "Session 1" in header
    assert "Session 2" in header

    row1 = reader[1]
    assert row1[0] == "Writing Tests"
    assert row1[5] == "ACTIVE"
    # Session 1 column (index 6) and Session 2 column (index 7)
    assert row1[6] != ""
    assert row1[7] != ""
    # Total time should be >= 2.0s
    assert parse_hhmmss(row1[4]) >= 2.0


def test_task_switching_auto_records_and_starts(temp_dir):
    storage = StorageManager(temp_dir)
    engine = TaskTimerEngine(storage)

    t1 = engine.add_task("Task 1")["task_id"]
    t2 = engine.add_task("Task 2")["task_id"]

    engine.start_task(t1)
    time.sleep(0.3)

    # Switch to Task 2: auto-records Task 1, stops Task 1, starts Task 2
    engine.switch_task(t2)
    assert engine.active_task_id == t2
    assert engine.is_running
    assert not engine.is_paused

    time.sleep(0.2)
    engine.record_task()

    with open(storage.csv_path, "r", encoding="utf-8") as f:
        reader = list(csv.reader(f))

    t1_row = [r for r in reader if r and r[0] == "Task 1"][0]
    t2_row = [r for r in reader if r and r[0] == "Task 2"][0]

    # Task 1 must have its recorded session in Session 1
    assert t1_row[6] != ""
    # Task 2 must have its recorded session in Session 1
    assert t2_row[6] != ""


def test_pause_and_resume(temp_dir):
    storage = StorageManager(temp_dir)
    engine = TaskTimerEngine(storage)

    t1 = engine.add_task("Documentation")["task_id"]
    engine.start_task(t1)
    time.sleep(0.2)

    engine.pause_task()
    assert engine.is_paused
    assert not engine.is_running

    paused_time = engine.get_current_live_session_seconds()
    time.sleep(0.1)
    assert abs(engine.get_current_live_session_seconds() - paused_time) < 0.05

    engine.start_task(t1)
    assert engine.is_running
    assert not engine.is_paused


def test_ended_tasks_placement_and_sorting(temp_dir):
    storage = StorageManager(temp_dir)
    engine = TaskTimerEngine(storage)

    # Create 3 tasks
    t1 = engine.add_task("Task Alpha")["task_id"]
    t2 = engine.add_task("Task Beta")["task_id"]
    t3 = engine.add_task("Active Remaining")["task_id"]

    # End Task Alpha
    engine.start_task(t1)
    time.sleep(0.2)
    engine.mark_done(t1)

    # End Task Beta slightly later
    engine.start_task(t2)
    time.sleep(0.2)
    engine.mark_done(t2)

    # Active remaining task has some time
    engine.start_task(t3)
    time.sleep(0.2)
    engine.record_task()

    with open(storage.csv_path, "r", encoding="utf-8") as f:
        reader = list(csv.reader(f))

    # Line 0: Header
    assert reader[0][0] == "Task Name"

    # Line 1: Active Remaining
    assert reader[1][0] == "Active Remaining"
    assert reader[1][5] == "ACTIVE"

    # Line 2: Empty skipped line after active tasks
    assert reader[2] == []

    # Lines 3 and 4: Ended tasks in ended date order
    assert reader[3][0] == "Task Alpha"
    assert reader[3][5] == "ENDED"
    assert len(reader[3][3].split("-")) == 3  # Date ended YYYY-MM-DD

    assert reader[4][0] == "Task Beta"
    assert reader[4][5] == "ENDED"
    assert len(reader[4][3].split("-")) == 3


def test_done_task_excluded_from_active_selection(temp_dir):
    storage = StorageManager(temp_dir)
    engine = TaskTimerEngine(storage)

    t1 = engine.add_task("To Finish")["task_id"]
    t2 = engine.add_task("To Keep")["task_id"]

    engine.mark_done(t1)

    state = engine.get_state()
    active_ids = [t["id"] for t in state["active_tasks"]]
    assert t1 not in active_ids
    assert t2 in active_ids

    # Reload from CSV to verify persistence
    engine2 = TaskTimerEngine(StorageManager(temp_dir))
    state2 = engine2.get_state()
    active_names2 = [t["name"] for t in state2["active_tasks"]]
    ended_names2 = [t["name"] for t in state2["ended_tasks"]]

    assert "To Finish" not in active_names2
    assert "To Finish" in ended_names2
    assert "To Keep" in active_names2


def test_ods_sync_layout(temp_dir):
    storage = StorageManager(temp_dir)
    engine = TaskTimerEngine(storage)

    t1 = engine.add_task("Active ODS Task")["task_id"]
    t2 = engine.add_task("Ended ODS Task")["task_id"]
    engine.mark_done(t2)

    doc = odf.opendocument.load(storage.ods_path)
    table = doc.spreadsheet.getElementsByType(Table)[0]
    rows = table.getElementsByType(TableRow)

    # 1 header + 1 active + 1 empty skipped + 1 ended = 4 rows
    assert len(rows) == 4


def test_task_code_is_second_column(temp_dir):
    storage = StorageManager(temp_dir)
    engine = TaskTimerEngine(storage)
    engine.add_task("Numeric code", "00417")
    engine.add_task("Mixed code", "AB12c")

    with open(storage.csv_path, "r", encoding="utf-8") as f:
        reader = list(csv.reader(f))
    assert reader[1][:2] == ["Numeric code", "00417"]  # leading zeros kept
    assert reader[2][:2] == ["Mixed code", "AB12c"]
