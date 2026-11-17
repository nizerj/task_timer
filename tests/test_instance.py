"""Single instance per data folder, detaching, and stopping."""

import os
import subprocess
import sys
import textwrap
import time

import pytest

from tasktimer import instance

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX process handling")

HOLDER = textwrap.dedent("""
    import sys, time
    sys.path.insert(0, {root!r})
    from tasktimer import instance
    lock = instance.InstanceLock({data!r})
    assert lock.acquire()
    lock.update(mode="browser", url="http://127.0.0.1:1/")
    instance.install_stop_handler()
    try:
        print("locked", flush=True)  # inside try: the test may stop us right after reading this
        time.sleep(60)
    except KeyboardInterrupt:
        print("clean stop", flush=True)
    finally:
        lock.release()
""")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def start_holder(data_dir):
    proc = subprocess.Popen([sys.executable, "-c", HOLDER.format(root=ROOT, data=data_dir)],
                            stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "locked"
    return proc


def test_lock_is_exclusive_and_released(temp_dir):
    a = instance.InstanceLock(temp_dir)
    assert a.acquire()
    assert not instance.InstanceLock(temp_dir).acquire()
    assert instance.running_instance(temp_dir)["pid"] == os.getpid()
    a.release()
    assert instance.running_instance(temp_dir) is None
    b = instance.InstanceLock(temp_dir)
    assert b.acquire()
    b.release()


def test_lock_from_other_process_and_stop(temp_dir):
    proc = start_holder(temp_dir)
    info = instance.running_instance(temp_dir)
    assert info["pid"] == proc.pid and info["mode"] == "browser"
    assert "Stopped" in instance.stop_instance(temp_dir)
    assert proc.wait(5) == 0
    assert proc.stdout.read().strip() == "clean stop"      # SIGTERM -> clean shutdown
    assert instance.running_instance(temp_dir) is None


def test_lock_released_when_process_is_killed(temp_dir):
    proc = start_holder(temp_dir)
    proc.kill()
    proc.wait()
    assert instance.running_instance(temp_dir) is None      # no stale lock


def test_stop_forces_a_process_that_ignores_sigterm(temp_dir):
    code = HOLDER.replace("instance.install_stop_handler()",
                          "import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN)")
    proc = subprocess.Popen([sys.executable, "-c", code.format(root=ROOT, data=temp_dir)],
                            stdout=subprocess.PIPE, text=True, start_new_session=True)
    assert proc.stdout.readline().strip() == "locked"
    msg = instance.stop_instance(temp_dir, timeout=1)
    assert "killed" in msg
    proc.wait(5)
    assert instance.running_instance(temp_dir) is None


def test_spawn_detached_survives_in_own_session(temp_dir):
    script = "import os, time; print('pgid', os.getpgid(0) == os.getpid(), flush=True); time.sleep(30)"
    proc = instance.spawn_detached([sys.executable, "-c", script], temp_dir)
    try:
        deadline = time.time() + 10
        log = instance.log_path(temp_dir)
        while time.time() < deadline and "pgid" not in open(log).read():
            time.sleep(0.1)
        assert "pgid True" in open(log).read()                 # own session/process group
        assert os.getsid(proc.pid) == proc.pid                  # not tied to our terminal
    finally:
        proc.kill()
        proc.wait()


def test_wait_until_started(temp_dir):
    proc = start_holder(temp_dir)
    try:
        outcome, info = instance.wait_until_started(proc, temp_dir, timeout=5)
        assert outcome == "running" and info["url"] == "http://127.0.0.1:1/"
    finally:
        proc.kill()
        proc.wait()
    quick = subprocess.Popen([sys.executable, "-c", "pass"])
    assert instance.wait_until_started(quick, temp_dir, timeout=5)[0] == "exited"


def test_spawn_detached_creates_a_missing_data_folder(tmp_path):
    """Fresh install: data/ does not exist yet when the app is first started."""
    data_dir = tmp_path / "fresh" / "data"
    proc = instance.spawn_detached([sys.executable, "-c", "print('started')"], str(data_dir))
    proc.wait(10)
    with open(instance.log_path(str(data_dir))) as f:
        assert f.read().strip() == "started"


def test_wait_until_started_recognises_the_app_by_launch_id(temp_dir):
    """A one-file binary reports the PID of its Python process, not of the
    process we started; the launch id still identifies it."""
    script = textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {ROOT!r})
        from tasktimer import instance
        lock = instance.InstanceLock({temp_dir!r})
        assert lock.acquire()
        info = instance.instance_info({temp_dir!r}); info["pid"] = 1; lock.update(pid=1)   # "another" PID
        lock.update(mode="browser", url="http://127.0.0.1:9/")
        time.sleep(30)
    """)
    proc = instance.spawn_detached([sys.executable, "-c", script], temp_dir)
    try:
        outcome, info = instance.wait_until_started(proc, temp_dir, timeout=10)
        assert outcome == "running" and info["launch_id"] == proc.launch_id and info["pid"] == 1
    finally:
        proc.kill()
        proc.wait()


def test_wait_returns_soon_after_the_app_started(temp_dir):
    """The terminal comes back once the app runs, not when its window is up."""
    code = HOLDER.replace('lock.update(mode="browser", url="http://127.0.0.1:1/")', "")  # stays "starting"
    proc = instance.spawn_detached([sys.executable, "-c", code.format(root=ROOT, data=temp_dir)], temp_dir)
    try:
        start = time.monotonic()
        outcome, info = instance.wait_until_started(proc, temp_dir, timeout=30, grace=0.5)
        assert outcome == "starting" and info["launch_id"] == proc.launch_id
        assert time.monotonic() - start < 10
    finally:
        proc.kill()
        proc.wait()
