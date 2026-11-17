"""graph_data.csv and the "Graph Data" tab of the ODS file."""

import csv
import os

import odf.opendocument
from odf.table import Table, TableCell, TableRow

from tasktimer import StorageManager
from tasktimer.models import make_task
from tasktimer.storage.graph_layout import SESSION_HEADERS, TASK_HEADERS, build_graph_sheet, parse_graph_sheet

H = 3600


def _task(name="Report", code="A1", pay=None, log=None, sessions=None, done=False):
    t = make_task(name, date_started="2026-11-01", code=code, pay=pay, log=log,
                  sessions=sessions or [], is_done=done)
    return t


LOG = [{"date": "2026-11-02", "start": "09:00:00", "end": "11:00:00", "seconds": 2 * H, "imported": False},
       {"date": "2026-11-03", "start": "14:00:00", "end": "14:30:00", "seconds": 0.5 * H, "imported": False}]
PAY = {"flat": 50.0, "hourly": 20.0, "limit": 2.0}


def test_build_tables():
    (task_headers, task_rows), (session_headers, session_rows) = build_graph_sheet([_task(pay=PAY, log=LOG)])
    assert task_headers == TASK_HEADERS and session_headers == SESSION_HEADERS
    assert task_rows == [["Report", "A1", "2026-11-01", "ACTIVE", "50", "20", "2", "2.50", "2.00", "70.00"]]
    assert session_rows == [
        ["2026-11-02", "09:00:00", "11:00:00", "Report", "A1", "2026-11-01", "02:00:00", "2.00", "70.00", ""],
        ["2026-11-03", "14:00:00", "14:30:00", "Report", "A1", "2026-11-01", "00:30:00", "0.50", "0.00", ""],
    ]


def test_parse_round_trip():
    blocks = build_graph_sheet([_task(pay=PAY, log=LOG)])
    rows = []
    for headers, block_rows in blocks:
        rows += [headers] + block_rows + [[]]
    pays, logs = parse_graph_sheet(rows)
    key = ("Report", "A1", "2026-11-01")
    assert pays[key] == PAY
    assert [(e["date"], e["start"], e["seconds"]) for e in logs[key]] == [
        ("2026-11-02", "09:00:00", 2 * H), ("2026-11-03", "14:00:00", 0.5 * H)]


def test_storage_saves_and_reloads(temp_dir):
    storage = StorageManager(temp_dir)
    t = _task(pay=PAY, log=LOG, sessions=["02:00:00", "00:30:00"])
    storage.save_all([t], [])
    assert os.path.exists(storage.graph_csv_path)

    active, ended = storage.load_all()
    orphans = storage.load_graph_data(active + ended)
    assert orphans == []
    assert active[0]["pay"] == PAY
    assert [e["seconds"] for e in active[0]["log"]] == [2 * H, 0.5 * H]


def test_sessions_without_dates_are_imported(temp_dir):
    """Task files from before the graph view: sessions get the task's start date."""
    storage = StorageManager(temp_dir)
    with open(storage.csv_path, "w", encoding="utf-8", newline="") as f:
        f.write("Task Name,Task Code,Date Started,Date Ended,Total Time,Status,Session 1,Session 2\r\n"
                "Old,,2026-10-01,,01:30:00,ACTIVE,01:00:00,00:30:00\r\n")
    active, ended = storage.load_all()
    storage.load_graph_data(active)
    log = active[0]["log"]
    assert [(e["date"], e["seconds"], e["imported"]) for e in log] == [
        ("2026-10-01", H, True), ("2026-10-01", 0.5 * H, True)]

    storage.save_all(active, ended)
    with open(storage.graph_csv_path, encoding="utf-8") as f:
        text = f.read()
    assert text.count(",imported") == 2


def test_rows_for_unknown_tasks_are_kept(temp_dir):
    storage = StorageManager(temp_dir)
    storage.save_all([_task(name="Renamed by hand in the CSV", pay=PAY, log=LOG)], [])
    with open(storage.csv_path, "w", encoding="utf-8", newline="") as f:
        f.write("Task Name,Task Code,Date Started,Date Ended,Total Time,Status\r\n")
    active, ended = storage.load_all()
    orphans = storage.load_graph_data(active + ended)
    assert len(orphans) == 1 and orphans[0]["name"] == "Renamed by hand in the CSV"
    storage.save_all(active, ended, orphans)
    with open(storage.graph_csv_path, encoding="utf-8") as f:
        assert "Renamed by hand in the CSV" in f.read()


def test_graph_csv_has_two_tables(temp_dir):
    storage = StorageManager(temp_dir)
    storage.save_all([_task(pay=PAY, log=LOG)], [])
    with open(storage.graph_csv_path, encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == TASK_HEADERS
    assert rows[2] == []
    assert rows[3] == SESSION_HEADERS
    assert len(rows) == 6


def test_ods_has_graph_data_tab_with_types(temp_dir):
    storage = StorageManager(temp_dir)
    storage.save_all([_task(pay=PAY, log=LOG)], [])
    doc = odf.opendocument.load(storage.ods_path)
    tables = doc.spreadsheet.getElementsByType(Table)
    assert [t.getAttribute("name") for t in tables] == ["Tasks", "Graph Data"]
    rows = tables[1].getElementsByType(TableRow)
    task_row = rows[1].getElementsByType(TableCell)
    assert task_row[4].getAttribute("valuetype") == "float" and str(task_row[4]) == "50"     # flat rate
    assert task_row[9].getAttribute("valuetype") == "float" and task_row[9].getAttribute("value") == "70.00"
    session = rows[4].getElementsByType(TableCell)
    assert session[0].getAttribute("valuetype") == "date"
    assert session[1].getAttribute("valuetype") == "time" and session[1].getAttribute("timevalue") == "PT09H00M00S"
    assert session[6].getAttribute("timevalue") == "PT02H00M00S"


def test_graph_file_is_created_at_startup_for_existing_data(temp_dir):
    from tasktimer import TaskTimerEngine

    with open(os.path.join(temp_dir, "task_records.csv"), "w", encoding="utf-8", newline="") as f:
        f.write("Task Name,Date Started,Date Ended,Total Time,Status,Session 1\r\n"
                "Legacy,2026-10-01,,01:00:00,ACTIVE,01:00:00\r\n")
    engine = TaskTimerEngine(StorageManager(temp_dir))
    with open(engine.storage.graph_csv_path, encoding="utf-8") as f:
        assert "2026-10-01,,,Legacy,,2026-10-01,01:00:00,1.00,0.00,imported" in f.read()
    with open(engine.storage.csv_path, encoding="utf-8") as f:
        assert f.readline().startswith("Task Name,Task Code,")     # converted to the current layout
