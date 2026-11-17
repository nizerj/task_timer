"""Choosing between window and browser mode, and running the window safely."""

import sys
import textwrap

import pytest

from tasktimer.gui import backend, launcher
from tasktimer.gui.window_child import EXIT_CLOSED_BEFORE_READY, READY_LINE


@pytest.fixture
def calls(monkeypatch):
    record = []
    monkeypatch.setattr(launcher.window, "open_window", lambda api, **kw: record.append(("window", api)))
    monkeypatch.setattr(launcher.browser, "run_browser", lambda api, **kw: record.append(("browser", api, kw)))
    return record


@pytest.fixture
def linux(monkeypatch, tmp_path):
    monkeypatch.setattr(backend, "needs_probe", lambda: True)
    monkeypatch.setattr(backend, "webview_installed", lambda: True)
    monkeypatch.setattr(backend, "_CACHE_FILE", tmp_path / "window.json")
    for var in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "QTWEBENGINE_CHROMIUM_FLAGS", "QTWEBENGINE_DISABLE_SANDBOX"):
        monkeypatch.delenv(var, raising=False)


def fake_children(monkeypatch, results):
    """Replace the window child: each attempt returns the next (ok, detail)."""
    attempts = []

    def fake(config_env, on_ready=None, **kw):
        attempts.append(config_env)
        ok, detail = results[len(attempts) - 1]
        if ok and on_ready:
            on_ready()
        return ok, detail

    monkeypatch.setattr(launcher, "run_window_process", fake)
    return attempts


# ------------------------------------------------------------------ launch()


def test_browser_mode_skips_window(calls, temp_dir, monkeypatch):
    monkeypatch.setattr(launcher, "run_window_process", lambda *a, **k: pytest.fail("must not try the window"))
    statuses = []
    launcher.launch(data_dir=temp_dir, ui="browser", port=8123, open_browser=False,
                    on_status=lambda mode, url=None: statuses.append((mode, url)))
    assert calls[0][0] == "browser"
    kw = calls[0][2]
    assert (kw["port"], kw["open_browser"]) == (8123, False)
    kw["on_ready"]("http://127.0.0.1:8123/")
    assert statuses == [("browser", "http://127.0.0.1:8123/")]


def test_window_mode_runs_in_process_with_standard_settings(calls, temp_dir, monkeypatch, linux):
    applied = []
    monkeypatch.setattr(backend, "apply_config", applied.append)
    monkeypatch.setattr(launcher, "run_window_process", lambda *a, **k: pytest.fail("no child in window mode"))
    launcher.launch(data_dir=temp_dir, ui="window")
    assert [c[0] for c in calls] == ["window"]
    assert applied == [{"QTWEBENGINE_DISABLE_SANDBOX": "1"}]


def test_auto_uses_window_when_it_works(calls, temp_dir, monkeypatch, linux):
    attempts = fake_children(monkeypatch, [(True, "")])
    statuses = []
    launcher.launch(data_dir=temp_dir, ui="auto", on_status=lambda mode, url=None: statuses.append(mode))
    assert calls == []  # the window ran in the child; no browser
    assert statuses == ["window"]
    assert len(attempts) == 1
    assert backend.load_working_config() == "standard"


def test_auto_retries_with_software_rendering(calls, temp_dir, monkeypatch, linux, capsys):
    attempts = fake_children(monkeypatch, [(False, "GPU process crashed"), (True, "")])
    launcher.launch(data_dir=temp_dir)
    assert calls == []
    assert attempts[1]["QTWEBENGINE_CHROMIUM_FLAGS"] == "--disable-gpu"
    assert "retrying with 'software-rendering'" in capsys.readouterr().out
    assert backend.load_working_config() == "software-rendering"


def test_last_working_settings_are_tried_first(calls, temp_dir, monkeypatch, linux):
    backend.save_working_config("software-rendering")
    attempts = fake_children(monkeypatch, [(True, "")])
    launcher.launch(data_dir=temp_dir)
    assert attempts[0]["QTWEBENGINE_CHROMIUM_FLAGS"] == "--disable-gpu"


def test_auto_falls_back_to_browser_with_reasons(calls, temp_dir, monkeypatch, linux, capsys):
    fake_children(monkeypatch, [(False, "renderer crashed"), (False, "renderer crashed again")])
    launcher.launch(data_dir=temp_dir)
    assert [c[0] for c in calls] == ["browser"]
    out = capsys.readouterr().out
    assert "using browser mode" in out
    assert "standard: renderer crashed" in out and "software-rendering: renderer crashed again" in out
    assert "--diagnose" in out


