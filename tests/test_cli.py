"""Tests for the command-line entry point (main.py / tasktimer.cli)."""

import os
import subprocess
import sys

import pytest

import tasktimer.gui
from tasktimer import cli, instance

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def launches(monkeypatch):
    calls = []
    monkeypatch.setattr(tasktimer.gui, "launch", lambda **kw: calls.append(kw))
    monkeypatch.setattr(instance, "install_stop_handler", lambda **kw: None)
    return calls


def test_main_py_cli_mode(temp_dir):
    # Run from another working directory to make sure main.py finds its package.
    result = subprocess.run(
        [sys.executable, os.path.join(PROJECT_ROOT, "main.py"), "--cli", "--data-dir", temp_dir],
        cwd=temp_dir, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert f"Storage initialized at: {os.path.abspath(temp_dir)}" in result.stdout
    assert "Active tasks: 0" in result.stdout
    assert "Ended tasks: 0" in result.stdout
    assert os.path.exists(os.path.join(temp_dir, "task_records.csv"))
    assert os.path.exists(os.path.join(temp_dir, "task_records.ods"))


def test_cli_flag_exits_without_gui(launches, temp_dir, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--cli", "--data-dir", temp_dir])
    assert exc.value.code == 0
    assert launches == []
    assert "Active tasks: 0" in capsys.readouterr().out


def test_default_launches_gui_in_auto_mode(launches, temp_dir):
    cli.main(["--data-dir", temp_dir, "--debug"])
    kw = launches[0]
    assert {k: kw[k] for k in ("data_dir", "ui", "debug", "port", "open_browser")} == {
        "data_dir": os.path.abspath(temp_dir), "ui": "auto", "debug": True, "port": 0, "open_browser": True}


def test_browser_options_are_passed(launches, temp_dir):
    cli.main(["--data-dir", temp_dir, "--ui", "browser", "--port", "8123", "--no-browser"])
    kw = launches[0]
    assert (kw["ui"], kw["port"], kw["open_browser"]) == ("browser", 8123, False)


def test_invalid_ui_mode_rejected(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--ui", "tv"])
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_running_app_holds_the_lock_and_reports_its_mode(monkeypatch, temp_dir):
    seen = {}

    def fake_launch(**kw):
        kw["on_status"]("browser", "http://127.0.0.1:9/")
        seen["during"] = instance.running_instance(temp_dir)

    monkeypatch.setattr(tasktimer.gui, "launch", fake_launch)
    monkeypatch.setattr(instance, "install_stop_handler", lambda **kw: None)
    cli.main(["--data-dir", temp_dir])
    assert seen["during"]["mode"] == "browser" and seen["during"]["pid"] == os.getpid()
    assert instance.running_instance(temp_dir) is None  # released afterwards


def test_second_start_reopens_browser(launches, monkeypatch, temp_dir, capsys):
    lock = instance.InstanceLock(temp_dir)
    assert lock.acquire()
    lock.update(mode="browser", url="http://127.0.0.1:9/")
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    try:
        with pytest.raises(SystemExit) as exc:
            cli.main(["--data-dir", temp_dir])
    finally:
        lock.release()
    assert exc.value.code == 0
    assert launches == []
    assert opened == ["http://127.0.0.1:9/"]
    assert "already running" in capsys.readouterr().out


def test_status_and_stop_when_not_running(temp_dir, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--data-dir", temp_dir, "--status"])
    assert exc.value.code == 1
    with pytest.raises(SystemExit):
        cli.main(["--data-dir", temp_dir, "--stop"])
    out = capsys.readouterr().out
    assert "is not running" in out


def test_detach_spawns_background_process(monkeypatch, temp_dir, capsys):
    spawned = {}

    class FakeProc:
        pid = 4242

    def fake_spawn(argv, data_dir):
        spawned["argv"] = argv
        return FakeProc()

    monkeypatch.setattr(instance, "spawn_detached", fake_spawn)
    monkeypatch.setattr(instance, "wait_until_started",
                        lambda proc, data_dir: ("running", {"url": "http://127.0.0.1:9/"}))
    with pytest.raises(SystemExit) as exc:
        cli.main(["--data-dir", temp_dir, "--detach", "--ui", "browser", "--no-browser"])
    assert exc.value.code == 0
    argv = spawned["argv"]
    assert "--detached-child" in argv and "--detach" not in argv
    assert argv[argv.index("--data-dir") + 1] == os.path.abspath(temp_dir)
    assert "--no-browser" in argv and argv[argv.index("--ui") + 1] == "browser"
    out = capsys.readouterr().out
    assert "in the background at http://127.0.0.1:9/ (pid 4242)" in out and "close this terminal" in out


def test_foreground_overrides_detach(launches, monkeypatch, temp_dir):
    monkeypatch.setattr(instance, "spawn_detached", lambda *a: pytest.fail("must not detach"))
    cli.main(["--data-dir", temp_dir, "--detach", "--foreground"])
    assert len(launches) == 1


def test_detached_start_that_fails_shows_log(monkeypatch, temp_dir, capsys):
    with open(instance.log_path(temp_dir), "w") as f:
        f.write("Traceback ...\nSomeError: broken\n")
    monkeypatch.setattr(instance, "spawn_detached", lambda argv, data_dir: object())
    monkeypatch.setattr(instance, "wait_until_started", lambda proc, data_dir: ("exited", {}))
    with pytest.raises(SystemExit) as exc:
        cli.main(["--data-dir", temp_dir, "--detach"])
    assert exc.value.code == 1
    assert "SomeError: broken" in capsys.readouterr().out


def test_test_notification_flag(monkeypatch, capsys):
    from tasktimer import notifications

    monkeypatch.setattr(notifications, "available_methods", lambda: [("fake", None)])
    monkeypatch.setattr(notifications, "send_notification", lambda title, body: (True, "fake"))
    with pytest.raises(SystemExit) as exc:
        cli.main(["--test-notification"])
    assert exc.value.code == 0
    assert "Sent via fake." in capsys.readouterr().out


def test_main_module_keeps_public_names():
    import main

    for name in ("StorageManager", "TaskTimerEngine", "TaskTimerAPI", "format_seconds", "parse_hhmmss", "main", "run_gui"):
        assert hasattr(main, name), name


def test_data_goes_to_data_subfolder_by_default(launches):
    from tasktimer import paths

    cli.main([])
    assert launches[0]["data_dir"] == str(paths.DEFAULT_DATA_DIR)


def test_old_files_next_to_the_code_are_moved(launches, capsys):
    from tasktimer import paths

    os.makedirs(paths.PROJECT_ROOT, exist_ok=True)
    for name in ("task_records.csv", "task_records.ods", "task_timer_settings.json"):
        with open(os.path.join(paths.PROJECT_ROOT, name), "w") as f:
            f.write(name)
    cli.main([])
    for name in ("task_records.csv", "task_records.ods", "task_timer_settings.json"):
        assert not os.path.exists(os.path.join(paths.PROJECT_ROOT, name))
        with open(os.path.join(paths.DEFAULT_DATA_DIR, name)) as f:
            assert f.read() == name
    assert "Moved task_records.csv" in capsys.readouterr().out


def test_existing_files_in_data_folder_are_not_overwritten(launches, capsys):
    from tasktimer import paths

    os.makedirs(paths.DEFAULT_DATA_DIR, exist_ok=True)
    with open(os.path.join(paths.PROJECT_ROOT, "task_records.csv"), "w") as f:
        f.write("old")
    with open(os.path.join(paths.DEFAULT_DATA_DIR, "task_records.csv"), "w") as f:
        f.write("new")
    cli.main([])
    with open(os.path.join(paths.DEFAULT_DATA_DIR, "task_records.csv")) as f:
        assert f.read() == "new"
    assert "were not moved" in capsys.readouterr().out


def test_explicit_data_dir_does_not_migrate(launches, temp_dir):
    from tasktimer import paths

    os.makedirs(paths.PROJECT_ROOT, exist_ok=True)
    with open(os.path.join(paths.PROJECT_ROOT, "task_records.csv"), "w") as f:
        f.write("old")
    cli.main(["--data-dir", temp_dir])
    assert os.path.exists(os.path.join(paths.PROJECT_ROOT, "task_records.csv"))


def test_first_detached_start_without_data_folder(monkeypatch, capsys):
    """Regression: FileNotFoundError for data/task_timer.log on a fresh install."""
    from tasktimer import paths

    assert not os.path.exists(paths.DEFAULT_DATA_DIR)
    spawned = []
    real_spawn = instance.spawn_detached

    def spawn(argv, data_dir):
        spawned.append(data_dir)
        return real_spawn([sys.executable, "-c", "pass"], data_dir)   # real log file handling

    monkeypatch.setattr(instance, "spawn_detached", spawn)
    monkeypatch.setattr(instance, "wait_until_started", lambda proc, data_dir: ("running", {}))
    with pytest.raises(SystemExit) as exc:
        cli.main(["--detach"])
    assert exc.value.code == 0
    assert spawned == [str(paths.DEFAULT_DATA_DIR)]
    assert os.path.exists(instance.log_path(str(paths.DEFAULT_DATA_DIR)))


@pytest.mark.parametrize("command", [["--status"], ["--stop"], ["--cli"]])
def test_commands_work_before_the_data_folder_exists(command, capsys):
    from tasktimer import paths

    with pytest.raises(SystemExit):
        cli.main(command)
    assert os.path.isdir(paths.DEFAULT_DATA_DIR)


@pytest.mark.parametrize("argv, expected", [
    ([], "./run.sh --stop"),
    (["--demo"], "./run.sh --demo --stop"),
    (["--data-dir", "/tmp/my data"], "./run.sh --data-dir '/tmp/my data' --stop"),
])
def test_stop_hint_names_the_same_data_folder(argv, expected):
    args = cli.build_parser().parse_args(argv)
    if args.demo:
        args.data_dir = "/somewhere/demo_data"      # as main() sets it
    assert cli.run_command(args, "--stop") == expected
