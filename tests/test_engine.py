"""Engine tests with an injected fake clock (no sleeping)."""

import pytest

from tasktimer import Stopwatch, StorageManager, TaskTimerEngine


@pytest.fixture
def engine(temp_dir, clock):
    return TaskTimerEngine(StorageManager(temp_dir), stopwatch=Stopwatch(clock))


def test_first_task_is_selected_automatically(engine):
    t1 = engine.add_task("One")["task_id"]
    engine.add_task("Two")
    assert engine.active_task_id == t1


def test_empty_task_name_rejected(engine):
    res = engine.add_task("   ")
    assert res == {"success": False, "error": "Task name cannot be empty."}
    assert engine.tasks == {}


def test_record_adds_session_and_total(engine, clock):
    t1 = engine.add_task("Task")["task_id"]
    engine.start_task(t1)
    clock.advance(65)
    state = engine.record_task()["state"]

    task = state["active_tasks"][0]
    assert task["sessions"] == ["00:01:05"]
    assert task["total_formatted"] == "00:01:05"
    assert task["status"] == "idle"
    assert not state["is_running"] and not state["is_paused"]


def test_paused_time_is_not_counted(engine, clock):
    engine.add_task("Task")
    engine.start_task()
    clock.advance(10)
    engine.pause_task()
    clock.advance(1000)
    engine.start_task()  # resume
    clock.advance(5)
    engine.record_task()
    assert engine.get_state()["active_tasks"][0]["sessions"] == ["00:00:15"]


def test_zero_length_record_adds_no_session(engine):
    engine.add_task("Task")
    engine.record_task()
    assert engine.get_state()["active_tasks"][0]["sessions"] == []


def test_live_state_includes_running_session(engine, clock):
    engine.add_task("Task")
    engine.start_task()
    clock.advance(42)
    state = engine.get_state()
    assert state["session_formatted"] == "00:00:42"
    assert state["active_task"]["total_formatted"] == "00:00:42"
    assert state["active_tasks"][0]["status"] == "running"


def test_switch_records_previous_task(engine, clock):
    t1 = engine.add_task("One")["task_id"]
    t2 = engine.add_task("Two")["task_id"]
    engine.start_task(t1)
    clock.advance(30)
    engine.switch_task(t2)

    assert engine.tasks[t1]["sessions"] == ["00:00:30"]
    assert engine.tasks[t1]["status"] == "idle"
    assert engine.tasks[t2]["status"] == "running"
    assert engine.get_current_live_session_seconds() == 0


def test_start_other_task_switches(engine, clock):
    t1 = engine.add_task("One")["task_id"]
    t2 = engine.add_task("Two")["task_id"]
    engine.start_task(t1)
    clock.advance(3)
    engine.start_task(t2)
    assert engine.active_task_id == t2
    assert engine.tasks[t1]["sessions"] == ["00:00:03"]


def test_mark_done_records_pending_time_and_selects_next(engine, clock):
    t1 = engine.add_task("One")["task_id"]
    t2 = engine.add_task("Two")["task_id"]
    engine.start_task(t1)
    clock.advance(20)
    state = engine.mark_done()["state"]

    assert state["active_task_id"] == t2
    assert not state["is_running"]
    ended = state["ended_tasks"][0]
    assert ended["name"] == "One" and ended["status"] == "done"
    assert ended["sessions"] == ["00:00:20"]


def test_marking_other_task_done_keeps_current_timer(engine, clock):
    t1 = engine.add_task("One")["task_id"]
    t2 = engine.add_task("Two")["task_id"]
    engine.start_task(t1)
    clock.advance(5)
    engine.mark_done(t2)
    assert engine.active_task_id == t1
    assert engine.is_running
    assert engine.get_current_live_session_seconds() == 5


