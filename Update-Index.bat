@echo off
setlocal
chcp 65001 >nul
call "%~dp0_find_python.cmd"
if errorlevel 1 (
  echo Python 3 was not found. Install Python 3.11 from python.org.
  pause
  exit /b 1
)
set "PYTHONIOENCODING=utf-8"
"%PY%" "%~dp0index_refresh.py"
pause
