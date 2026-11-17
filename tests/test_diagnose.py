"""The --diagnose report and the window check used by setup."""

import subprocess

import pytest

from tasktimer.gui import backend, diagnose


@pytest.fixture
def linux(monkeypatch, tmp_path):
    monkeypatch.setattr(backend, "needs_probe", lambda: True)
    monkeypatch.setattr(backend, "webview_installed", lambda: True)
    monkeypatch.setattr(backend, "_CACHE_FILE", tmp_path / "window.json")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)


def probes(monkeypatch, results):
    seen = []

    def fake(env, timeout):
        seen.append(env)
        return results[len(seen) - 1]

    monkeypatch.setattr(backend, "probe_window_verbose", fake)
    return seen


def test_check_reports_first_working_settings(linux, monkeypatch, capsys):
    probes(monkeypatch, [(False, "renderer crashed", "full output"), (True, "PROBE_OK qt", "")])
    assert diagnose.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert out.strip().endswith("WINDOW_OK software-rendering")
    assert backend.load_working_config() == "software-rendering"


def test_check_failure(linux, monkeypatch, capsys):
    probes(monkeypatch, [(False, "a", ""), (False, "b", "")])
    assert diagnose.main(["--check"]) == 1
    assert capsys.readouterr().out.strip().endswith("WINDOW_FAILED")


def test_report_shows_facts_and_full_output(linux, monkeypatch, capsys):
    probes(monkeypatch, [(False, "Running as root without --no-sandbox is not supported.", "line1\nline2"),
                         (False, "still broken", "")])
    monkeypatch.setattr(diagnose, "qt_binaries", lambda: [])
    assert diagnose.report() == 1
    out = capsys.readouterr().out
    for expected in ("OS:", "Python:", "Packages:", "DISPLAY", "[standard]", "[software-rendering]",
                     "FAILED: Running as root", "| line2", "Result: the window does not work"):
        assert expected in out, expected


def test_report_success(linux, monkeypatch, capsys):
    probes(monkeypatch, [(True, "PROBE_OK qt", ""), (True, "PROBE_OK qt", "")])
    monkeypatch.setattr(diagnose, "qt_binaries", lambda: [])
    assert diagnose.report() == 0
    assert "works with the 'standard' settings" in capsys.readouterr().out


def test_missing_libraries_from_ldd(monkeypatch, tmp_path):
    lib = tmp_path / "libqxcb.so"
    ldd_output = ("\tlibxcb.so.1 => /usr/lib/libxcb.so.1 (0x1)\n"
                  "\tlibxcb-cursor.so.0 => not found\n")
    monkeypatch.setattr(diagnose.shutil, "which", lambda name: "/usr/bin/ldd")
    monkeypatch.setattr(diagnose.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=ldd_output, stderr=""))
    assert diagnose.missing_libraries([lib]) == ["libxcb-cursor.so.0  (needed by libqxcb.so)"]


def test_cli_diagnose_flag(monkeypatch):
    from tasktimer import cli

    monkeypatch.setattr(diagnose, "report", lambda: 7)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--diagnose"])
    assert exc.value.code == 7
