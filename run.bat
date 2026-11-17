@echo off
rem Start the app (Windows). Sets up .venv first if needed. Arguments go to the app.
setlocal
cd /d "%~dp0"
if "%TASKTIMER_VENV%"=="" set "TASKTIMER_VENV=%~dp0.venv"
if not exist "%TASKTIMER_VENV%\.tasktimer-setup" (
    echo Setting up the environment first ^(only needed once^) ...
    call "%~dp0setup.bat"
    if errorlevel 1 exit /b 1
)
"%TASKTIMER_VENV%\Scripts\python.exe" main.py --detach %*
exit /b %errorlevel%
