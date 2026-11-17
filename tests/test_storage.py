"""Tests for the sheet layout and the CSV/ODS stores."""

import pytest

import odf.opendocument
from odf.table import Table, TableCell, TableRow

from tasktimer import StorageManager
from tasktimer.models import make_task
from tasktimer.storage.layout import BASE_HEADERS, build_sheet, parse_sheet


def _task(name, sessions=(), total="00:00:00", **kw):
    t = make_task(name, date_started="2024-01-01", sessions=list(sessions), **kw)
    t["total_formatted"] = total
    return t


def test_build_sheet_layout():
    active = [_task("A", ["00:00:05"], "00:00:05")]
    ended = [
        _task("Late", date_ended="2024-03-01", is_done=True),
        _task("Early", ["00:01:00", "00:02:00"], "00:03:00", date_ended="2024-02-01", is_done=True),
    ]
    headers, rows = build_sheet(active, ended)

    assert headers == BASE_HEADERS + ["Session 1", "Session 2"]
    assert BASE_HEADERS[:2] == ["Task Name", "Task Code"]
    assert rows[0] == ["A", "", "2024-01-01", "", "00:00:05", "ACTIVE", "00:00:05"]
    assert rows[1] == []  # separator line
    assert [r[0] for r in rows[2:]] == ["Early", "Late"]  # ordered by ended date
    assert rows[2][5] == "ENDED"


def test_no_separator_without_both_sections():
    _, rows = build_sheet([_task("A")], [])
    assert rows == [["A", "", "2024-01-01", "", "00:00:00", "ACTIVE"]]
    _, rows = build_sheet([], [_task("E", date_ended="2024-01-02", is_done=True)])
    assert len(rows) == 1


def test_parse_sheet_round_trip():
    active = [_task("A", ["00:00:05"], "00:00:05", code="0042")]
    ended = [_task("E", ["00:10:00"], "00:10:00", date_ended="2024-02-01", is_done=True)]
    headers, rows = build_sheet(active, ended)

    loaded_active, loaded_ended = parse_sheet([headers] + rows)
    assert [(t["name"], t["code"], t["total_seconds"], t["sessions"], t["status"]) for t in loaded_active] == [
        ("A", "0042", 5.0, ["00:00:05"], "idle")
    ]
    assert [(t["name"], t["date_ended"], t["is_done"], t["status"]) for t in loaded_ended] == [
        ("E", "2024-02-01", True, "done")
    ]


def test_parse_sheet_tolerates_hand_edited_rows():
    rows = [
        BASE_HEADERS,
        ["", "", ""],                                  # blank -> skipped
        ["  ", "2024-01-01"],                          # no name -> skipped
        ["Short row"],                                 # missing columns -> defaults
        ["Sum", "X1", "2024-01-01", "", "", "active", "00:01:00", "00:00:30"],  # total from sessions
    ]
    active, ended = parse_sheet(rows)
    assert ended == []
    assert [t["name"] for t in active] == ["Short row", "Sum"]
    assert active[0]["date_started"]  # defaulted to today
    assert active[1]["total_seconds"] == 90.0


def test_existing_files_are_not_overwritten(temp_dir):
    storage = StorageManager(temp_dir)
    storage.save_all([_task("Existing")], [])
    storage2 = StorageManager(temp_dir)
    active, _ = storage2.load_all()
    assert [t["name"] for t in active] == ["Existing"]


def test_ods_matches_csv_content(temp_dir):
    storage = StorageManager(temp_dir)
    storage.save_all([_task("A", ["00:00:05"], "00:00:05")], [])

    doc = odf.opendocument.load(storage.ods_path)
    table = doc.spreadsheet.getElementsByType(Table)[0]
    assert table.getAttribute("name") == "Tasks"
    cells = [[str(c) for c in r.getElementsByType(TableCell)] for r in table.getElementsByType(TableRow)]
    # the ODS (only) has "Total Time (decimal)" right after "Total Time"
    assert cells == [
        BASE_HEADERS[:5] + ["Total Time (decimal)", "Status", "Session 1"],
        ["A", "", "2024-01-01", "", "00:00:05", "0.00", "ACTIVE", "00:00:05"],
    ]


