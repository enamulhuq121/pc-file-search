@echo off
setlocal
call "%~dp0_find_python.cmd"
if errorlevel 1 (
  echo Python 3 with Tkinter was not found.
  echo Install Python 3.11 from python.org, then run this file again.
  pause
  exit /b 1
)
start "" "%PYW%" "%~dp0PC-File-Search.py"
