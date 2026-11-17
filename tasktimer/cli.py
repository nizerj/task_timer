"""Command-line entry point: parses arguments and launches the UI or a command."""

import argparse
import os
import shlex
import sys
import webbrowser
from typing import List, Optional

from . import instance, paths, runtime
from .engine import TaskTimerEngine
from .storage import StorageManager


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Multi-Task Time Tracker with pywebview GUI, CSV and ODS export.")
    parser.add_argument("--data-dir", type=str, default=None,
                        help="Folder for the task files, graph data, settings and log (default: data/ in the project)")
    parser.add_argument("--cli", action="store_true", help="Launch in CLI demonstration mode without opening pywebview window")
    parser.add_argument("--debug", action="store_true", help="Enable webview debugging tools")
    parser.add_argument(
        "--ui", choices=("auto", "window", "browser"), default="auto",
        help="How to show the app: native window, web browser, or auto (window if available, else browser)",
    )
    parser.add_argument("--port", type=int, default=0, help="Browser mode: port on 127.0.0.1 (default: any free port)")
    parser.add_argument("--no-browser", action="store_true", help="Browser mode: only print the address, don't open a browser")
    parser.add_argument("--diagnose", action="store_true", help="Explain whether/why the desktop window works on this machine")
    parser.add_argument("--detach", action="store_true",
                        help="Run in the background: closing the terminal does not close the app "
                             "(run.sh and the compiled binary do this by default)")
    parser.add_argument("--foreground", action="store_true", help="Stay attached to the terminal (overrides --detach)")
    parser.add_argument("--stop", action="store_true", help="Stop the app running on this data folder")
    parser.add_argument("--status", action="store_true", help="Show whether the app is running on this data folder")
    parser.add_argument("--test-notification", action="store_true", help="Send a test desktop notification and report how")
    parser.add_argument("--demo", action="store_true",
                        help="Run on a fresh copy of the sample data (samples/ -> demo_data/; data/ is not touched)")
    # internal: set on the background process started by --detach
    parser.add_argument("--detached-child", action="store_true", help=argparse.SUPPRESS)
    return parser


def run_cli_check(data_dir: Optional[str] = None) -> None:
    """Initialise storage and print a short summary (no window)."""
    storage = StorageManager(data_dir=data_dir)
    engine = TaskTimerEngine(storage=storage)
    state = engine.get_state()
    print("Storage initialized at:", storage.data_dir)
    print("Active tasks:", len(state["active_tasks"]))
    print("Ended tasks:", len(state["ended_tasks"]))


def test_notification() -> int:
    from .notifications import available_methods, send_notification

    methods = [name for name, _ in available_methods()]
    print("Notification methods on this system:", ", ".join(methods) or "none")
    sent, detail = send_notification("Task Timer", "Test notification: notifications work.")
    print(f"Sent via {detail}." if sent else f"Could not send a notification: {detail}")
    return 0 if sent else 1


def print_status(data_dir: str) -> int:
    info = instance.running_instance(data_dir)
    if info is None:
        print(f"Task Timer is not running (data folder: {data_dir}).")
        return 1
    print(f"Task Timer is running (pid {info.get('pid', '?')}, {info.get('mode', 'unknown')} mode, "
          f"since {info.get('started', '?')}).")
    if info.get("url"):
        print(f"Address: {info['url']}")
    print(f"Log: {instance.log_path(data_dir)}")
    return 0


def run_command(args: argparse.Namespace, *extra: str) -> str:
    """The ./run.sh (or binary) command for the same data folder, e.g. to stop it."""
    parts = [runtime.launcher_name()]
    if getattr(args, "demo", False):
        parts.append("--demo")
    elif args.data_dir:
        parts += ["--data-dir", shlex.quote(args.data_dir)]
    return " ".join(parts + list(extra))


def already_running(info: dict, open_browser: bool, args: Optional[argparse.Namespace] = None) -> None:
    pid = info.get("pid", "?")
    if info.get("mode") == "browser" and info.get("url"):
        print(f"Task Timer is already running (pid {pid}) at {info['url']}")
        if open_browser:
            webbrowser.open(info["url"])
    else:
        print(f"Task Timer is already running (pid {pid}); its window is open.")
    if args is not None:
        print(f"To restart it: {run_command(args, '--stop')}, then {run_command(args)}")