def test_legacy_csv_without_code_column_loads(temp_dir):
    """Files written before the Task Code column existed."""
    import os

    legacy = (
        "Task Name,Date Started,Date Ended,Total Time,Status,Session 1,Session 2\r\n"
        "Old task,2024-01-01,,01:30:00,ACTIVE,01:00:00,00:30:00\r\n"
        "\r\n"
        "Old ended,2024-01-02,2024-01-05,00:10:00,ENDED,00:10:00\r\n"
    )
    with open(os.path.join(temp_dir, "task_records.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(legacy)
    active, ended = StorageManager(temp_dir).load_all()
    assert [(t["name"], t["code"], t["date_started"], t["total_seconds"], t["sessions"]) for t in active] == [
        ("Old task", "", "2024-01-01", 5400.0, ["01:00:00", "00:30:00"])
    ]
    assert [(t["name"], t["date_ended"], t["sessions"]) for t in ended] == [("Old ended", "2024-01-05", ["00:10:00"])]


def test_legacy_csv_is_rewritten_in_new_layout(temp_dir):
    import csv
    import os

    from tasktimer import TaskTimerEngine

    with open(os.path.join(temp_dir, "task_records.csv"), "w", encoding="utf-8", newline="") as f:
        f.write("Task Name,Date Started,Date Ended,Total Time,Status,Session 1\r\nOld,2024-01-01,,00:00:05,ACTIVE,00:00:05\r\n")
    engine = TaskTimerEngine(StorageManager(temp_dir))
    engine.update_task(engine.active_task_id, code="7")
    with open(os.path.join(temp_dir, "task_records.csv"), encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0][:6] == BASE_HEADERS
    assert rows[1] == ["Old", "7", "2024-01-01", "", "00:00:05", "ACTIVE", "00:00:05"]


def _ods_cells(path):
    doc = odf.opendocument.load(path)
    table = doc.spreadsheet.getElementsByType(Table)[0]
    return [r.getElementsByType(TableCell) for r in table.getElementsByType(TableRow)]


def test_ods_cells_have_spreadsheet_types(temp_dir):
    storage = StorageManager(temp_dir)
    storage.save_all([_task("A", ["27:05:09"], "27:05:09", code="00417")], [])
    header, row = _ods_cells(storage.ods_path)

    def attr(cell, name):
        return cell.getAttribute(name)

    name, code, started, ended, total, total_decimal, status, session = row
    assert attr(code, "valuetype") == "string" and str(code) == "00417"   # zeros kept
    assert attr(started, "valuetype") == "date" and attr(started, "datevalue") == "2024-01-01"
    assert attr(total, "valuetype") == "time" and attr(total, "timevalue") == "PT27H05M09S"
    assert attr(session, "valuetype") == "time" and str(session) == "27:05:09"
    assert attr(ended, "valuetype") is None and str(ended) == ""          # empty stays empty
    assert attr(status, "valuetype") == "string" and str(status) == "ACTIVE"
    assert attr(total_decimal, "valuetype") == "float" and attr(total_decimal, "value") == "27.09"


def test_ods_formatting_details(temp_dir):
    import zipfile

    storage = StorageManager(temp_dir)
    storage.save_all([_task("A fairly long task name for width", code="X1")],
                     [_task("E", date_ended="2024-02-01", is_done=True)])
    with zipfile.ZipFile(storage.ods_path) as z:
        content = z.read("content.xml").decode()
        settings = z.read("settings.xml").decode()
    assert 'number:truncate-on-overflow="false"' in content          # [HH] durations beyond 24h
    assert "table:table-column" in content and 'style:column-width="' in content
    assert 'config:name="VerticalSplitMode"' in settings             # frozen header row
    assert "#808080" in content                                      # ended rows greyed out


def test_duration_value():
    from tasktimer.storage.ods_store import duration_value

    assert duration_value("00:00:05") == "PT00H00M05S"
    assert duration_value("123:04:05") == "PT123H04M05S"
    assert duration_value("1:2") is None
    assert duration_value("") is None


@pytest.mark.parametrize("hhmmss, decimal", [
    ("06:16:00", "6.27"),      # the example: 6 h 16 min
    ("00:00:00", "0.00"),
    ("01:30:00", "1.50"),
    ("00:07:30", "0.13"),      # 0.125 rounds up
    ("27:05:09", "27.09"),
    ("", ""),
])
def test_decimal_hours(hhmmss, decimal):
    from tasktimer.storage.layout import decimal_hours

    assert decimal_hours(hhmmss) == decimal


def test_csv_keeps_the_plain_layout(temp_dir):
    import csv

    storage = StorageManager(temp_dir)
    storage.save_all([_task("A", ["06:16:00"], "06:16:00")], [])
    with open(storage.csv_path, encoding="utf-8") as f:
        header = next(csv.reader(f))
    assert "Total Time (decimal)" not in header and header[5] == "Status"
