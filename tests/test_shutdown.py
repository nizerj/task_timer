"""Saving the running session when the app is closed or stopped."""

import os
import signal
import subprocess
import sys
import textwrap

import pytest

from tasktimer import Stopwatch, StorageManager, TaskTimerAPI, TaskTimerEngine
from tasktimer.gui import browser, window

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_termination_callback_runs_while_main_thread_is_blocked(signum):
    """The main thread waits in a blocking call (like a GUI event loop); the
    callback still runs, from the helper thread."""
    script = textwrap.dedent(f"""
        import os, select, sys
        sys.path.insert(0, {ROOT!r})
        from tasktimer.shutdown import call_on_termination
        def saved(signum):
            print("saved on signal", signum, flush=True)
            os._exit(0)
        assert call_on_termination(saved)
        print("waiting", flush=True)
        select.select([], [], [])          # blocks forever
    """)
    proc = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "waiting"
    proc.send_signal(signum)
    assert proc.stdout.readline().strip() == f"saved on signal {int(signum)}"
    assert proc.wait(10) == 0


def _api(temp_dir, clock):
    api = TaskTimerAPI(TaskTimerEngine(StorageManager(temp_dir), stopwatch=Stopwatch(clock)))
    api.add_task("Writing")
    api.start_task()
    clock.advance(125)
    return api


class ClosingWebview:
    """Fake pywebview: the user closes the window right away."""

    def create_window(self, **kw):
        return object()

    def start(self, *args, **kw):
        pass


def test_closing_the_window_saves_the_session(monkeypatch, temp_dir, clock, capsys):
    monkeypatch.setattr(window, "webview", ClosingWebview())
    api = _api(temp_dir, clock)
    window.open_window(api)
    with open(api.engine.storage.csv_path, encoding="utf-8") as f:
        assert "Writing,,%s,,00:02:05,ACTIVE,00:02:05" % api.get_state()["active_tasks"][0]["date_started"] in f.read()
    assert "Saved the running session: 00:02:05" in capsys.readouterr().out


def test_stop_signal_in_window_mode_saves_then_closes(monkeypatch, temp_dir, clock):
    from tasktimer import shutdown

    handlers = []
    monkeypatch.setattr(shutdown, "call_on_termination", lambda cb: handlers.append(cb) or True)
    destroyed = []

    class Win:
        def destroy(self):
            destroyed.append(True)

    class StoppedWebview(ClosingWebview):
        def create_window(self, **kw):
            return Win()

        def start(self, *args, **kw):
            handlers[0](signal.SIGTERM)    # --stop arrives while the window is open

    monkeypatch.setattr(window, "webview", StoppedWebview())
    api = _api(temp_dir, clock)
    window.open_window(api)
    assert destroyed == [True]
    assert api.engine.tasks[api.engine.active_task_id]["sessions"] == ["00:02:05"]


def test_stopping_browser_mode_saves_the_session(monkeypatch, temp_dir, clock, capsys):
    def interrupted(self):
        raise KeyboardInterrupt

    monkeypatch.setattr(browser.BrowserServer, "serve_forever", interrupted)
    api = _api(temp_dir, clock)
    browser.run_browser(api, open_browser=False)
    assert api.engine.tasks[api.engine.active_task_id]["sessions"] == ["00:02:05"]
    assert "Saved the running session" in capsys.readouterr().out


@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
def test_launcher_gives_the_window_process_time_to_save(monkeypatch):
    """Ctrl+C / --stop in the launcher: the child gets SIGTERM and may finish saving."""
    from tasktimer.gui import launcher
    from tasktimer.gui.window_child import READY_LINE

    script = textwrap.dedent(f"""
        import signal, sys, time
        def on_term(*a):
            time.sleep(0.5)                        # "saving"
            print("child saved", flush=True)
            sys.exit(0)
        signal.signal(signal.SIGTERM, on_term)
        print("{READY_LINE}", flush=True)
        time.sleep(30)
    """)

    def interrupt_soon():
        import threading
        import _thread

        threading.Timer(0.5, _thread.interrupt_main).start()

    interrupt_soon()
    ok, _ = launcher.run_window_process({}, cmd=[sys.executable, "-c", script])
    assert ok
