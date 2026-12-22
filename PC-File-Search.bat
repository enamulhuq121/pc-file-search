@echo off
setlocal
set "PY=%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe"
if not exist "%PY%" (
  echo Python 3.11 was not found.
  pause
  exit /b 1
)
start "" "%PY%" "%~dp0PC-File-Search.py"
