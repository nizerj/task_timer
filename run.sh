#!/usr/bin/env bash
# Start the app (Linux / macOS). Sets up .venv first if needed.
# The app runs in the background: closing the terminal does not close it.
# Arguments go to the app, e.g.:
#   ./run.sh                      window if possible, otherwise the web browser
#   ./run.sh --stop               stop the running app     (--status: is it running?)
#   ./run.sh --foreground         stay attached to the terminal (Ctrl+C stops it)
#   ./run.sh --ui browser         always use the web browser
#   ./run.sh --data-dir /tmp/try  keep the CSV/ODS files somewhere else
#   ./run.sh --test-notification  check that desktop notifications work
#   ./run.sh --cli                print a summary without opening the UI
set -eu
cd "$(dirname "$0")"

VENV="${TASKTIMER_VENV:-.venv}"
MARKER="$VENV/.tasktimer-setup"

if [ ! -f "$MARKER" ] || [ requirements.txt -nt "$MARKER" ] || [ scripts/setup_env.py -nt "$MARKER" ] \
   || [ ! -x "$VENV/bin/python" ]; then
    echo "Setting up the environment (first run, or the setup/requirements changed) ..."
    TASKTIMER_VENV="$VENV" bash ./setup.sh
    echo
fi

exec "$VENV/bin/python" main.py --detach "$@"
