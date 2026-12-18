@echo off
setlocal EnableExtensions
title Sibyl Suite
rem Sibyl Suite launcher for Windows 10 and 11.
rem First run: creates a private Python environment in %LOCALAPPDATA%\SibylSuite\venv and installs what it needs.
rem Later runs: start straight away. Nothing is installed system-wide.

set "HERE=%~dp0"
set "VENV=%LOCALAPPDATA%\SibylSuite\venv"
set "LOG=%LOCALAPPDATA%\SibylSuite\launcher-log.txt"
if not exist "%LOCALAPPDATA%\SibylSuite" mkdir "%LOCALAPPDATA%\SibylSuite"
>>"%LOG%" echo === %DATE% %TIME% start from %HERE%

set "PY="
where py >nul 2>nul && (py -3 -c "import sys; raise SystemExit(sys.version_info < (3,10))" >nul 2>nul && set "PY=py -3")
if not defined PY (
  where python >nul 2>nul && (python -c "import sys; raise SystemExit(sys.version_info < (3,10))" >nul 2>nul && set "PY=python")
)
if not defined PY (
  >>"%LOG%" echo no Python 3.10 or newer found
  echo Sibyl Suite needs Python 3.10 or newer.
  where winget >nul 2>nul
  if errorlevel 1 (
    echo Install it from https://www.python.org/downloads/windows/ and run this launcher again.
    pause
    exit /b 1
  )
  choice /M "Install Python 3.12 for your account now (uses winget, no administrator rights)"
  if errorlevel 2 exit /b 1
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  echo.
  echo Python was installed. Close this window and start Sibyl Suite again.
  pause
  exit /b 0
)

>>"%LOG%" echo python: %PY%

if not exist "%VENV%\Scripts\pythonw.exe" (
  echo Setting up Sibyl Suite for the first time. This downloads about 300 MB and takes a few minutes...
  %PY% -m venv "%VENV%" >>"%LOG%" 2>&1 || goto :fail
  set "NEEDS_INSTALL=1"
)
fc /b "%HERE%requirements.txt" "%VENV%\installed-requirements.txt" >nul 2>nul || set "NEEDS_INSTALL=1"
if defined NEEDS_INSTALL (
  echo Installing components...
  "%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check --upgrade pip >>"%LOG%" 2>&1
  "%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -r "%HERE%requirements.txt" >>"%LOG%" 2>&1 || goto :fail
  copy /y "%HERE%requirements.txt" "%VENV%\installed-requirements.txt" >nul
)

cd /d "%HERE%"
rem pythonw has no console: the app writes its output and any startup error to %LOG% and shows the error in a
rem message box itself (sibyl/core/crash.py), so a failed start is never silent.
start "" "%VENV%\Scripts\pythonw.exe" -m sibyl %*
exit /b 0

:fail
echo.
echo Setup did not finish. The details are in:
echo   %LOG%
echo Check your internet connection and run this launcher again.
>>"%LOG%" echo setup failed
pause
exit /b 1
