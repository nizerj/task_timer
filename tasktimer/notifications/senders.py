"""Sending a system notification, with whatever the platform offers.

``send_notification(title, body)`` tries the methods from
``available_methods()`` in order and returns ``(sent, detail)``; ``detail``
names the method used or explains why none worked. It never raises.

Linux order: D-Bus (jeepney) -> notify-send -> gdbus -> the app's own popup.
The first three all talk to the desktop's notification service; when D-Bus
says there is none ("ServiceUnknown ... not provided by any .service files",
common on minimal VM desktops) they are skipped and the popup is used.
"""

import os
import shutil
import subprocess
import sys
from typing import Callable, List, Tuple

from .. import runtime

APP_NAME = "Task Timer"
ICON = "appointment-soon"  # freedesktop icon name; ignored where unknown
EXPIRE_MS = 10000
TIMEOUT_SECONDS = 10

Method = Tuple[str, Callable[[str, str], None]]


# ------------------------------------------------------------------ Linux/BSD


def _session_bus_address() -> str:
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    if not address and hasattr(os, "getuid"):
        path = f"/run/user/{os.getuid()}/bus"  # systemd's default location
        if os.path.exists(path):
            address = f"unix:path={path}"
    return address


def _send_jeepney(title: str, body: str) -> None:
    from jeepney import DBusAddress, new_method_call
    from jeepney.io.blocking import open_dbus_connection
    from jeepney.wrappers import unwrap_msg

    address = _session_bus_address()
    if not address:
        raise RuntimeError("no D-Bus session bus (DBUS_SESSION_BUS_ADDRESS is not set)")
    target = DBusAddress("/org/freedesktop/Notifications", bus_name="org.freedesktop.Notifications",
                         interface="org.freedesktop.Notifications")
    msg = new_method_call(target, "Notify", "susssasa{sv}i",
                          (APP_NAME, 0, ICON, title, body, [], {}, EXPIRE_MS))
    with open_dbus_connection(bus=address) as conn:
        unwrap_msg(conn.send_and_get_reply(msg, timeout=TIMEOUT_SECONDS))


def _run(cmd: List[str], env=None) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, env=env)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip() or f"exit code {r.returncode}")


def _send_notify_send(title: str, body: str) -> None:
    _run(["notify-send", "--app-name", APP_NAME, "--icon", ICON, "--expire-time", str(EXPIRE_MS), title, body])


def _gvariant_string(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _send_gdbus(title: str, body: str) -> None:
    _run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications",
          "--object-path", "/org/freedesktop/Notifications",
          "--method", "org.freedesktop.Notifications.Notify",
          _gvariant_string(APP_NAME), "0", _gvariant_string(ICON), _gvariant_string(title),
          _gvariant_string(body), "[]", "{}", str(EXPIRE_MS)])


# -------------------------------------------------------------- macOS/Windows
# Title and body are passed through environment variables, never spliced
# into the script text, so task names cannot break (or inject into) it.


def _send_osascript(title: str, body: str) -> None:
    _run(["osascript", "-e",
          'display notification (system attribute "TT_BODY") with title (system attribute "TT_TITLE")'],
         env={**os.environ, "TT_TITLE": title, "TT_BODY": body})


_POWERSHELL_SCRIPT = (
    "Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
    "$n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information; "
    "$n.Visible = $true; $n.ShowBalloonTip(10000, $env:TT_TITLE, $env:TT_BODY, 'Info'); "
    "Start-Sleep -Seconds 10; $n.Dispose()"
)


def _send_powershell(title: str, body: str) -> None:
    # The balloon must stay alive ~10 s, so don't wait for it.
    subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                      "-Command", _POWERSHELL_SCRIPT],
                     env={**os.environ, "TT_TITLE": title, "TT_BODY": body},
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# ---------------------------------------------------------------- own popup

POPUP_START_TIMEOUT = 15


def _has_display() -> bool:
    if sys.platform in ("win32", "darwin"):
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _send_popup(title: str, body: str) -> None:
    """Show the app's own popup in a separate process (it stays ~10 s)."""
    if not _has_display():
        raise RuntimeError("no display")
    proc = subprocess.Popen(
        runtime.module_command("tasktimer.notifications.popup", "--title", title, "--body", body),
        cwd=str(runtime.SOURCE_ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        bufsize=0, start_new_session=(os.name != "nt"),
    )
    # Wait until it is on screen (or failed); then leave it running on its own.
    # Unbuffered byte reads: a text-mode reader would wait for the popup to exit.
    import threading

    shown = threading.Event()

    def watch():
        while True:
            line = proc.stdout.readline()
            if not line:
                return
            if line.strip() == b"POPUP_SHOWN":
                shown.set()
                return

    t = threading.Thread(target=watch, daemon=True)
    t.start()
    t.join(POPUP_START_TIMEOUT)
    if not shown.is_set():
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        err = proc.stderr.read().decode("utf-8", "replace").strip()
        lines = [l for l in err.splitlines() if "XDG_RUNTIME_DIR" not in l]
        raise RuntimeError(lines[-1] if lines else "the popup did not appear")


# ------------------------------------------------------------------- choosing

_NO_SERVICE_MARKERS = ("ServiceUnknown", "not provided by any .service files", "no D-Bus session bus")
_BUS_METHODS = {"d-bus", "notify-send", "gdbus"}


def _has_jeepney() -> bool:
    try:
        import jeepney  # noqa: F401
    except ImportError:
        return False
    return True


def available_methods() -> List[Method]:
    if sys.platform == "win32":
        return [("powershell", _send_powershell)] if shutil.which("powershell") else []
    if sys.platform == "darwin":
        return [("osascript", _send_osascript)] if shutil.which("osascript") else []
    methods: List[Method] = []
    if _has_jeepney():
        methods.append(("d-bus", _send_jeepney))
    if shutil.which("notify-send"):
        methods.append(("notify-send", _send_notify_send))
    if shutil.which("gdbus"):
        methods.append(("gdbus", _send_gdbus))
    if _has_display():
        methods.append(("popup", _send_popup))
    return methods


def send_notification(title: str, body: str) -> Tuple[bool, str]:
    methods = available_methods()
    if not methods:
        return False, "no notification method available on this system"
    errors = []
    no_service = False
    for name, send in methods:
        if no_service and name in _BUS_METHODS:
            continue  # same bus, same missing service
        try:
            send(title, body)
            return True, name
        except Exception as exc:  # any failure: try the next method
            message = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
            errors.append(f"{name}: {message}")
            if name in _BUS_METHODS and any(m in str(exc) for m in _NO_SERVICE_MARKERS):
                no_service = True
    return False, "; ".join(errors)
