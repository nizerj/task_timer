@echo off
rem Run the test suite (Windows). Extra arguments are passed to pytest.
setlocal
cd /d "%~dp0"
if "%TASKTIMER_VENV%"=="" set "TASKTIMER_VENV=%~dp0.venv"
if not exist "%TASKTIMER_VENV%\Scripts\python.exe" (
    echo Run setup.bat first.
    exit /b 1
)
"%TASKTIMER_VENV%\Scripts\python.exe" -m pytest -v %*
exit /b %errorlevel%
