import shutil
import tempfile

import pytest


@pytest.fixture
def temp_dir():
    d = tempfile.mkdtemp()
    yield d
    shutil.rmtree(d, ignore_errors=True)


class FakeClock:
    """Manually advanced replacement for ``time.time``."""

    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


class _NoRealWebview:
    """Stands in for the pywebview module so no test can open a real window."""

    def create_window(self, *args, **kwargs):
        raise RuntimeError("a test tried to open a real pywebview window")

    def start(self, *args, **kwargs):
        raise RuntimeError("a test tried to start the real pywebview loop")


@pytest.fixture(autouse=True)
def _private_default_folders(monkeypatch, tmp_path):
    """Commands run without --data-dir must not touch the real project folder."""
    from tasktimer import paths

    monkeypatch.setattr(paths, "PROJECT_ROOT", tmp_path / "project")
    monkeypatch.setattr(paths, "DEFAULT_DATA_DIR", tmp_path / "project" / "data")


@pytest.fixture(autouse=True)
def _no_blocking_ui(monkeypatch):
    """Guard against tests hanging on a real window, server loop or browser.
    Tests that need these replace them with their own fakes."""
    from tasktimer import shutdown
    from tasktimer.gui import browser, window

    monkeypatch.setattr(window, "webview", _NoRealWebview())
    # never replace pytest's own signal handling
    monkeypatch.setattr(shutdown, "call_on_termination", lambda *a, **k: False)

    def no_serve_forever(self):
        raise RuntimeError("a test tried to run the browser-mode server loop")

    monkeypatch.setattr(browser.BrowserServer, "serve_forever", no_serve_forever)
    monkeypatch.setattr(browser.webbrowser, "open", lambda *a, **k: False)
