"""Hourly reminders and the system notification senders."""

import os
import stat
import sys

import pytest

from tasktimer import Stopwatch, StorageManager, TaskTimerAPI, TaskTimerEngine
from tasktimer.notifications import HourlyReminder, ReminderService, senders


def state(seconds, session=1, running=True, code="", name="Report", dnd=False, interval=60):
    return {"is_running": running, "session_seconds": seconds, "session_id": session,
            "do_not_disturb": dnd, "reminder_interval_minutes": interval,
            "active_task": {"name": name, "code": code, "total_formatted": "05:00:00"}}


# --------------------------------------------------------------- reminder


def test_nothing_before_an_hour():
    r = HourlyReminder()
    assert r.check(state(0)) is None
    assert r.check(state(3599)) is None


def test_once_per_hour():
    r = HourlyReminder()
    title, body = r.check(state(3600, code="A1"))
    assert title == "1 hour done"
    assert "[A1] Report" in body and "1 hour" in body and "05:00:00" in body
    assert r.check(state(3700)) is None          # same hour: not again
    title, _ = r.check(state(7205))
    assert title == "2 hours done"


def test_missed_checks_report_current_hour_once():
    r = HourlyReminder()
    assert r.check(state(3 * 3600 + 5))[0] == "3 hours done"
    assert r.check(state(3 * 3600 + 10)) is None


def test_paused_or_stopped_sessions_do_not_notify():
    r = HourlyReminder()
    assert r.check(state(5000, running=False)) is None


def test_new_session_starts_counting_again():
    r = HourlyReminder()
    assert r.check(state(3600, session=1))
    assert r.check(state(3600, session=2))       # a new session's first hour


def test_custom_interval():
    r = HourlyReminder()
    assert r.check(state(30 * 60, interval=30))[0] == "30 minutes done"
    assert r.check(state(60 * 60, interval=30))[0] == "1 hour done"
    assert HourlyReminder().check(state(3600, interval="bad"))[0] == "1 hour done"


# ---------------------------------------------------------------- service


def test_service_sends_and_respects_do_not_disturb():
    sent = []
    current = {"s": state(3600)}
    svc = ReminderService(lambda: current["s"], notify=lambda t, b: sent.append(t) or (True, "fake"), log=lambda m: None)
    assert svc.check_now() == "sent"
    assert sent == ["1 hour done"]

    current["s"] = state(7200, dnd=True)
    assert svc.check_now() == "suppressed"
    current["s"] = state(7300, dnd=False)          # turning DND off doesn't replay it
    assert svc.check_now() is None
    assert sent == ["1 hour done"]


def test_service_reports_failures():
    logs = []
    svc = ReminderService(lambda: state(3600), notify=lambda t, b: (False, "no daemon"), log=logs.append)
    assert svc.check_now() == "failed"
    assert "no daemon" in logs[0]


def test_service_with_real_engine(temp_dir, clock):
    engine = TaskTimerEngine(StorageManager(temp_dir), stopwatch=Stopwatch(clock))
    api = TaskTimerAPI(engine)
    sent = []
    svc = ReminderService(api.get_state, notify=lambda t, b: sent.append((t, b)) or (True, "fake"), log=lambda m: None)
    api.add_task("Deep work", "DW1")
    api.start_task()
    clock.advance(1800)
    api.pause_task()
    clock.advance(7200)                            # paused time doesn't count
    api.start_task()
    assert svc.check_now() is None
    clock.advance(1800)
    assert svc.check_now() == "sent"
    assert sent[0][0] == "1 hour done" and "[DW1] Deep work" in sent[0][1]


def test_service_thread_survives_errors():
    calls = []

    def broken_state():
        calls.append(1)
        raise RuntimeError("boom")

    svc = ReminderService(broken_state, interval=0.01, log=lambda m: None).start()
    import time

    time.sleep(0.1)
    svc.stop()
    assert len(calls) > 1


# ---------------------------------------------------------------- senders


