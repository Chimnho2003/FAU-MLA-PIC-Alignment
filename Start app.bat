@echo off
rem Double-click to start the FAU/MLA/PIC viewer. It updates itself from GitHub.
cd /d "%~dp0"
set PY=
where python >nul 2>nul && set PY=python
if not defined PY where py >nul 2>nul && set PY=py -3
if not defined PY (
  echo Python 3 was not found. Install it from python.org and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
%PY% launcher.py
if errorlevel 1 (
  echo.
  echo The app stopped with an error. Read the message above.
  pause
)