@pytest.mark.parametrize(
    "action, error",
    [
        (lambda e: e.start_task(), "No valid active task to start."),
        (lambda e: e.pause_task(), "No active task selected."),
        (lambda e: e.record_task(), "No active task to record."),
        (lambda e: e.switch_task("missing"), "Target task does not exist."),
        (lambda e: e.mark_done(), "Task not found."),
    ],
)
def test_actions_without_tasks_fail_gracefully(engine, action, error):
    assert action(engine) == {"success": False, "error": error}


def test_state_survives_reload(engine, temp_dir, clock):
    engine.add_task("Keep")
    engine.start_task()
    clock.advance(3661)
    engine.record_task()

    reloaded = TaskTimerEngine(StorageManager(temp_dir)).get_state()
    task = reloaded["active_tasks"][0]
    assert task["name"] == "Keep"
    assert task["total_seconds"] == 3661
    assert task["sessions"] == ["01:01:01"]


# ----------------------------------------------------------- names and codes


def test_add_task_with_code(engine):
    res = engine.add_task("Report", " 00417 ")
    assert res["success"]
    assert res["state"]["active_tasks"][0]["code"] == "00417"
    assert res["state"]["active_task"]["code"] == "00417"


@pytest.mark.parametrize("code", ["AB-12", "A 1", "12.5", "ção", "x" * 33])
def test_invalid_codes_rejected(engine, code):
    res = engine.add_task("Task", code)
    assert res["success"] is False and "code" in res["error"].lower()
    assert engine.tasks == {}


def test_update_name_and_code(engine, temp_dir):
    tid = engine.add_task("Old name", "A1")["task_id"]
    res = engine.update_task(tid, name="  New name ", code="B2")
    assert res["success"]
    task = res["state"]["active_tasks"][0]
    assert (task["name"], task["code"]) == ("New name", "B2")

    reloaded = TaskTimerEngine(StorageManager(temp_dir)).get_state()["active_tasks"][0]
    assert (reloaded["name"], reloaded["code"]) == ("New name", "B2")


def test_update_only_one_field(engine):
    tid = engine.add_task("Name", "C3")["task_id"]
    engine.update_task(tid, code="")          # remove the code
    engine.update_task(tid, name="Renamed")   # code stays empty
    assert (engine.tasks[tid]["name"], engine.tasks[tid]["code"]) == ("Renamed", "")


def test_update_rejects_bad_values_and_keeps_old(engine):
    tid = engine.add_task("Name", "C3")["task_id"]
    assert not engine.update_task(tid, name="   ")["success"]
    assert not engine.update_task(tid, code="no spaces")["success"]
    assert (engine.tasks[tid]["name"], engine.tasks[tid]["code"]) == ("Name", "C3")
    assert engine.update_task("missing", name="x") == {"success": False, "error": "Task not found."}


def test_update_ended_task(engine, clock):
    tid = engine.add_task("Finished")["task_id"]
    engine.mark_done(tid)
    res = engine.update_task(tid, name="Finished (renamed)", code="99")
    ended = res["state"]["ended_tasks"][0]
    assert (ended["name"], ended["code"]) == ("Finished (renamed)", "99")


def test_editing_running_task_keeps_timer(engine, clock):
    tid = engine.add_task("Running")["task_id"]
    engine.start_task(tid)
    clock.advance(30)
    engine.update_task(tid, name="Still running")
    assert engine.is_running and engine.get_current_live_session_seconds() == 30


# ------------------------------------------------------------- do not disturb


def test_do_not_disturb_is_saved(engine, temp_dir):
    assert engine.get_state()["do_not_disturb"] is False
    assert engine.set_do_not_disturb(True)["state"]["do_not_disturb"] is True
    assert TaskTimerEngine(StorageManager(temp_dir)).get_state()["do_not_disturb"] is True


def test_session_id_changes_per_session(engine, clock):
    engine.add_task("Task")
    engine.start_task()
    first = engine.get_state()["session_id"]
    engine.pause_task()
    engine.start_task()  # resume: same session
    assert engine.get_state()["session_id"] == first
    engine.record_task()
    engine.start_task()
    assert engine.get_state()["session_id"] == first + 1


