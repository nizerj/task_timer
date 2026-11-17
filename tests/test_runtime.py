"""Running from source vs. as the compiled binary (tasktimer.runtime)."""

import os
import re
import stat
import subprocess
import sys

import pytest

from tasktimer import paths, runtime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_commands_from_source(monkeypatch):
    monkeypatch.setattr(runtime, "FROZEN", False)
    assert runtime.module_command("tasktimer.gui.probe", "--timeout", "5") == [
        sys.executable, "-m", "tasktimer.gui.probe", "--timeout", "5"]
    assert runtime.app_command("--cli") == [sys.executable, str(runtime.MAIN_PY), "--cli"]
    assert "PYINSTALLER_RESET_ENVIRONMENT" not in runtime.independent_env({})
    assert runtime.launcher_name() == "./run.sh"


def test_commands_in_the_binary(monkeypatch, tmp_path):
    exe = tmp_path / "tasktimer"
    monkeypatch.setattr(runtime, "FROZEN", True)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert runtime.module_command("tasktimer.notifications.popup", "--title", "T") == [
        str(exe), "--run-module", "tasktimer.notifications.popup", "--title", "T"]
    assert runtime.app_command("--detached-child") == [str(exe), "--detached-child"]
    assert runtime.independent_env({})["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    monkeypatch.chdir(tmp_path)
    assert runtime.launcher_name() == "./tasktimer"


def test_only_known_helper_modules():
    with pytest.raises(ValueError):
        runtime.module_command("os")


def test_dispatch(monkeypatch):
    from tasktimer.notifications import popup

    assert runtime.dispatch(["main.py", "--cli"]) is None
    calls = []
    monkeypatch.setattr(popup, "main", lambda argv: calls.append(argv) or 0)
    assert runtime.dispatch(["tasktimer", "--run-module", "tasktimer.notifications.popup", "--title", "T"]) == 0
    assert calls == [["--title", "T"]]
    assert runtime.dispatch(["tasktimer", "--run-module", "os"]) == 2


def test_main_py_dispatches_helper_modules():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "main.py"), "--run-module", "nonsense"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 2 and "unknown helper module" in r.stderr


def test_binary_keeps_data_next_to_itself(monkeypatch, tmp_path):
    exe_dir = tmp_path / "apps"
    exe_dir.mkdir()
    monkeypatch.setattr(runtime, "FROZEN", True)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "tasktimer"))
    assert paths._app_home() == exe_dir


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs a non-writable folder")
def test_binary_in_a_read_only_folder_uses_the_user_data_folder(monkeypatch, tmp_path):
    exe_dir = tmp_path / "system"
    exe_dir.mkdir()
    exe_dir.chmod(stat.S_IRUSR | stat.S_IXUSR)
    monkeypatch.setattr(runtime, "FROZEN", True)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "tasktimer"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    try:
        assert paths._app_home() == tmp_path / "xdg" / "TaskTimer"
    finally:
        exe_dir.chmod(stat.S_IRWXU)


def test_build_spec_lists_every_helper_module():
    """Helper modules are started by name, so PyInstaller only bundles them if
    the spec names them; a new helper must be added there too."""
    with open(os.path.join(ROOT, "packaging", "tasktimer.spec"), encoding="utf-8") as f:
        spec = f.read()
    hidden = set(re.findall(r'"(tasktimer\.[\w.]+)"', spec))
    assert runtime.HELPER_MODULES <= hidden


def test_build_spec_bundles_the_runtime_files():
    with open(os.path.join(ROOT, "packaging", "tasktimer.spec"), encoding="utf-8") as f:
        spec = f.read()
    for needed in ('"tasktimer", "gui", "web"', '"samples"', 'collect_data_files("webview", subdir="js")'):
        assert needed in spec
