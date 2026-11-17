"""GUI tests that don't need a display: page assembly, JS/HTML/Python wiring,
the JS API bridge and window creation (with a fake pywebview)."""

import os
import re

import pytest

from tasktimer import StorageManager, TaskTimerAPI, TaskTimerEngine
from tasktimer.gui import assets, window
from tasktimer.gui.assets import build_html


@pytest.fixture(scope="module")
def html():
    return build_html()


def _js_sources():
    js_dir = os.path.join(assets.WEB_DIR, "js")
    return "\n".join(open(os.path.join(js_dir, f), encoding="utf-8").read() for f in sorted(os.listdir(js_dir)))


def test_all_local_assets_are_inlined(html):
    assert '<link rel="stylesheet"' not in html
    assert "<script src=" not in html
    assert "<style>" in html and "--bg-primary" in html
    for name in os.listdir(os.path.join(assets.WEB_DIR, "js")):
        first_code_line = next(
            line for line in open(os.path.join(assets.WEB_DIR, "js", name), encoding="utf-8")
            if line.strip() and not line.startswith("//")
        )
        assert first_code_line in html, name


def test_app_js_is_loaded_last(html):
    index = open(os.path.join(assets.WEB_DIR, "index.html"), encoding="utf-8").read()
    scripts = re.findall(r'<script src="([^"]+)"', index)
    assert scripts[-1] == "js/app.js"


def test_element_ids_used_by_js_exist_in_html(html):
    used = set(re.findall(r"getElementById\('([^']+)'\)", html))
    defined = set(re.findall(r'\bid="([^"]+)"', html))
    assert used, "no getElementById calls found"
    assert used <= defined, f"missing ids in index.html: {used - defined}"


def test_inline_handlers_are_defined_in_js(html):
    handlers = set(re.findall(r'on(?:click|submit)="(\w+)\(', html))
    defined = set(re.findall(r"^function (\w+)\(", _js_sources(), re.M))
    assert handlers, "no inline handlers found"
    assert handlers <= defined, f"undefined JS handlers: {handlers - defined}"


def test_js_api_calls_exist_on_python_bridge():
    called = set(re.findall(r"callApi\('(\w+)'", _js_sources()))
    assert called
    missing = {m for m in called if not callable(getattr(TaskTimerAPI, m, None))}
    assert not missing, f"JS calls methods missing from TaskTimerAPI: {missing}"


def test_build_html_from_custom_dir(tmp_path):
    (tmp_path / "index.html").write_text(
        '<head><link rel="stylesheet" href="a.css"><link rel="stylesheet" href="https://cdn/x.css"></head>'
        '<script src="b.js"></script>'
    )
    (tmp_path / "a.css").write_text("body{}\n")
    (tmp_path / "b.js").write_text("go();\n")
    out = build_html(str(tmp_path))
    assert out == (
        '<head><style>\nbody{}\n</style><link rel="stylesheet" href="https://cdn/x.css"></head>'
        "<script>\ngo();\n</script>"
    )


def test_build_html_missing_asset_raises(tmp_path):
    (tmp_path / "index.html").write_text('<script src="missing.js"></script>')
    with pytest.raises(FileNotFoundError):
        build_html(str(tmp_path))


def test_build_html_rejects_paths_outside_web_dir(tmp_path):
    (tmp_path / "index.html").write_text('<script src="../secret.js"></script>')
    with pytest.raises(ValueError):
        build_html(str(tmp_path))


def test_api_delegates_to_engine(temp_dir):
    api = TaskTimerAPI(TaskTimerEngine(StorageManager(temp_dir)))
    res = api.add_task("From UI")
    assert res["success"]
    assert api.get_state()["active_tasks"][0]["name"] == "From UI"
    assert api.start_task()["state"]["is_running"]
    assert api.pause_task()["state"]["is_paused"]
    assert api.record_task()["success"]
    assert api.mark_done()["state"]["ended_tasks"][0]["name"] == "From UI"
    paths = api.get_file_paths()
    assert paths["csv"].endswith("task_records.csv")
    assert paths["ods"].endswith("task_records.ods")


class FakeWebview:
    def __init__(self):
        self.window_kwargs = None
        self.start_kwargs = None

    def create_window(self, **kwargs):
        self.window_kwargs = kwargs

    def start(self, **kwargs):
        self.start_kwargs = kwargs