@pytest.mark.parametrize("reason", [
    "qt.qpa.plugin: From 6.5.0, xcb-cursor0 or libxcb-cursor0 is needed",
    "QtWebEngineProcess: error while loading shared libraries: libnss3.so",
    "WebViewException: You must have either QT or GTK with Python extensions installed",
])
def test_no_retry_when_settings_cannot_help(calls, temp_dir, monkeypatch, linux, reason):
    attempts = fake_children(monkeypatch, [(False, reason), (True, "")])
    launcher.launch(data_dir=temp_dir)
    assert len(attempts) == 1
    assert [c[0] for c in calls] == ["browser"]


def test_auto_without_pywebview(calls, temp_dir, monkeypatch, linux, capsys):
    monkeypatch.setattr(backend, "webview_installed", lambda: False)
    monkeypatch.setattr(launcher, "run_window_process", lambda *a, **k: pytest.fail("nothing to try"))
    launcher.launch(data_dir=temp_dir)
    assert [c[0] for c in calls] == ["browser"]
    assert "setup.sh" in capsys.readouterr().out


def test_invalid_mode(temp_dir):
    with pytest.raises(ValueError):
        launcher.launch(data_dir=temp_dir, ui="tv")


# --------------------------------------------------------- run_window_process


def child(code: str):
    return [sys.executable, "-c", textwrap.dedent(code)]


def test_child_ready_then_closed():
    ok, detail = launcher.run_window_process({}, cmd=child(f"""
        import sys, time
        print("{READY_LINE}", flush=True)
        time.sleep(0.3)
    """))
    assert (ok, detail) == (True, "")


def test_child_ready_output_is_passed_through(capfd):
    launcher.run_window_process({}, cmd=child(f"""
        import sys, time
        print("early noise", file=sys.stderr, flush=True)
        print("{READY_LINE}", flush=True)
        time.sleep(0.3)  # real messages come long after the window is up
        print("later message", file=sys.stderr, flush=True)
    """))
    err = capfd.readouterr().err
    assert "later message" in err and "early noise" not in err


def test_child_crash_reports_key_line():
    ok, detail = launcher.run_window_process({}, cmd=child("""
        import os, sys
        print("some harmless warning", file=sys.stderr)
        print("QtWebEngineProcess: error while loading shared libraries: libnss3.so", file=sys.stderr, flush=True)
        os.abort()
    """))
    assert not ok
    assert detail == "QtWebEngineProcess: error while loading shared libraries: libnss3.so"


def test_child_settings_are_in_its_environment(monkeypatch):
    monkeypatch.delenv("QTWEBENGINE_DISABLE_SANDBOX", raising=False)
    ok, detail = launcher.run_window_process({"QTWEBENGINE_DISABLE_SANDBOX": "1"}, cmd=child(f"""
        import os, sys
        if os.environ.get("QTWEBENGINE_DISABLE_SANDBOX") == "1":
            print("{READY_LINE}", flush=True)
    """))
    assert ok


def test_child_hang_times_out():
    ok, detail = launcher.run_window_process({}, timeout=1, cmd=child("import time; time.sleep(30)"))
    assert not ok and "did not finish loading within 1s" in detail


def test_child_closed_by_user_before_loading_is_not_a_failure(monkeypatch, capsys):
    monkeypatch.setattr(launcher, "MIN_HUMAN_CLOSE_SECONDS", 0)
    ok, _ = launcher.run_window_process({}, cmd=child(f"import time, sys; time.sleep(0.2); sys.exit({EXIT_CLOSED_BEFORE_READY})"))
    assert ok
    assert "closed before it finished loading" in capsys.readouterr().out


def test_child_closing_instantly_is_a_failure():
    ok, detail = launcher.run_window_process({}, cmd=child(f"import sys; sys.exit({EXIT_CLOSED_BEFORE_READY})"))
    assert not ok and detail == f"exit code {EXIT_CLOSED_BEFORE_READY}"


# ------------------------------------------------------------------- backend


def test_window_configs_linux(linux):
    configs = backend.window_configs({"DISPLAY": ":0"})
    assert [name for name, _ in configs] == ["standard", "software-rendering"]
    assert all(env["QTWEBENGINE_DISABLE_SANDBOX"] == "1" for _, env in configs)


def test_window_configs_wayland_adds_x11(linux):
    names = [n for n, _ in backend.window_configs({"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"})]
    assert names[-1] == "x11-software-rendering"
    names = [n for n, _ in backend.window_configs({"WAYLAND_DISPLAY": "wayland-0"})]  # no XWayland
    assert "x11-software-rendering" not in names


def test_window_configs_elsewhere(monkeypatch):
    monkeypatch.setattr(backend, "needs_probe", lambda: False)
    assert backend.window_configs() == [("native", {})]


