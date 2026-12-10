@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
if not exist logs mkdir logs
if not exist logs exit /b 1
set "PYTHONIOENCODING=utf-8"
echo [INFO] scheduler.bat start
echo [INFO] Current directory: %cd%
echo [INFO] Running scheduler. Log: logs\scheduler.log
call uv run python scripts/scheduler.py --once %* >> logs\scheduler.log 2>&1
set "RESULT=%ERRORLEVEL%"
echo [INFO] scheduler.bat finished, exit code: %RESULT%
exit /b %RESULT%
