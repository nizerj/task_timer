#!/usr/bin/env bash
# Run the test suite. Extra arguments are passed to pytest, e.g.:
#   ./run_tests.sh -k engine        # only tests matching "engine"
#   ./run_tests.sh tests/test_task_timer.py
# Uses .venv (created by ./setup.sh) when it exists, otherwise python3.
set -e
cd "$(dirname "$0")"

VENV="${TASKTIMER_VENV:-.venv}"
if [ -z "${PYTHON:-}" ]; then
    if [ -x "$VENV/bin/python" ]; then PYTHON="$VENV/bin/python"; else PYTHON=python3; fi
fi

if ! "$PYTHON" -c "import pytest" >/dev/null 2>&1; then
    echo "pytest is not available for $PYTHON. Run ./setup.sh first (it installs it into .venv)."
    exit 1
fi

echo "Running Multi-Task Time Tracker test suite..."
"$PYTHON" -m pytest -v "$@"
echo "All tests passed successfully!"
