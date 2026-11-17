# Sourced by setup.sh and prepare_offline_install.sh so both pick the same
# Python (compiled wheels only fit the Python version they were built for).
# Sets PY, or exits with a message. Honors $PYTHON.
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
    for candidate in python3.13 python3.12 python3.11 python3.10 python3.9 python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 \
           && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
            PY="$candidate"; break
        fi
    done
fi
if [ -z "$PY" ]; then
    echo "Python 3.9 or newer was not found."
    echo "Install it, or point to one with:  PYTHON=/path/to/python3 $0"
    exit 1
fi
