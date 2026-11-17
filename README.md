# Multi-Task Time Tracker

A desktop task timing application built with Python (`pywebview`, `odfpy`, and standard library CSV). It allows tracking time across multiple tasks concurrently, auto-recording sessions when switching between tasks, and synchronizing data across CSV (used for internal data retrieval) and ODS (for spreadsheets).

## Features
- **Concurrent Task Tracking**:
  - Add tasks dynamically by name, with an optional task code.
  - Keep track of accumulated time across each task.
  - Active tasks selection carousel displaying live total accumulated times and status indicators (IDLE, RUNNING, PAUSED).
- **Single-Line Task Sheet Layout**:
  - Each task occupies a single line in both CSV and ODS.
  - Column 1: `Task Name` (ID removed).
  - Column 2: `Task Code` (letters and/or digits, e.g. `AB12` or `00417`; may be empty).
  - Column 3: `Date Started` (format `YYYY-MM-DD`, date only).
  - Column 4: `Date Ended` (format `YYYY-MM-DD`, blank while active).
  - Column 5: `Total Time` (formatted as `HH:MM:SS`).
  - Column 6: `Status` (`ACTIVE` or `ENDED`).
  - Column 7+: Every new session worked on the task occupies the next column across that line (`Session 1`, `Session 2`, etc.).
  - New tasks go down a line.
  - `ENDED` tasks go to the end of the sheet, skipping one blank line after the last active task, ordered by ended date.
  - Files from before the `Task Code` column still load; they are rewritten in this layout on the next save.
- **Editing Tasks**:
  - Right-click a task card, or any row of the preview table (ended tasks too), and choose
    *Edit name…* or *Edit code…*. Codes may contain only letters and digits (max. 32) and are always
    kept as text, so leading zeros are never lost.
- **Graph View** (the *Graphs* tab):
  - Hours worked and expected payment per **day** (last 14), **week** (last 12, Monday–Sunday) or
    **month** (last 12), as bars stacked by task, plus an expected-payment table per task.
    The running session is included live. A session counts for the day it started.
  - The numbers at the top count the **last 7 days** (day view), the **last 4 weeks** (week view) or
    the **last 12 months** (month view); the counted columns are highlighted.
  - **Click columns** in either chart to count exactly those days/weeks/months instead (click again to
    remove one). **Click anywhere else** to go back to the default. The all-time payment never changes.
- **Pay Rates** (per task, set when adding it or via right-click → *Edit pay rate…*):
  - **Flat rate**: paid once for the first hour (earned as soon as any time is worked).
  - **Hour rate**: for every hour after the first, pro rata.
  - **Max payable hours**: hours beyond this limit are still tracked but not paid. Empty = no limit.
  - The last pay setting entered becomes the default for the next new task (pre-filled in the form);
    entering a different one makes that the new default.
  - Example: flat 50, hour rate 20, limit 10 h → 2.5 h worked = 50 + 1.5 × 20 = 80; 12 h worked = 50 + 9 × 20 = 230.
    For pure hourly billing set the flat rate equal to the hour rate.
