"""One running app per data folder, running detached from the terminal.

- ``InstanceLock``: an OS file lock held for the whole life of the app, so a
  second copy can't write the same CSV/ODS files. The OS releases it when the
  process ends, even after a crash, so it never goes stale.
- ``instance_info`` / ``update_info``: a small JSON file next to it with the
  pid, the UI mode and (browser mode) the address, for ``--status``/``--stop``
  and for re-opening the browser when the app is started twice.
- ``spawn_detached``: starts the app in its own session with output going to
  a log file, so closing the terminal does not close the app.
- ``stop_instance``: asks the running app to quit (SIGTERM), then forces it.
"""

import json
import os
import signal
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

LOCK_FILENAME = ".task_timer.lock"
INFO_FILENAME = ".task_timer.instance.json"
LOG_FILENAME = "task_timer.log"
# Set by spawn_detached; the started app writes it into the instance file so
# the launcher recognises it (a one-file binary's PID is its unpacking stub's,
# not the app's, so PIDs cannot be compared).
LAUNCH_ID_ENV = "TASKTIMER_LAUNCH_ID"


def _lock_file(fd: int) -> bool:
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


class InstanceLock:
    def __init__(self, data_dir: str):
        self.data_dir = os.path.abspath(data_dir)
        self.path = os.path.join(self.data_dir, LOCK_FILENAME)
        self.info_path = os.path.join(self.data_dir, INFO_FILENAME)
        self._fd: Optional[int] = None

    def acquire(self) -> bool:
        """Take the lock (non-blocking). False if another process holds it."""
        os.makedirs(self.data_dir, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        if not _lock_file(fd):
            os.close(fd)
            return False
        self._fd = fd
        self.update(pid=os.getpid(), mode="starting", url=None, started=time.strftime("%Y-%m-%d %H:%M:%S"),
                    launch_id=os.environ.get(LAUNCH_ID_ENV))
        return True

    def update(self, **fields: Any) -> None:
        """Merge ``fields`` into the instance info file."""
        info = instance_info(self.data_dir) or {}
        info.update(fields)
        tmp = self.info_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(info, f)
        os.replace(tmp, self.info_path)

    def release(self) -> None:
        if self._fd is not None:
            try:
                os.remove(self.info_path)
            except OSError:
                pass
            os.close(self._fd)  # closing releases the lock
            self._fd = None


def instance_info(data_dir: str) -> Optional[Dict[str, Any]]:
    try:
        with open(os.path.join(os.path.abspath(data_dir), INFO_FILENAME), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def running_instance(data_dir: str) -> Optional[Dict[str, Any]]:
    """Info about the app running on ``data_dir`` (``{}`` if unknown), or None."""
    probe = InstanceLock(data_dir)
    if not os.path.exists(probe.path):
        return None
    fd = os.open(probe.path, os.O_RDWR)
    try:
        if _lock_file(fd):
            return None  # nobody holds it
    finally:
        os.close(fd)  # also releases our probe lock
    return instance_info(data_dir) or {}


def log_path(data_dir: str) -> str:
    return os.path.join(os.path.abspath(data_dir), LOG_FILENAME)


def spawn_detached(argv: List[str], data_dir: str) -> subprocess.Popen:
    """Start ``argv`` detached from this terminal, logging to ``task_timer.log``.
    The new process must not depend on this one (it outlives it)."""
    os.makedirs(os.path.abspath(data_dir), exist_ok=True)  # first start: data/ may not exist yet
    log = open(log_path(data_dir), "w", encoding="utf-8")
    from . import runtime

    import uuid

    env = runtime.independent_env()
    env[LAUNCH_ID_ENV] = uuid.uuid4().hex
    kwargs: Dict[str, Any] = dict(stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, close_fds=True,
                                  env=env)
    if os.name == "nt":
        kwargs["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0x8)
                                   | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200))
        pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if argv and argv[0] == sys.executable and os.path.exists(pythonw):
            argv = [pythonw] + argv[1:]
    else:
        kwargs["start_new_session"] = True  # own session: no SIGHUP when the terminal closes
    try:
        proc = subprocess.Popen(argv, **kwargs)
        proc.launch_id = env[LAUNCH_ID_ENV]
        return proc
    finally:
        log.close()


def wait_until_started(proc: subprocess.Popen, data_dir: str, timeout: float = 90.0,
                       grace: float = 5.0) -> Tuple[str, Dict[str, Any]]:
    """After ``spawn_detached``, wait until the new app has started (taken its
    lock), then up to ``grace`` seconds for its UI mode (to show the browser
    address). Returns ``("running", info)`` with a mode, ``("starting", info)``
    if it started but its window is still coming up, or ``("exited", {})`` if
    it quit (``timeout`` covers slow first starts, e.g. unpacking a binary)."""
    launch_id = getattr(proc, "launch_id", None)

    def ours(info):
        return (launch_id is not None and info.get("launch_id") == launch_id) or info.get("pid") == proc.pid

    deadline = time.monotonic() + timeout
    started_at = None
    info: Dict[str, Any] = {}
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return "exited", {}
        info = instance_info(data_dir) or {}
        if ours(info):
            if info.get("mode") not in (None, "starting"):
                return "running", info
            started_at = started_at or time.monotonic()
            if time.monotonic() - started_at > grace:
                return "starting", info
        time.sleep(0.2)
    return "starting", info


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def stop_instance(data_dir: str, timeout: float = 20.0) -> str:
    """Stop the app running on ``data_dir`` (it saves a running session
    first). Returns a message."""
    info = running_instance(data_dir)
    if info is None:
        return "Task Timer is not running."
    pid = info.get("pid")
    if not pid:
        return "Task Timer seems to be running, but its process id is unknown."
    if os.name == "nt":
        # Without /F, taskkill asks the windows to close (the session is saved).
        subprocess.run(["taskkill", "/PID", str(pid), "/T"], capture_output=True)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if running_instance(data_dir) is None:
                return f"Stopped Task Timer (pid {pid})."
            time.sleep(0.2)
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        return f"Task Timer (pid {pid}) did not quit in time and was killed."
    os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if running_instance(data_dir) is None:
            return f"Stopped Task Timer (pid {pid})."
        time.sleep(0.2)
    # Didn't quit in time: force it, including its window process
    try:
        if os.getpgid(pid) == pid:
            os.killpg(pid, signal.SIGKILL)
        else:
            os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    return f"Task Timer (pid {pid}) did not quit in time and was killed."


def install_stop_handler(ignore_hangup: bool = False) -> None:
    """Make SIGTERM (``--stop``) behave like Ctrl+C so the app shuts down cleanly.
    The background process also ignores SIGHUP (terminal closed)."""
    if os.name == "nt":
        return

    def handler(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, handler)
    if ignore_hangup:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
