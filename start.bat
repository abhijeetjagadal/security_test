@echo off
REM ── Veefly API Test Suite launcher ──────────────────────────────
REM Creates a local virtualenv (first run), installs deps, starts the
REM web app, and opens it in your browser at http://localhost:5000

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  where python >nul 2>nul && (python -m venv .venv) || (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m venv .venv
  )
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

echo Starting Veefly API Test Suite at http://localhost:5000
start "" http://localhost:5000
".venv\Scripts\python.exe" app.py