- **Hourly Notifications**:
  - A desktop notification after every full hour of a running session ("1 hour done", "2 hours done", ...),
    with the task name, code and total. Paused time doesn't count; Record/Done/switching start a new session.
  - The **Do not disturb** button in the header switches them off and on (remembered across restarts).
    Reminders skipped while it is on are not sent later.
  - The interval can be changed with `"reminder_interval_minutes"` in `task_timer_settings.json`.
  - Check that notifications reach your desktop with `./run.sh --test-notification`.
  - Desktops without a notification service (e.g. minimal VM desktops: "The name
    org.freedesktop.Notifications was not provided by any .service files") get the app's own popup in
    the top-right corner instead.
- **Runs in the Background**:
  - `./run.sh` starts the app detached from the terminal: closing the terminal leaves it running.
    Output goes to `data/task_timer.log`. `./run.sh --stop` stops it, `./run.sh --status` shows whether it runs.
  - A running or paused session is **saved before the app closes**: when the window is closed, on
    `./run.sh --stop`, Ctrl+C, logout or shutdown.
  - Only one copy runs per data folder. Starting it again re-opens the browser page (browser mode)
    or tells you it is already running.
- **Automated Task Switching**:
  - Selecting another task automatically records the active task's session, stops it, and immediately starts timing the newly selected task.
- **Precision Timing & Controls**:
  - Start, pause, and resume timers seamlessly.
  - "Record (Stop)" button records elapsed time directly into storage and halts the timer.
- **Done Task Workflow**:
  - "Done" button asks for confirmation before finishing a task.
  - Upon confirmation, remaining active time is recorded, status is set to `ENDED`, and the task is moved from the active carousel to the ended section.
- **Data Files** (all in the `data/` folder, away from the code; `--data-dir` chooses another folder;
  files from older versions next to the code are moved there automatically):
  - `task_records.csv`: Primary source of truth for loading and retrieving state on application startup.
  - `task_records.ods`: Formatted OpenDocument Spreadsheet document generated and updated alongside CSV
    (its Tasks sheet has an extra **Total Time (decimal)** column after Total Time, e.g. 06:16:00 → 6.27):
    real date cells (`YYYY-MM-DD`), duration cells (`[HH]:MM:SS`, so they can be summed and show
    totals over 24 h), task codes as text, columns sized to their content, a styled and frozen header row,
    ended tasks greyed out, and printing scaled to one page width (landscape).
  - `graph_data.csv` (also the **Graph Data** tab of the ODS file): two tables: one row per task with its
    pay rate, hours, payable hours and expected payment; one row per recorded session with date, start,
    end, duration, hours and payment. Rows are linked to tasks by name, code and start date. Sessions
    recorded before dates were kept are listed as "imported" with the task's start date.
  - `task_timer_settings.json`: settings (do-not-disturb, reminder interval, last pay setting).

## Quick Start
```bash
./run.sh          # Linux / macOS  (Windows: run.bat)
./run.sh --stop   # stop it
```
The app runs in the background, so you can close the terminal. The first run calls `./setup.sh`, which creates a private Python environment in `.venv`
and installs everything into it. Nothing is installed system-wide, and deleting `.venv`
removes it all. Later runs start straight away. Python 3.9+ is the only prerequisite.
(If you get "Permission denied", e.g. after unzipping, use `bash run.sh` or run `chmod +x *.sh` once.)

```bash
./run.sh --status               # is it running? (pid, mode, address, log file)
./run.sh --foreground           # stay attached to the terminal; Ctrl+C stops it
./run.sh --test-notification    # send a test desktop notification
./run.sh --ui browser           # use the web browser instead of a desktop window
./run.sh --data-dir /tmp/try    # keep the data files somewhere else (default: ./data)
./run.sh --cli                  # print a summary without opening the UI
./run.sh --diagnose             # explain why the window does or doesn't open on this machine
./run.sh --demo                 # try everything on sample data (see "Sample Data" below)
./build_binary.sh               # compile a standalone executable (see "Standalone Binary" below)
./run_tests.sh                  # run the test suite (uses .venv)
```

## Standalone Binary
`./build_binary.sh` compiles everything (Python, the app, the web UI, the sample data and the Qt window
backend) into one executable with PyInstaller:
```bash
./build_binary.sh            # -> dist/tasktimer             one file, ~135 MB
./build_binary.sh --onedir   # -> dist/tasktimer-app/        a folder with dist/tasktimer-app/tasktimer, ~355 MB
```
It uses `.venv` (running `./setup.sh` first if needed) and installs PyInstaller (`requirements-build.txt`) from
the same place as setup: your PyPI mirror, or `./wheelhouse` (`prepare_offline_install.sh` includes it).

Using it: copy the file (or the folder) anywhere and run it. It works like `./run.sh`: it starts in
the background, and takes the same options (`--stop`, `--status`, `--demo`, `--ui browser`, `--diagnose`, ...).
Its data goes to a `data/` folder next to the executable (or `~/.local/share/TaskTimer/data` if that
folder is not writable).

- **Single file or folder?** The single file unpacks itself (~340 MB) to a temporary folder on every start,
  so the window takes about 20–30 s to appear. The folder version starts in about 4 s. Both behave the same.
- **Requirements on the target machine (Linux):** glibc 2.17 or newer (any current distribution) and the
  usual desktop libraries (X11/xcb, fontconfig, D-Bus, NSS). The same ones running from source needs; they are
  deliberately not bundled, because copies from the build machine can clash with the target's graphics drivers.
- **Platform:** PyInstaller builds for the system it runs on. Build on Linux for Linux; for Windows or macOS run
  `python scripts/build_binary.py` inside the venv on that system (not tested).
- The bundled Qt is the one setup installed (Qt 5 on x86_64).

## Sample Data
`samples/` holds two filled files for testing: `task_records.csv` (tasks) and `graph_data.csv` (work:
pay rates and dated sessions). They cover six weeks of weekday work ending Friday 2026-11-13, with
task codes of every kind (`FIN2024Q3`, `00417`, `2031`, none), all pay variants (flat + hourly, pure
hourly, fixed fee, unpaid, a task far beyond its hour limit), and active and ended tasks.

- `./run.sh --demo` copies them into `demo_data/` (your `data/` is not touched), moves all dates forward
  by whole weeks so the work ends this week, and starts the app there. Each `--demo` start resets the
  demo; stop it with `./run.sh --demo --stop`.
- To use them as your own starting data, copy both files into `data/` (don't point `--data-dir` at
  `samples/`: the app would change the sample files).
- They are generated by `python3 scripts/make_sample_data.py` with the app's own engine, so they always
  have the current file format (a test checks that they are up to date).

## Setup Details (`./setup.sh`, Windows: `setup.bat`)
| Option | Meaning |
|---|---|
| *(none)* | Install from the package index pip is configured for (`PIP_INDEX_URL`, `pip.conf`/`pip.ini`). A machine set up for a PyPI mirror needs nothing extra. |
| `--index-url URL` | Use this PyPI mirror (e.g. `https://nexus.example/repository/pypi/simple`). |
| `--wheelhouse DIR` | Install fully offline from a folder of wheels. A `./wheelhouse` folder is used automatically. |
| `--recreate` | Delete and rebuild `.venv`. |
| `--backend qt5\|qt6\|none` | Linux window backend (default: the first one that works). |
| `TASKTIMER_VENV=/tmp/tt-venv ./run.sh` | Put the environment somewhere else, e.g. a temporary folder. |

What setup does:
1. Creates the virtual environment. If the system Python has no `ensurepip` (Debian/Ubuntu without
   the `python3-venv` package), it still works: pip is fetched from the configured mirror or a
   wheelhouse and installed into the environment.
2. Installs `requirements.txt`.
3. **Linux only:** installs a window backend for pywebview and tests it by opening a hidden window.
   Plain `pip install pywebview` has no backend on Linux ("You must have either QT or GTK").
   GTK needs system packages, so Qt is installed from PyPI instead: Qt 5 first (works with the libraries
   a normal desktop has), then Qt 6 (which also needs the system library `libxcb-cursor0` on X11).
   Windows (Edge WebView2) and macOS (WebKit) need nothing extra.
4. If no backend works, the app uses **browser mode**: it serves the same page on `127.0.0.1`
   and opens the default web browser. This needs no GUI libraries at all.

### Machines without a PyPI mirror
On a machine with internet or mirror access **of the same OS, CPU type and Python version**:
```bash
./prepare_offline_install.sh    # creates ./wheelhouse (~360 MB on Linux, both Qt backends)
```
Copy the whole folder (including `wheelhouse/`) to the offline machine and run `./setup.sh`.

## UI Modes
`./run.sh --ui auto|window|browser` (default `auto`):
- `window`: native desktop window (pywebview).
- `browser`: local server on `127.0.0.1` plus the system browser (`--port N`, `--no-browser` to only print
  the address). Stop it with Ctrl+C; data is saved after every action. Only this computer can connect,
  and API calls need a random per-run token.
- `auto`: the window if it works, otherwise the browser. On Linux the window runs in a child process
  that reports when the page is up. A broken Qt/Chromium aborts instead of raising an error, so if
  the child crashes or hangs before that point, the window is retried with safer settings, then the
  browser is used. The settings that worked are remembered for the next start.

Window settings tried on Linux (`tasktimer/gui/backend.py`):
1. **standard**: Chromium's sandbox is turned off (`QTWEBENGINE_DISABLE_SANDBOX=1`). It cannot start
   as root, nor on Ubuntu 23.10+/24.04 for pip-installed Qt (AppArmor blocks user namespaces). The
   window only shows this app's own local page, so the sandbox protects nothing here.
2. **software-rendering**: additionally no GPU (`--disable-gpu`), for VMs with broken 3D drivers.
3. **x11-software-rendering** (Wayland sessions only): additionally Qt through XWayland.

Variables you set yourself (e.g. `QTWEBENGINE_CHROMIUM_FLAGS`) are kept.

## Troubleshooting
- **The app opens in the browser instead of a window.** The terminal shows the reason. For the
  full picture run
  ```bash
  ./run.sh --diagnose
  ```
  It lists the OS, user, display, sandbox restrictions, installed Qt packages, **missing system
  libraries**, and the result of a test window for each group of settings, with its output.
  Typical causes:
  - `libxcb-cursor.so.0 ... needed`: Qt 6 needs the system package `libxcb-cursor0`.
    Either install it, or use Qt 5: `./setup.sh --backend qt5`.
  - `error while loading shared libraries: libXYZ.so`: another system library is missing (the report lists them).
  - `could not connect to display`: no graphical session (e.g. over SSH).
- **After installing a missing system library**, just start `./run.sh` again. Each start tests the
  window, and setup keeps a backend installed even when its test failed. If setup ran with an older
  version of these scripts (which removed Qt after a failed test), `./run.sh` reruns setup
  automatically; you can also run `./setup.sh` yourself.
- **No notifications.** Run `./run.sh --test-notification`: it lists the methods found (Linux: D-Bus via
  `jeepney`, `notify-send`, `gdbus`, then the app's own popup) and which one worked. Notifications need a desktop session
  with a notification service (standard on GNOME/KDE/XFCE); `--diagnose` also shows whether a D-Bus session
  bus was found. Also check that *Do not disturb* is off.
- **Installation fails.** Check which index pip uses (printed at the start of setup). For a mirror, set
  `PIP_INDEX_URL` or use `--index-url`. A custom CA certificate is set with `PIP_CERT` / `cert =` in pip.conf.
- **The window takes long to appear the first time.** The web engine builds its caches on the first start
  (up to ~30 s in a slow VM); later starts take a few seconds.

## Running Verification Tests
```bash
./run_tests.sh                                # all tests (uses .venv if present)
./run_tests.sh -k engine                      # extra arguments are passed to pytest
python3 -m pytest -v tests/test_task_timer.py # original end-to-end tests only
```
The tests need neither a display nor a window backend, and never open a window.

## Project Structure
```
main.py                     Entry point (python3 main.py ...)
tasktimer/
  timeutils.py              HH:MM:SS formatting/parsing, date helpers
  models.py                 Task record: creation, adding sessions, UI snapshot
  stopwatch.py              Start / pause / resume timing of one session
  engine.py                 Task management: add, switch, record, done, state
  storage/
    __init__.py             StorageManager: ties layout + file formats together
    layout.py               Sheet layout (columns, blank line, ended ordering)
    graph_layout.py         Graph data tables (graph_data.csv / "Graph Data" tab)
    csv_store.py            CSV read/write
    ods_store.py            ODS write
  gui/
    launcher.py             Picks window or browser mode
    window.py               Native pywebview window
    browser.py              Browser mode: local server + system browser (fallback)
    window_child.py         Runs the window in a child process (Linux auto mode)
    backend.py              Window settings, failure analysis, test-window probe
    probe.py / diagnose.py  Hidden test window / the --diagnose report
    api.py                  TaskTimerAPI: Python methods callable from JavaScript
    assets.py               Builds the page, inlining the CSS/JS from web/
    web/
      index.html            Page markup
      styles.css            Styles
      js/state.js           UI state + applyState()
      js/api.js             callApi() bridge to Python, state refresh
      js/render.js          Rendering of cards, stopwatch, sheet preview
      js/actions.js         Button / form handlers, Done dialog, Do-not-disturb toggle
      js/edit.js            Right-click menu and Edit Task dialog
      js/graphs.js          Graphs page (SVG bar charts, payment table)
      js/app.js             Startup and polling (must be loaded last)
  notifications/
    senders.py              Sends a desktop notification (D-Bus, notify-send, gdbus, macOS, Windows, popup)
    popup.py                The app's own notification popup (Qt or tkinter)
    reminder.py             Hourly reminder logic + background check
  pay.py                    Pay rates: parsing, payment per session (flat / hourly / limit)
  reports.py                Graph data: hours and payment per day / week / month
  paths.py                  Default data folder (data/) and moving old files there
  shutdown.py               Saves the session on --stop even while the window's event loop runs
  runtime.py                Source vs. compiled binary: how helper processes and the app are started
  instance.py               One instance per data folder, detaching, --stop/--status
  storage/settings_store.py Settings JSON (do-not-disturb, reminder interval)
  demo.py                   --demo: sample data copied to demo_data/ with dates moved to this week
  cli.py                    Argument parsing, commands
tests/                      pytest suite (one file per area)
samples/                    Filled task_records.csv + graph_data.csv for testing (--demo)
run.sh / setup.sh           Start the app / create .venv (Windows: run.bat, setup.bat)
prepare_offline_install.sh  Build ./wheelhouse for machines without a mirror
scripts/setup_env.py        The setup logic (standard library only)
scripts/make_sample_data.py Generates samples/
build_binary.sh             Builds the standalone executable (scripts/build_binary.py, packaging/tasktimer.spec)
```

### Where to make changes
- **New timer/task behavior** (e.g. renaming tasks): add a method to `TaskTimerEngine` in `engine.py`,
  expose it through a thin method in `gui/api.py`, then call it from JS with `callApi('method', ...)`
  in `gui/web/js/actions.js`.
- **Spreadsheet columns / ordering**: `storage/layout.py` (used by both CSV and ODS).
- **New export format**: add a `storage/<format>_store.py` and call it from `StorageManager.save_all`.
- **Look & feel**: `gui/web/index.html`, `styles.css` and `js/render.js`. You can open
  `index.html` directly in a browser to check layout (buttons need the app to work).
