@echo off
rem Setup (Windows): creates .venv and installs everything. See setup.sh for options.
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo Python 3.9 or newer was not found. Install it from python.org and run setup.bat again.
    exit /b 1
)
%PY% scripts\setup_env.py %*
exit /b %errorlevel%
