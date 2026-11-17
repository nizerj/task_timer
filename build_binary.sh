#!/usr/bin/env bash
# Build the standalone executable (dist/tasktimer) with PyInstaller.
#   ./build_binary.sh            one file (dist/tasktimer)
#   ./build_binary.sh --onedir   a folder (dist/tasktimer-app/), starts faster
# Uses .venv (runs ./setup.sh first if needed). Works offline with a PyPI mirror
# or a wheelhouse, like setup.sh.
set -eu
cd "$(dirname "$0")"

VENV="${TASKTIMER_VENV:-.venv}"
if [ ! -f "$VENV/.tasktimer-setup" ] || [ ! -x "$VENV/bin/python" ]; then
    TASKTIMER_VENV="$VENV" bash ./setup.sh --no-tests
fi

exec "$VENV/bin/python" scripts/build_binary.py "$@"
