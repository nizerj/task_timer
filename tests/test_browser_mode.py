"""Browser mode: the local HTTP server that stands in for pywebview's bridge."""

import json
import re
import urllib.error
import urllib.request

import pytest

from tasktimer import StorageManager, TaskTimerAPI, TaskTimerEngine
from tasktimer.gui import browser
from tasktimer.gui.browser import TOKEN_HEADER, BrowserServer, api_methods


@pytest.fixture
def server(temp_dir):
    srv = BrowserServer(TaskTimerAPI(TaskTimerEngine(StorageManager(temp_dir))))
    srv.start_in_thread()
    yield srv
    srv.httpd.shutdown()
    srv.httpd.server_close()


def _request(srv, path, body=None, token=None, host=None):
    req = urllib.request.Request(srv.url.rstrip("/") + path, method="POST" if body is not None else "GET")
    if body is not None:
        req.data = json.dumps(body).encode() if not isinstance(body, bytes) else body
        req.add_header("Content-Type", "application/json")
    if token is not None:
        req.add_header(TOKEN_HEADER, token)
    if host is not None:
        req.add_header("Host", host)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def call(srv, method, *args):
    status, body = _request(srv, f"/api/{method}", {"args": list(args)}, token=srv.token)
    return status, json.loads(body)


def test_serves_page_with_bridge_shim_first(server):
    status, body = _request(server, "/")
    html = body.decode()
    assert status == 200
    assert json.dumps(server.token) in html
    # the shim defines window.pywebview before any app script runs
    assert html.index("window.pywebview = { api: api }") < html.index("function callApi(")
    for name in re.findall(r"callApi\('(\w+)'", html):
        assert f'"{name}"' in html, f"{name} missing from the shim's method list"


def test_api_round_trip_persists(server, temp_dir):
    status, res = call(server, "add_task", "From browser")
    assert status == 200 and res["success"]
    task_id = res["task_id"]
    assert call(server, "switch_task", task_id)[1]["state"]["is_running"]
    assert call(server, "record_task")[1]["success"]
    with open(server.api.engine.storage.csv_path, encoding="utf-8") as f:
        assert "From browser" in f.read()


def test_api_requires_token(server):
    assert _request(server, "/api/get_state", {"args": []})[0] == 403
    assert _request(server, "/api/get_state", {"args": []}, token="wrong")[0] == 403


def test_rejects_foreign_host_header(server):
    assert _request(server, "/", host="evil.example:80")[0] == 403
    assert _request(server, "/api/get_state", {"args": []}, token=server.token, host="evil.example")[0] == 403


def test_only_bridge_methods_are_callable(server):
    assert set(api_methods(server.api)) >= {"get_state", "add_task", "mark_done"}
    for name in ("engine", "__init__", "_private", "nope"):
        assert call(server, name)[0] == 404


def test_bad_requests(server):
    assert call(server, "add_task", 1, 2, 3, 4, 5)[0] == 400          # wrong number of arguments
    status, res = call(server, "add_task", 1, 2, 3)                   # wrong types: validation error
    assert status == 200 and res["success"] is False and "must be text" in res["error"]
    status, _ = _request(server, "/api/get_state", b"not json", token=server.token)
    assert status == 400
    status, _ = _request(server, "/api/get_state", {"args": "x"}, token=server.token)
    assert status == 400


def test_internal_errors_return_500(server, monkeypatch):
    def boom():
        raise KeyError("broken")

    server.methods["get_state"] = boom
    status, res = call(server, "get_state")
    assert status == 500 and res["success"] is False and "KeyError" in res["error"]


def test_run_browser_prints_url_and_stops_on_ctrl_c(monkeypatch, temp_dir, capsys):
    opened = []
    monkeypatch.setattr(browser.webbrowser, "open", lambda url: opened.append(url) or True)

    def interrupted(self):
        raise KeyboardInterrupt

    monkeypatch.setattr(BrowserServer, "serve_forever", interrupted)
    browser.run_browser(TaskTimerAPI(TaskTimerEngine(StorageManager(temp_dir))))
    out = capsys.readouterr().out
    assert re.search(r"running at http://127\.0\.0\.1:\d+/", out)
    assert "Stopped." in out
    assert len(opened) == 1 and opened[0].startswith("http://127.0.0.1:")
