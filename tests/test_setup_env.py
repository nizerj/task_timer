"""Helpers of scripts/setup_env.py (the venv installer): pip configuration,
and downloading pip from a mirror when the system Python has no ensurepip."""

import base64
import hashlib
import importlib.util
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "setup_env.py"


@pytest.fixture(scope="module")
def setup_env():
    spec = importlib.util.spec_from_file_location("setup_env", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def no_pip_env(monkeypatch, tmp_path):
    for var in list(os.environ):
        if var.startswith("PIP_"):
            monkeypatch.delenv(var)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("XDG_CONFIG_DIRS", str(tmp_path / "xdg-dirs"))


def test_pip_setting_from_config_and_env(setup_env, no_pip_env, monkeypatch, tmp_path):
    conf = tmp_path / "pip.conf"
    conf.write_text("[global]\nindex-url = https://mirror.local/simple\ncert = /tmp/ca.pem\n")
    monkeypatch.setattr(setup_env, "pip_config_files", lambda: [conf])
    assert setup_env.pip_setting("index-url") == "https://mirror.local/simple"
    assert setup_env.pip_setting("cert") == "/tmp/ca.pem"
    monkeypatch.setenv("PIP_INDEX_URL", "https://env.local/simple")
    assert setup_env.pip_setting("index-url") == "https://env.local/simple"


def test_later_config_files_win(setup_env, no_pip_env, monkeypatch, tmp_path):
    first, second = tmp_path / "a.conf", tmp_path / "b.conf"
    first.write_text("[global]\nindex-url = https://first/simple\n")
    second.write_text("[install]\nindex-url = https://second/simple\n")
    monkeypatch.setattr(setup_env, "pip_config_files", lambda: [first, tmp_path / "missing.conf", second])
    assert setup_env.pip_setting("index-url") == "https://second/simple"


def test_pip_config_file_env_var_is_read(setup_env, no_pip_env, monkeypatch, tmp_path):
    conf = tmp_path / "custom.conf"
    monkeypatch.setenv("PIP_CONFIG_FILE", str(conf))
    assert setup_env.pip_config_files()[0] == conf


def test_python_ok(setup_env):
    assert setup_env._python_ok("")
    assert setup_env._python_ok("&gt;=3.7")
    assert not setup_env._python_ok(">=99.0")
    assert not setup_env._python_ok(f"<{sys.version_info[0]}.{sys.version_info[1]}")


@pytest.mark.parametrize("machine, first", [("x86_64", "qt5"), ("AMD64", "qt5"), ("aarch64", "qt6")])
def test_backend_order(setup_env, monkeypatch, machine, first):
    monkeypatch.setattr(setup_env.platform, "machine", lambda: machine)
    assert setup_env.backend_candidates("auto")[0] == first
    assert setup_env.backend_candidates("qt6") == ["qt6"]


class _FakeIndex(BaseHTTPRequestHandler):
    """A PEP 503 'simple' index with pip wheels; optional basic auth."""

    files = {}
    page = ""
    auth = None
    seen_auth = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.seen_auth.append(self.headers.get("Authorization"))
        if self.auth and self.headers.get("Authorization") != self.auth:
            self.send_response(401)
            self.end_headers()
            return
        if self.path == "/simple/pip/":
            body = self.page.encode()
        elif self.path.startswith("/files/") and self.path[7:] in self.files:
            body = self.files[self.path[7:]]
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def fake_index(no_pip_env):
    good, too_new, old = b"new pip wheel", b"needs future python", b"old pip wheel"
    _FakeIndex.files = {"pip-24.0-py3-none-any.whl": good, "pip-99.0-py3-none-any.whl": too_new,
                        "pip-9.0-py3-none-any.whl": old}
    sha = hashlib.sha256(good).hexdigest()
    _FakeIndex.page = (
        f'<a href="../../files/pip-9.0-py3-none-any.whl">pip-9.0</a>'
        f'<a href="../../files/pip-24.0-py3-none-any.whl#sha256={sha}" data-requires-python="&gt;=3.8">pip-24.0</a>'
        f'<a href="../../files/pip-99.0-py3-none-any.whl" data-requires-python="&gt;=99">pip-99.0</a>'
        f'<a href="../../files/pip-25.0.tar.gz">sdist</a>'
    )
    _FakeIndex.auth, _FakeIndex.seen_auth = None, []
    server = HTTPServer(("127.0.0.1", 0), _FakeIndex)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_download_pip_wheel_picks_newest_compatible(setup_env, fake_index, tmp_path):
    wheel = setup_env.download_pip_wheel(f"http://{fake_index}/simple", tmp_path)
    assert wheel.name == "pip-24.0-py3-none-any.whl"
    assert wheel.read_bytes() == b"new pip wheel"


def test_download_pip_wheel_checks_sha256(setup_env, fake_index, tmp_path):
    _FakeIndex.files["pip-24.0-py3-none-any.whl"] = b"tampered"
    with pytest.raises(RuntimeError, match="checksum"):
        setup_env.download_pip_wheel(f"http://{fake_index}/simple", tmp_path)


def test_download_pip_wheel_with_credentials_in_url(setup_env, fake_index, tmp_path):
    _FakeIndex.auth = "Basic " + base64.b64encode(b"me:s3cret").decode()
    wheel = setup_env.download_pip_wheel(f"http://me:s3cret@{fake_index}/simple/", tmp_path)
    assert wheel.name == "pip-24.0-py3-none-any.whl"
    assert set(_FakeIndex.seen_auth) == {_FakeIndex.auth}


class _Recorder:
    def __init__(self):
        self.installs, self.uninstalls = [], []


@pytest.fixture
def fake_linux_setup(setup_env, monkeypatch):
    rec = _Recorder()
    monkeypatch.setattr(setup_env.sys, "platform", "linux")
    monkeypatch.setattr(setup_env, "has_display", lambda: True)
    monkeypatch.setattr(setup_env.platform, "machine", lambda: "x86_64")

    def pip_install(py, args, *packages, quiet_fail=False):
        rec.installs.append(packages)
        return True

    def run(cmd, **kw):
        if "uninstall" in [str(c) for c in cmd]:
            rec.uninstalls.append(cmd)
        return setup_env.subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(setup_env, "pip_install", pip_install)
    monkeypatch.setattr(setup_env, "run", run)
    return rec


def _args(backend="auto"):
    import argparse

    return argparse.Namespace(backend=backend, no_probe=False, wheelhouse=None, index_url=None)


def test_backend_that_works_is_kept(setup_env, fake_linux_setup, monkeypatch):
    monkeypatch.setattr(setup_env, "probe", lambda py: (True, "settings: standard"))
    result = setup_env.setup_backend(Path("py"), _args())
    assert result.startswith("native window via qt5 (tested OK")
    assert fake_linux_setup.installs == [("pywebview[qt5]",)]


def test_failed_test_still_keeps_a_backend_installed(setup_env, fake_linux_setup, monkeypatch, capsys):
    monkeypatch.setattr(setup_env, "probe", lambda py: (False, "window test failed"))
    result = setup_env.setup_backend(Path("py"), _args())
    assert result.startswith("browser mode for now")
    # tried qt5, then qt6; both failed -> qt6 (the one currently installed) stays
    assert fake_linux_setup.installs == [("pywebview[qt5]",), ("pywebview[qt]",)]
    assert "qt6 kept installed" in result
    assert "--diagnose" in capsys.readouterr().out


def test_reinstalls_first_backend_if_last_could_not_be_installed(setup_env, fake_linux_setup, monkeypatch):
    monkeypatch.setattr(setup_env, "probe", lambda py: (False, "window test failed"))
    results = iter([True, False, True])

    def pip_install(py, args, *packages, quiet_fail=False):
        fake_linux_setup.installs.append(packages)
        return next(results)

    monkeypatch.setattr(setup_env, "pip_install", pip_install)
    result = setup_env.setup_backend(Path("py"), _args())
    assert fake_linux_setup.installs[-1] == ("pywebview[qt5]",)
    assert "qt5 kept installed" in result


def test_probe_parses_check_output(setup_env, monkeypatch):
    def run(cmd, **kw):
        return setup_env.subprocess.CompletedProcess(cmd, 1, "  [standard] X=1\n      -> FAILED: renderer crashed\nWINDOW_FAILED\n", "")

    monkeypatch.setattr(setup_env, "run", run)
    assert setup_env.probe(Path("py")) == (False, "renderer crashed")

    monkeypatch.setattr(setup_env, "run", lambda cmd, **kw: setup_env.subprocess.CompletedProcess(cmd, 0, "WINDOW_OK standard\n", ""))
    assert setup_env.probe(Path("py")) == (True, "settings: standard")
