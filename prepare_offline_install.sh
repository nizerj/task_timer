#!/usr/bin/env bash
# Builds ./wheelhouse: every package setup needs, as ready-to-install wheels,
# so ./setup.sh can run on a machine with no internet and no PyPI mirror.
# Run it on a machine that has package access (internet or a mirror), then
# copy the whole folder, including wheelhouse/, to the offline machine.
#
# Wheels are specific to the OS, CPU architecture and Python version: build
# the wheelhouse on the same kind of machine that will use it. Both scripts pick
# the same Python (scripts/find_python.sh); if you set PYTHON=..., set it for both.
set -eu
cd "$(dirname "$0")"

. scripts/find_python.sh   # same Python as setup.sh will use

EXTRA=()
if [ "$(uname -s)" = "Linux" ]; then
    EXTRA=("pywebview[qt5]" "pywebview[qt]")   # both window backends; setup picks the one that works
fi

echo "Collecting wheels into ./wheelhouse with $("$PY" --version 2>&1) ..."
"$PY" -m pip wheel --wheel-dir wheelhouse -r requirements.txt -r requirements-build.txt pip ${EXTRA[@]+"${EXTRA[@]}"}
echo
echo "Done: $(ls wheelhouse | wc -l) files, $(du -sh wheelhouse | cut -f1)."
echo "Copy this folder to the offline machine and run ./setup.sh there."
