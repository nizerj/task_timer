"""The sample data (samples/) and --demo."""

import filecmp
import os
import shutil
import subprocess
import sys
from datetime import date, datetime

import pytest

from tasktimer import StorageManager, TaskTimerEngine
from tasktimer import demo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")


def load(folder):
    storage = StorageManager(folder)
    active, ended = storage.load_all()
    orphans = storage.load_graph_data(active + ended)
    return active, ended, orphans


def test_samples_are_up_to_date(tmp_path):
    """samples/ must be exactly what scripts/make_sample_data.py writes today."""
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "make_sample_data.py"), str(tmp_path)],
                   check=True, capture_output=True)
    for name in ("task_records.csv", "graph_data.csv"):
        assert filecmp.cmp(os.path.join(SAMPLES, name), tmp_path / name, shallow=False), \
            f"samples/{name} is outdated: run python3 scripts/make_sample_data.py"


def test_samples_load_and_match_each_other(tmp_path):
    for name in demo.SAMPLE_FILES:
        shutil.copy(os.path.join(SAMPLES, name), tmp_path)
    active, ended, orphans = load(str(tmp_path))
    assert orphans == []                                            # every graph row found its task
    assert len(active) == 4 and len(ended) == 2
    for task in active + ended:
        assert len(task["log"]) == len(task["sessions"])            # one dated entry per session
        assert not any(e["imported"] for e in task["log"])
        assert abs(sum(e["seconds"] for e in task["log"]) - task["total_seconds"]) < 1
    codes = {t["name"]: t["code"] for t in active + ended}
    assert codes["Client onboarding - Acme"] == "00417"             # leading zeros kept
    assert codes["Emails and admin"] == ""


def test_samples_payments(tmp_path):
    for name in demo.SAMPLE_FILES:
        shutil.copy(os.path.join(SAMPLES, name), tmp_path)
    engine = TaskTimerEngine(StorageManager(str(tmp_path)))
    tasks = {t["name"]: t for t in engine.get_graph_data("month")["tasks"]}
    api = tasks["API integration"]
    assert api["hours"] > 12 and api["payable_hours"] == 12 and api["payment"] == 100 + 55 * 11
    assert tasks["Training workshop"]["payment"] == 150               # fixed fee
    assert tasks["Emails and admin"]["payment"] == 0                  # unpaid


def test_prepare_demo_moves_dates_to_this_week(tmp_path):
    today = date(2027, 3, 10)                                         # a Wednesday, months later
    dest = tmp_path / "demo"
    moved = demo.prepare_demo(str(dest), samples=SAMPLES, today=today)
    assert moved % 7 == 0 and moved > 0
    active, ended, orphans = load(str(dest))
    assert orphans == []
    days = [datetime.strptime(e["date"], "%Y-%m-%d").date() for t in active + ended for e in t["log"]]
    assert max(days) <= today and (today - max(days)).days < 7       # ends within the last week
    assert all(d.weekday() < 5 for d in days)                         # weekdays stay weekdays
    # the samples themselves are untouched
    with open(os.path.join(SAMPLES, "task_records.csv"), encoding="utf-8") as f:
        assert "2026-10-05" in f.read()


def test_prepare_demo_resets_previous_changes(tmp_path):
    dest = tmp_path / "demo"
    demo.prepare_demo(str(dest), samples=SAMPLES, today=date(2026, 11, 13))
    engine = TaskTimerEngine(StorageManager(str(dest)))
    engine.add_task("Added while testing")
    demo.prepare_demo(str(dest), samples=SAMPLES, today=date(2026, 11, 13))
    active, _, _ = load(str(dest))
    assert "Added while testing" not in [t["name"] for t in active]


def test_demo_flag_uses_demo_folder(monkeypatch, tmp_path, capsys):
    import tasktimer.gui
    from tasktimer import cli, instance, paths

    demo_dir = tmp_path / "demo_data"
    monkeypatch.setattr(demo, "DEMO_DIR", demo_dir)
    launches = []
    monkeypatch.setattr(tasktimer.gui, "launch", lambda **kw: launches.append(kw))
    monkeypatch.setattr(instance, "install_stop_handler", lambda **kw: None)
    cli.main(["--demo"])
    assert launches[0]["data_dir"] == str(demo_dir)
    assert os.path.exists(demo_dir / "graph_data.csv") and os.path.exists(demo_dir / "task_records.ods")
    assert not os.path.exists(paths.DEFAULT_DATA_DIR / "task_records.csv")   # real data untouched
    assert "Demo: sample data copied" in capsys.readouterr().out
