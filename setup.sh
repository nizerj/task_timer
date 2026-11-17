#!/usr/bin/env bash
# Setup (Linux / macOS): creates .venv - a private Python environment inside
# this folder - and installs everything the app and its tests need.
#
# Packages come from pip's configured index (PIP_INDEX_URL / pip.conf), so a
# machine set up for a PyPI mirror works as-is. Options (./setup.sh --help):
#   --index-url URL     use this PyPI mirror
#   --wheelhouse DIR    install offline from a folder (./wheelhouse is used automatically)
#   --recreate          rebuild .venv from scratch
#   --backend qt5|qt6|none   Linux window backend (default: the first that works)
# Set TASKTIMER_VENV=/some/dir to put the environment elsewhere (e.g. /tmp).
set -eu
cd "$(dirname "$0")"

. scripts/find_python.sh

exec "$PY" scripts/setup_env.py "$@"