# ------------------------------------------------------------------- pay


def test_pay_defaults_follow_the_last_setting(engine):
    assert engine.get_state()["pay_defaults"] == {"flat": 0.0, "hourly": 0.0, "limit": None}
    first = engine.add_task("First", pay={"flat": "50", "hourly": "20", "limit": "10"})["task_id"]
    assert engine.tasks[first]["pay"] == {"flat": 50.0, "hourly": 20.0, "limit": 10.0}

    second = engine.add_task("Second")["task_id"]              # no pay given: uses the last one
    assert engine.tasks[second]["pay"] == {"flat": 50.0, "hourly": 20.0, "limit": 10.0}

    engine.update_task(second, pay={"flat": "60", "hourly": "25", "limit": ""})   # "said otherwise"
    third = engine.add_task("Third")["task_id"]
    assert engine.tasks[third]["pay"] == {"flat": 60.0, "hourly": 25.0, "limit": None}
    assert engine.tasks[first]["pay"]["flat"] == 50.0          # other tasks unchanged


def test_pay_defaults_survive_restart(engine, temp_dir):
    engine.add_task("T", pay={"flat": "5", "hourly": "1", "limit": ""})
    assert TaskTimerEngine(StorageManager(temp_dir)).get_state()["pay_defaults"]["flat"] == 5.0


def test_invalid_pay_rejected(engine):
    res = engine.add_task("T", pay={"flat": "-3"})
    assert res["success"] is False and "Flat rate" in res["error"]
    assert engine.tasks == {}


def test_sessions_are_dated(engine, clock):
    from datetime import datetime

    clock.now = datetime(2026, 11, 12, 9, 0, 0).timestamp()
    engine.add_task("T")
    engine.start_task()
    clock.advance(1800)
    engine.pause_task()
    clock.advance(600)                                         # paused: not counted
    engine.start_task()
    clock.advance(1800)
    engine.record_task()
    entry = next(iter(engine.tasks.values()))["log"][0]
    assert entry == {"date": "2026-11-12", "start": "09:00:00", "end": "10:10:00", "seconds": 3600.0,
                     "imported": False}


def test_graph_data_includes_running_session(engine, clock):
    from datetime import datetime

    clock.now = datetime(2026, 11, 12, 9, 0, 0).timestamp()
    engine.add_task("T", pay={"flat": "50", "hourly": "20", "limit": ""})
    engine.start_task()
    clock.advance(2 * 3600)
    data = engine.get_graph_data("day")
    assert data["success"] and data["labels"][-1] == "2026-11-12"
    assert data["series"][0]["hours"][-1] == 2.0 and data["series"][0]["payment"][-1] == 70.0
    assert engine.get_graph_data("year")["success"] is False


def test_ended_tasks_in_state_have_no_log(engine, clock):
    tid = engine.add_task("T")["task_id"]
    engine.start_task()
    clock.advance(60)
    engine.mark_done(tid)
    ended = engine.get_state()["ended_tasks"][0]
    assert "log" not in ended and ended["pay"] == {"flat": 0.0, "hourly": 0.0, "limit": None}


# ------------------------------------------------------- save when closing


def test_record_active_session(engine, clock):
    assert engine.record_active_session() is None              # nothing running
    engine.add_task("Report")
    engine.start_task()
    clock.advance(90)
    assert engine.record_active_session() == "00:01:30 on \u201cReport\u201d"
    assert not engine.is_running
    assert next(iter(engine.tasks.values()))["sessions"] == ["00:01:30"]
    assert engine.record_active_session() is None              # only once


def test_record_active_session_when_paused(engine, clock):
    engine.add_task("Report")
    engine.start_task()
    clock.advance(30)
    engine.pause_task()
    assert engine.record_active_session() == "00:00:30 on \u201cReport\u201d"