def test_config_environment_keeps_user_settings():
    base = {"QTWEBENGINE_DISABLE_SANDBOX": "0", "QTWEBENGINE_CHROMIUM_FLAGS": "--foo", "PATH": "/bin"}
    env = backend.config_environment({"QTWEBENGINE_DISABLE_SANDBOX": "1", "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu"}, base)
    assert env["QTWEBENGINE_DISABLE_SANDBOX"] == "0"
    assert env["QTWEBENGINE_CHROMIUM_FLAGS"] == "--foo --disable-gpu"
    assert env["PATH"] == "/bin"


def test_working_config_cache(linux, tmp_path):
    assert backend.load_working_config() is None
    backend.save_working_config("software-rendering")
    assert backend.load_working_config() == "software-rendering"
    (tmp_path / "window.json").write_text("not json")
    assert backend.load_working_config() is None


def test_preferred_gui_env_override(monkeypatch):
    monkeypatch.setenv("PYWEBVIEW_GUI", "GTK")
    assert backend.preferred_gui() == "gtk"


def test_preferred_gui_picks_qt_on_linux_without_gtk(monkeypatch):
    monkeypatch.delenv("PYWEBVIEW_GUI", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(backend, "_has_module", lambda name: name == "qtpy")
    assert backend.preferred_gui() == "qt"
    monkeypatch.setattr(backend, "_has_module", lambda name: True)  # GTK present too
    assert backend.preferred_gui() is None


@pytest.mark.parametrize("platform, probe", [("linux", True), ("win32", False), ("darwin", False)])
def test_needs_probe(monkeypatch, platform, probe):
    monkeypatch.setattr(sys, "platform", platform)
    assert backend.needs_probe() is probe


def test_summarize_failure():
    traceback = 'Traceback (most recent call last):\n  File "x", line 1\nwebview.errors.WebViewException: no GUI\n'
    assert backend.summarize_failure(traceback) == "webview.errors.WebViewException: no GUI"
    noisy = "Failed to create Vulkan instance\n[1:2:ERROR:bus.cc] dbus\nRunning as root without --no-sandbox is not supported.\n"
    assert backend.summarize_failure(noisy) == "Running as root without --no-sandbox is not supported."
    assert backend.summarize_failure("a\nb\nc\nd") == "a\nb\nc"
    assert backend.summarize_failure("  \n") == ""


def _completed(code, out="", err=""):
    import subprocess

    return lambda cmd, **kw: subprocess.CompletedProcess(cmd, code, stdout=out, stderr=err)


def test_probe_window_results(monkeypatch):
    monkeypatch.setattr(backend, "webview_installed", lambda: True)
    monkeypatch.setattr(backend.subprocess, "run", _completed(0, "PROBE_OK qt\n"))
    assert backend.probe_window({}) == (True, "PROBE_OK qt")
    # Qt crashing while exiting after a successful check still counts as success
    monkeypatch.setattr(backend.subprocess, "run", _completed(-11, "PROBE_OK qt\n", "Segmentation fault"))
    assert backend.probe_window({}) == (True, "PROBE_OK qt")
    monkeypatch.setattr(backend.subprocess, "run", _completed(-6, "", "xcb-cursor0 is needed\n"))
    assert backend.probe_window({}) == (False, "xcb-cursor0 is needed")


def test_probe_window_timeout(monkeypatch):
    import subprocess

    monkeypatch.setattr(backend, "webview_installed", lambda: True)

    def timeout(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1, output=b"partial")

    monkeypatch.setattr(backend.subprocess, "run", timeout)
    ok, why = backend.probe_window({}, timeout=1)
    assert not ok and "did not open" in why


def test_probe_window_passes_settings(monkeypatch):
    seen = {}
    monkeypatch.setattr(backend, "webview_installed", lambda: True)

    def run(cmd, **kw):
        seen.update(kw["env"])
        return _completed(0, "PROBE_OK qt")(cmd)

    monkeypatch.setattr(backend.subprocess, "run", run)
    monkeypatch.delenv("QTWEBENGINE_DISABLE_SANDBOX", raising=False)
    backend.probe_window({"QTWEBENGINE_DISABLE_SANDBOX": "1"})
    assert seen["QTWEBENGINE_DISABLE_SANDBOX"] == "1"


def test_find_working_config(monkeypatch, linux):
    results = iter([(False, "broken"), (True, "PROBE_OK qt")])
    monkeypatch.setattr(backend, "probe_window", lambda env, timeout: next(results))
    config, reasons = backend.find_working_config()
    assert config[0] == "software-rendering"
    assert reasons == ["standard: broken"]


def test_child_reports_ready_callback():
    seen = []
    ok, _ = launcher.run_window_process({}, on_ready=lambda: seen.append(1), cmd=child(f"""
        print("{READY_LINE}", flush=True)
    """))
    assert ok and seen == [1]