@pytest.fixture
def fake_bin(tmp_path, monkeypatch):
    """A PATH with only the fake commands we create (and no popup fallback)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setattr(senders, "_has_jeepney", lambda: False)
    monkeypatch.setattr(senders, "_has_display", lambda: False)
    monkeypatch.setattr(sys, "platform", "linux")

    def make(name, exit_code=0):
        log = tmp_path / f"{name}.args"
        script = bin_dir / name
        script.write_text(f"#!/bin/sh\nfor a in \"$@\"; do printf '%s\\n' \"$a\"; done > {log}\n"
                          f"[ {exit_code} = 0 ] || echo '{name} failed' >&2\nexit {exit_code}\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        return log

    return make


@pytest.mark.skipif(os.name == "nt", reason="uses shell scripts")
def test_notify_send_used_with_safe_arguments(fake_bin):
    log = fake_bin("notify-send")
    sent, how = senders.send_notification("1 hour done", 'Task "x" $(rm -rf ~)')
    assert (sent, how) == (True, "notify-send")
    args = log.read_text().splitlines()
    assert args[-2:] == ["1 hour done", 'Task "x" $(rm -rf ~)']  # passed as-is, never through a shell


@pytest.mark.skipif(os.name == "nt", reason="uses shell scripts")
def test_falls_back_to_gdbus(fake_bin):
    fake_bin("notify-send", exit_code=1)
    log = fake_bin("gdbus")
    sent, how = senders.send_notification("Title", "It's done")
    assert (sent, how) == (True, "gdbus")
    args = log.read_text().splitlines()
    assert "org.freedesktop.Notifications.Notify" in args
    assert "'It\\'s done'" in args                                   # GVariant-quoted


@pytest.mark.skipif(os.name == "nt", reason="uses shell scripts")
def test_all_methods_failing(fake_bin):
    fake_bin("notify-send", exit_code=1)
    fake_bin("gdbus", exit_code=2)
    sent, detail = senders.send_notification("T", "B")
    assert not sent
    assert "notify-send: notify-send failed" in detail and "gdbus: gdbus failed" in detail


def test_no_methods(fake_bin, monkeypatch):
    monkeypatch.setattr(senders, "_has_display", lambda: False)
    assert senders.send_notification("T", "B") == (False, "no notification method available on this system")


def test_jeepney_is_tried_first(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(senders, "_has_jeepney", lambda: True)
    names = [name for name, _ in senders.available_methods()]
    assert names[0] == "d-bus"


def test_jeepney_without_session_bus(monkeypatch):
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setattr(senders.os.path, "exists", lambda p: False)
    pytest.importorskip("jeepney")
    with pytest.raises(RuntimeError, match="no D-Bus session bus"):
        senders._send_jeepney("T", "B")


# ----------------------------------------- no notification service (VM case)

NO_SERVICE_ERROR = ("[org.freedesktop.DBus.Error.ServiceUnknown] ('The name org.freedesktop.Notifications "
                    "was not provided by any .service files',)")


def test_no_notification_service_falls_back_to_popup(monkeypatch):
    """The error seen on desktops without a notification daemon: the other
    D-Bus based methods would fail the same way, so go straight to the popup."""
    calls = []

    def failing_bus(title, body):
        calls.append("d-bus")
        raise RuntimeError(NO_SERVICE_ERROR)

    def must_not_run(title, body):
        calls.append("other bus method")

    def popup(title, body):
        calls.append(("popup", title, body))

    monkeypatch.setattr(senders, "available_methods", lambda: [
        ("d-bus", failing_bus), ("notify-send", must_not_run), ("gdbus", must_not_run), ("popup", popup)])
    assert senders.send_notification("1 hour done", "body") == (True, "popup")
    assert calls == ["d-bus", ("popup", "1 hour done", "body")]


def test_other_bus_errors_still_try_the_next_method(monkeypatch):
    calls = []

    def flaky_bus(title, body):
        calls.append("d-bus")
        raise RuntimeError("timeout")

    monkeypatch.setattr(senders, "available_methods", lambda: [
        ("d-bus", flaky_bus), ("notify-send", lambda t, b: calls.append("notify-send"))])
    assert senders.send_notification("T", "B") == (True, "notify-send")
    assert calls == ["d-bus", "notify-send"]


def test_everything_failing_reports_each_reason(monkeypatch):
    def fail(message):
        def send(title, body):
            raise RuntimeError(message)
        return send

    monkeypatch.setattr(senders, "available_methods", lambda: [
        ("d-bus", fail(NO_SERVICE_ERROR)), ("gdbus", fail("unused")), ("popup", fail("no display"))])
    sent, detail = senders.send_notification("T", "B")
    assert not sent
    assert "ServiceUnknown" in detail and "popup: no display" in detail and "gdbus" not in detail


def test_popup_is_offered_when_there_is_a_display(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(senders, "_has_jeepney", lambda: False)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("DISPLAY", ":0")
    assert [n for n, _ in senders.available_methods()] == ["popup"]
    monkeypatch.delenv("DISPLAY")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert senders.available_methods() == []


def test_popup_sender_reports_a_failing_popup(monkeypatch):
    monkeypatch.setattr(senders, "_has_display", lambda: True)
    monkeypatch.setattr(senders.sys, "executable", sys.executable)
    # run a "popup" that cannot start: unknown option -> argparse error, exit code 2
    real_popen = senders.subprocess.Popen

    def popen(cmd, **kw):
        return real_popen([sys.executable, "-c", "import sys; print('no Qt and no tk', file=sys.stderr); sys.exit(1)"], **kw)

    monkeypatch.setattr(senders.subprocess, "Popen", popen)
    with pytest.raises(RuntimeError, match="no Qt and no tk"):
        senders._send_popup("T", "B")


def test_popup_module_tries_qt_then_tk(monkeypatch, capsys):
    from tasktimer.notifications import popup

    shown = []

    def no_qt(title, body, seconds):
        raise ImportError("No module named 'qtpy'")

    monkeypatch.setattr(popup, "_show_qt", no_qt)
    monkeypatch.setattr(popup, "_show_tk", lambda t, b, s: shown.append((t, b, s)))
    assert popup.main(["--title", "T", "--body", "B", "--seconds", "2"]) == 0
    assert shown == [("T", "B", 2.0)]

    monkeypatch.setattr(popup, "_show_tk", no_qt)
    assert popup.main(["--title", "T"]) == 1
    assert "qt: ImportError" in capsys.readouterr().err


def test_real_qt_popup_offscreen(tmp_path):
    """Draws the popup with the real Qt bindings (no display needed)."""
    pytest.importorskip("qtpy")
    import subprocess

    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    script = os.path.join(os.path.dirname(senders.__file__), "popup.py")
    r = subprocess.run([sys.executable, script, "--title", "T", "--body", "B", "--seconds", "0.3"],
                       capture_output=True, text=True, timeout=60, env=env)
    assert r.returncode == 0, r.stderr
    assert "POPUP_SHOWN" in r.stdout


# ---------------------------------------------- real D-Bus (private bus)


@pytest.fixture
def private_session_bus(tmp_path, monkeypatch):
    """A throw-away D-Bus session bus (skipped where dbus-daemon is missing)."""
    import shutil
    import subprocess

    pytest.importorskip("jeepney")
    if not shutil.which("dbus-daemon"):
        pytest.skip("dbus-daemon not installed")
    proc = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"],
                            stdout=subprocess.PIPE, text=True)
    address = proc.stdout.readline().strip()
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    yield address
    proc.terminate()
    proc.wait(5)


def test_dbus_without_notification_service_gives_the_vm_error(private_session_bus):
    with pytest.raises(Exception) as exc:
        senders._send_jeepney("T", "B")
    assert "ServiceUnknown" in str(exc.value) or "not provided by any .service files" in str(exc.value)


def test_dbus_notification_reaches_the_service(private_session_bus):
    """A minimal org.freedesktop.Notifications service receives our Notify call."""
    import threading

    from jeepney import HeaderFields, MessageType, new_method_return
    from jeepney.bus_messages import message_bus
    from jeepney.io.blocking import open_dbus_connection

    received = []
    ready = threading.Event()

    def service():
        with open_dbus_connection(bus=private_session_bus) as conn:
            conn.send_and_get_reply(message_bus.RequestName("org.freedesktop.Notifications"))
            ready.set()
            while True:
                msg = conn.receive(timeout=10)
                if msg.header.message_type == MessageType.method_call and \
                        msg.header.fields.get(HeaderFields.member) == "Notify":
                    received.append(msg.body)
                    conn.send(new_method_return(msg, "u", (7,)))
                    return

    t = threading.Thread(target=service, daemon=True)
    t.start()
    assert ready.wait(10)
    senders._send_jeepney("1 hour done", "You have been working on X")
    t.join(10)
    app_name, _, icon, title, body, actions, hints, timeout = received[0]
    assert (app_name, title, body) == ("Task Timer", "1 hour done", "You have been working on X")
