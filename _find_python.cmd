@echo off
rem Finds Python 3 with Tkinter for PC File Search. Prefers Python 3.11.
rem Sets PY (console python.exe) and PYW (pythonw.exe, no console window).
set "PY="
set "PYW="
call :try "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" && exit /b 0
call :try "%ProgramFiles%\Python311\python.exe" && exit /b 0
call :trypy -3.11 && exit /b 0
call :trypy -3 && exit /b 0
for /f "delims=" %%P in ('where python 2^>nul') do (
  call :try "%%~fP" && exit /b 0
)
exit /b 1

:try
if not exist "%~1" exit /b 1
"%~1" -c "import sys,tkinter;sys.exit(0 if sys.version_info>=(3,8) else 1)" >nul 2>nul || exit /b 1
set "PY=%~1"
set "PYW=%~dp1pythonw.exe"
if not exist "%PYW%" set "PYW=%~1"
exit /b 0

:trypy
where py >nul 2>nul || exit /b 1
for /f "delims=" %%E in ('py %1 -c "import sys,tkinter;print(sys.executable)" 2^>nul') do (
  call :try "%%E" && exit /b 0
)
exit /b 1
