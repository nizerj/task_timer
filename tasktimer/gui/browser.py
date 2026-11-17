"""Browser mode: serve the UI on 127.0.0.1 and use the system web browser.

Fallback for machines where no pywebview backend works (e.g. Linux without
GTK and without the system libraries Qt needs). Only the Python standard
library is used.

The page is the same one the window shows. A small shim script defines
``window.pywebview.api`` so every ``callApi(...)`` in the JS becomes a
``POST /api/<method>`` handled by the same :class:`TaskTimerAPI`.

Safety: the server only listens on 127.0.0.1, checks the ``Host`` header (DNS
rebinding) and requires a random per-run token on API calls, so other
websites open in the browser cannot drive it.
"""

import inspect
import json
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional

from .api import TaskTimerAPI
from .assets import build_html

HOST = "127.0.0.1"
TOKEN_HEADER = "X-TaskTimer-Token"
MAX_BODY_BYTES = 64 * 1024

_SHIM_TEMPLATE = """<script>
// Browser mode: stands in for pywebview's bridge (see tasktimer/gui/browser.py).
(function () {
  const token = %(token)s;
  function call(method, args) {
    return fetch('/api/' + encodeURIComponent(method), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', '%(header)s': token },
      body: JSON.stringify({ args: args })
    }).then(r => r.ok ? r.json() : r.text().then(t => Promise.reject(t || r.statusText)));
  }
  const api = {};
  %(methods)s.forEach(m => { api[m] = (...args) => call(m, args); });
  window.pywebview = { api: api };
})();
</script>
"""


def api_methods(api: TaskTimerAPI) -> Dict[str, Callable[..., Any]]:
    """Public methods of the bridge object (the only things callable over HTTP)."""
    return {
        name: member
        for name, member in inspect.getmembers(api, inspect.ismethod)
        if not name.startswith("_")
    }


def build_browser_html(api: TaskTimerAPI, token: str) -> str:
    shim = _SHIM_TEMPLATE % {
        "token": json.dumps(token),
        "header": TOKEN_HEADER,
        "methods": json.dumps(sorted(api_methods(api))),
    }
    html = build_html()
    # The shim must run before the app scripts, so put it at the top of <head>.
    return html.replace("<head>", "<head>\n" + shim, 1)


class BrowserServer:
    """HTTP server exposing the page and the API. Use ``serve_forever()`` or
    ``start_in_thread()`` (tests)."""

    def __init__(self, api: TaskTimerAPI, port: int = 0, token: Optional[str] = None):
        self.api = api
        self.token = token or secrets.token_urlsafe(24)
        self.methods = api_methods(api)
        self.html = build_browser_html(api, self.token).encode("utf-8")
        self.lock = threading.Lock()  # the engine is not thread-safe
        self.httpd = ThreadingHTTPServer((HOST, port), self._make_handler())
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.url = f"http://{HOST}:{self.port}/"

    def _make_handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # keep the terminal quiet
                pass

            def _send(self, status: int, body: bytes, content_type: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, status: int, payload: Any) -> None:
                self._send(status, json.dumps(payload).encode("utf-8"), "application/json")

            def _host_ok(self) -> bool:
                return self.headers.get("Host", "") in (f"{HOST}:{server.port}", f"localhost:{server.port}")

            def do_GET(self):
                if not self._host_ok():
                    return self._send(403, b"Forbidden", "text/plain")
                if self.path.split("?", 1)[0] in ("/", "/index.html"):
                    return self._send(200, server.html, "text/html; charset=utf-8")
                if self.path == "/favicon.ico":
                    return self._send(204, b"", "image/x-icon")
                self._send(404, b"Not found", "text/plain")

            def do_POST(self):
                if not self._host_ok() or not secrets.compare_digest(
                    self.headers.get(TOKEN_HEADER, ""), server.token
                ):
                    return self._send_json(403, {"success": False, "error": "Forbidden"})
                if not self.path.startswith("/api/"):
                    return self._send_json(404, {"success": False, "error": "Not found"})
                method = server.methods.get(self.path[len("/api/"):])
                if method is None:
                    return self._send_json(404, {"success": False, "error": "Unknown API method"})
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                    if length > MAX_BODY_BYTES:
                        return self._send_json(413, {"success": False, "error": "Request too large"})
                    body = json.loads(self.rfile.read(length) or b"{}")
                    args = body.get("args", []) if isinstance(body, dict) else []
                    if not isinstance(args, list):
                        raise ValueError("args must be a list")
                except ValueError as exc:
                    return self._send_json(400, {"success": False, "error": f"Bad request: {exc}"})
                try:
                    with server.lock:
                        result = method(*args)
                except TypeError as exc:
                    return self._send_json(400, {"success": False, "error": f"Bad arguments: {exc}"})
                except Exception as exc:
                    return self._send_json(500, {"success": False, "error": f"{type(exc).__name__}: {exc}"})
                self._send_json(200, result)

        return Handler

    def start_in_thread(self) -> threading.Thread:
        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        return thread

    def serve_forever(self) -> None:
        self.httpd.serve_forever()

    def shutdown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def run_browser(api: TaskTimerAPI, port: int = 0, open_browser: bool = True,
                on_ready: Optional[Callable[[str], None]] = None) -> None:
    """Serve the UI until Ctrl+C / --stop. All changes are saved as they happen.
    ``on_ready(url)`` is called once the server is listening."""
    server = BrowserServer(api, port=port)
    if on_ready:
        on_ready(server.url)
    print(f"Task Timer is running at {server.url}")
    from .. import runtime

    print(f"Stop it with Ctrl+C (or {runtime.launcher_name()} --stop). Task data is saved after every action.")
    sys.stdout.flush()
    if open_browser and not webbrowser.open(server.url):
        print("Could not open a browser automatically; open the address above manually.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.httpd.server_close()
        saved = api._save_running_session()
        if saved:
            print(f"Saved the running session: {saved}", flush=True)