def test_run_gui_creates_window(monkeypatch, temp_dir):
    fake = FakeWebview()
    monkeypatch.setattr(window, "webview", fake)
    window.run_gui(data_dir=temp_dir, debug=True)

    kw = fake.window_kwargs
    assert kw["title"] == "Multi-Task Time Tracker"
    assert kw["html"] == build_html()
    assert isinstance(kw["js_api"], TaskTimerAPI)
    assert kw["js_api"].engine.storage.data_dir == os.path.abspath(temp_dir)
    assert (kw["width"], kw["height"], kw["min_size"]) == (1080, 760, (840, 620))
    assert fake.start_kwargs["debug"] is True


def test_run_gui_without_pywebview_exits(monkeypatch, temp_dir, capsys):
    monkeypatch.setattr(window, "webview", None)
    with pytest.raises(SystemExit) as exc:
        window.run_gui(data_dir=temp_dir)
    assert exc.value.code == 1
    assert "pywebview is not installed" in capsys.readouterr().err


class FakeLoadedWindow:
    def __init__(self, js_result=42):
        import threading

        self.events = type("Events", (), {"loaded": threading.Event()})()
        self.events.loaded.set()
        self.js_result = js_result

    def evaluate_js(self, code):
        return self.js_result


class FakeWebviewWithStart(FakeWebview):
    def __init__(self, js_result=42):
        super().__init__()
        self.js_result = js_result

    def create_window(self, **kwargs):
        super().create_window(**kwargs)
        return FakeLoadedWindow(self.js_result)

    def start(self, func=None, **kwargs):
        super().start(**kwargs)
        if func:
            func()


@pytest.mark.parametrize("js_result, ready", [(42, True), (None, False)])
def test_open_window_reports_ready_only_when_js_runs(monkeypatch, temp_dir, js_result, ready):
    monkeypatch.setattr(window, "webview", FakeWebviewWithStart(js_result))
    seen = []
    window.open_window(TaskTimerAPI(TaskTimerEngine(StorageManager(temp_dir))), on_ready=lambda: seen.append(1))
    assert bool(seen) is ready


def test_window_child_signals_ready_and_exits(monkeypatch, temp_dir, capsys):
    from tasktimer.gui import window_child

    monkeypatch.setattr(window, "webview", FakeWebviewWithStart())
    exits = []
    monkeypatch.setattr(window_child.os, "_exit", exits.append)
    window_child.main(["--data-dir", temp_dir])
    assert window_child.READY_LINE in capsys.readouterr().out
    assert exits == [0]


def test_window_child_closed_before_ready(monkeypatch, temp_dir):
    from tasktimer.gui import window_child

    monkeypatch.setattr(window, "webview", FakeWebviewWithStart(js_result=None))
    exits = []
    monkeypatch.setattr(window_child.os, "_exit", exits.append)
    window_child.main(["--data-dir", temp_dir])
    assert exits == [window_child.EXIT_CLOSED_BEFORE_READY]


def test_api_edit_and_do_not_disturb(temp_dir):
    api = TaskTimerAPI(TaskTimerEngine(StorageManager(temp_dir)))
    tid = api.add_task("Name", "C1")["task_id"]
    res = api.update_task(tid, "Renamed", "C2")
    assert res["success"] and res["state"]["active_tasks"][0]["code"] == "C2"
    assert api.set_do_not_disturb(True)["state"]["do_not_disturb"] is True


def test_create_api_starts_reminders(monkeypatch, temp_dir):
    from tasktimer import notifications
    from tasktimer.gui.api import create_api

    started = []
    monkeypatch.setattr(notifications, "start_reminders", started.append)
    api = create_api(temp_dir)
    assert started == [api]
    create_api(temp_dir, reminders=False)
    assert len(started) == 1


def test_lock_is_not_exposed_to_js(temp_dir):
    """pywebview exposes every public attribute of js_api to JavaScript."""
    import threading

    api = TaskTimerAPI(TaskTimerEngine(StorageManager(temp_dir)))
    lock_type = type(threading.RLock())
    public = {n: getattr(api, n) for n in dir(api) if not n.startswith("_")}
    assert not [n for n, v in public.items() if isinstance(v, lock_type)]
