@echo off
setlocal
cd /d "%~dp0backend"
if not defined EKOS_ROOT if exist "%~dp0.venv\Scripts\python.exe" set "EKOS_ROOT=%~dp0."
if not defined EKOS_ROOT for %%I in ("%~dp0..") do set "EKOS_ROOT=%%~fI"
if not defined EKOS_PY if exist "%~dp0.venv\Scripts\python.exe" set "EKOS_PY=%~dp0.venv\Scripts\python.exe"
if not defined EKOS_PY for /d %%P in ("%EKOS_ROOT%\.runtime\python\cpython-3.12*-windows-*") do if exist "%%~fP\python.exe" set "EKOS_PY=%%~fP\python.exe"
if not defined EKOS_PY (
  echo Set EKOS_PY to a Python executable with the backend dependencies available.
  exit /b 1
)
set "PYTHONPATH=%~dp0backend;%~dp0tide-research;%EKOS_ROOT%\.venv\Lib\site-packages;%EKOS_ROOT%\.pytest_cache\t2\vendor;%EKOS_ROOT%\.pytest_cache\t2\upstream"
"%EKOS_PY%" "%~dp0start-backend.py" %*
exit /b %errorlevel%