def start_detached(args: argparse.Namespace, data_dir: str) -> int:
    argv = runtime.app_command("--detached-child", "--data-dir", data_dir, "--ui", args.ui)
    if args.port:
        argv += ["--port", str(args.port)]
    if args.no_browser:
        argv.append("--no-browser")
    if args.debug:
        argv.append("--debug")

    proc = instance.spawn_detached(argv, data_dir)
    outcome, info = instance.wait_until_started(proc, data_dir)
    log = instance.log_path(data_dir)
    if outcome == "exited":
        print("Task Timer stopped right after starting. Its log says:")
        try:
            print("".join(open(log, encoding="utf-8").readlines()[-20:]).rstrip())
        except OSError:
            pass
        return 1
    where = f" at {info['url']}" if info.get("url") else ""
    pid = info.get("pid", proc.pid)
    if outcome == "running":
        print(f"Task Timer is running in the background{where} (pid {pid}).")
    else:
        print(f"Task Timer is starting in the background (pid {pid}); its window appears in a moment.")
    print(f"You can close this terminal. Stop it with: {run_command(args, '--stop')}")
    print(f"Log: {log}")
    return 0


def move_files_from_old_location(data_dir: str) -> None:
    """Older versions kept the data next to the code; move it into data/."""
    if runtime.FROZEN:
        return
    old_dir = str(paths.PROJECT_ROOT)
    if not any(os.path.isfile(os.path.join(old_dir, n)) for n in paths.LEGACY_FILES):
        return
    if instance.running_instance(old_dir) is not None:
        print("Stopping the Task Timer that runs from the old data location ...")
        print(instance.stop_instance(old_dir))
    moved, left = paths.migrate_legacy_files(paths.PROJECT_ROOT, data_dir)
    if moved:
        print(f"Moved {', '.join(moved)} into {data_dir}")
    if left:
        print(f"Note: {', '.join(left)} in {old_dir} were not moved because {data_dir} already has them.")


def main(argv: Optional[List[str]] = None) -> None:
    args = build_parser().parse_args(argv)
    if args.demo:
        from . import demo

        args.data_dir = str(demo.DEMO_DIR)
    data_dir = os.path.abspath(args.data_dir or paths.default_data_dir())
    os.makedirs(data_dir, exist_ok=True)  # fresh install: nothing has created it yet
    if args.data_dir is None:
        move_files_from_old_location(data_dir)

    if args.cli:
        run_cli_check(data_dir=data_dir)
        sys.exit(0)

    if args.diagnose:
        from .gui import diagnose

        sys.exit(diagnose.report())

    if args.test_notification:
        sys.exit(test_notification())

    if args.stop:
        print(instance.stop_instance(data_dir))
        sys.exit(0)

    if args.status:
        sys.exit(print_status(data_dir))

    info = instance.running_instance(data_dir)
    if info is not None:
        already_running(info, open_browser=not args.no_browser, args=args)
        sys.exit(0)

    if args.demo:
        from . import demo

        moved = demo.prepare_demo(data_dir)
        print(f"Demo: sample data copied to {data_dir}" + (f" (dates moved {moved} days forward)" if moved else ""))

    detach = args.detach or runtime.FROZEN   # the binary behaves like ./run.sh
    if detach and not (args.foreground or args.detached_child):
        sys.exit(start_detached(args, data_dir))

    lock = instance.InstanceLock(data_dir)
    if not lock.acquire():
        already_running(instance.instance_info(data_dir) or {}, open_browser=not args.no_browser, args=args)
        sys.exit(0)

    from .gui import launch  # imported lazily: only the GUI path needs pywebview

    instance.install_stop_handler(ignore_hangup=args.detached_child)
    try:
        launch(data_dir=data_dir, ui=args.ui, debug=args.debug, port=args.port, open_browser=not args.no_browser,
               on_status=lambda mode, url=None: lock.update(mode=mode, url=url))
    except KeyboardInterrupt:
        pass
    finally:
        lock.release()
