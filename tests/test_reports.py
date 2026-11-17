"""Graph data: periods and aggregation."""

from datetime import date

import pytest

from tasktimer.reports import build_graph_data, period_key, period_labels

H = 3600


def test_period_keys():
    d = date(2026, 11, 12)
    assert period_key(d, "day") == "2026-11-12"
    assert period_key(d, "week") == "2026-W46"
    assert period_key(d, "month") == "2026-11"
    assert period_key(date(2027, 1, 1), "week") == "2026-W53"  # ISO week belongs to 2026


def test_period_labels_end_with_today():
    assert period_labels("day", date(2026, 3, 2), 3) == ["2026-02-28", "2026-03-01", "2026-03-02"]
    assert period_labels("month", date(2026, 2, 10), 3) == ["2025-12", "2026-01", "2026-02"]
    assert period_labels("week", date(2026, 11, 12), 2) == ["2026-W45", "2026-W46"]
    assert len(period_labels("day", date(2026, 1, 1))) == 14


def task(name, log, pay=None, code="", done=False, task_id=None):
    return {"id": task_id, "name": name, "code": code, "is_done": done, "date_started": "2026-11-01",
            "pay": pay or {"flat": 0, "hourly": 0, "limit": None}, "log": log}


def entry(day, hours, start="09:00:00", imported=False):
    return {"date": day, "start": start, "end": "", "seconds": hours * H, "imported": imported}


def test_hours_and_payment_by_day():
    t = task("Report", [entry("2026-11-10", 2), entry("2026-11-12", 1.5)],
             pay={"flat": 50, "hourly": 20, "limit": None}, code="A1")
    data = build_graph_data([t], "day", today=date(2026, 11, 12))
    i10, i12 = data["labels"].index("2026-11-10"), data["labels"].index("2026-11-12")
    s = data["series"][0]
    assert s["label"] == "[A1] Report"
    assert s["hours"][i10] == 2 and s["hours"][i12] == 1.5
    assert s["payment"][i10] == 70.0 and s["payment"][i12] == 30.0   # flat + 1 h, then 1.5 h
    assert data["shown_totals"] == {"hours": 3.5, "payment": 100.0}
    assert data["default_totals"] == {"hours": 3.5, "payment": 100.0}    # both days are in the last week
    assert data["tasks"][0]["payment"] == 100.0 and data["tasks"][0]["pay_text"] == "50 first hour + 20/h"


def test_old_sessions_count_in_all_time_but_not_in_range():
    t = task("Old", [entry("2025-01-01", 3), entry("2026-11-12", 1)], pay={"flat": 0, "hourly": 10, "limit": None})
    data = build_graph_data([t], "week", today=date(2026, 11, 12))
    assert data["shown_totals"]["hours"] == 1
    assert data["all_time"] == {"hours": 4, "payment": 30.0}


def test_week_and_month_grouping():
    t = task("T", [entry("2026-11-09", 1), entry("2026-11-15", 2), entry("2026-10-31", 4)])
    weeks = build_graph_data([t], "week", today=date(2026, 11, 15))
    assert weeks["series"][0]["hours"][-1] == 3     # Mon 9th .. Sun 15th
    months = build_graph_data([t], "month", today=date(2026, 11, 15))
    assert months["series"][0]["hours"][-2:] == [4, 3]


def test_live_session_is_included():
    t = task("Live", [entry("2026-11-12", 1)], pay={"flat": 0, "hourly": 10, "limit": None})
    live = {"task": t, "entry": entry("2026-11-12", 0.5, start="14:00:00")}
    data = build_graph_data([t], "day", today=date(2026, 11, 12), live=live)
    assert data["series"][0]["hours"][-1] == 1.5
    assert data["tasks"][0]["payment"] == 5.0
    assert len(t["log"]) == 1                          # live entry not stored


def test_many_tasks_grouped_as_other():
    tasks = [task(f"T{i}", [entry("2026-11-12", i + 1)]) for i in range(10)]
    data = build_graph_data(tasks, "day", today=date(2026, 11, 12))
    assert len(data["series"]) == 9
    assert data["series"][0]["label"] == "T9"          # most hours first
    assert data["series"][-1]["label"] == "Other tasks (2)"
    assert data["series"][-1]["hours"][-1] == 1 + 2


def test_invalid_period():
    with pytest.raises(ValueError):
        build_graph_data([], "year")


def test_task_colours_do_not_depend_on_the_period():
    a = task("A", [entry("2026-10-01", 10), entry("2026-11-12", 1)])   # most hours overall
    b = task("B", [entry("2026-11-12", 3)])
    day = build_graph_data([a, b], "day", today=date(2026, 11, 12))
    month = build_graph_data([a, b], "month", today=date(2026, 11, 12))
    colours = lambda data: {s["label"]: s["color"] for s in data["series"]}
    assert colours(day) == colours(month) == {"A": 0, "B": 1}
    assert day["series"][0]["label"] == "B"            # order still follows hours in range



@pytest.mark.parametrize("period, shown, counted", [("day", 14, 7), ("week", 12, 4), ("month", 12, 12)])
def test_default_selection_is_the_most_recent_periods(period, shown, counted):
    data = build_graph_data([], period, today=date(2026, 11, 12))
    assert len(data["labels"]) == shown
    assert data["default_selected"] == data["labels"][-counted:]


def test_default_totals_count_only_the_last_week_of_the_day_view():
    t = task("T", [entry("2026-11-01", 2), entry("2026-11-10", 3)], pay={"flat": 0, "hourly": 10, "limit": None})
    data = build_graph_data([t], "day", today=date(2026, 11, 12))
    assert data["default_selected"][0] == "2026-11-06"                 # Nov 6 .. Nov 12
    assert data["shown_totals"] == {"hours": 5, "payment": 40.0}       # 14 days: both sessions
    assert data["default_totals"] == {"hours": 3, "payment": 30.0}     # last 7 days: Nov 10 only
    assert data["all_time"]["payment"] == 40.0
