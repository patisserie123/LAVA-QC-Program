@echo off
REM start_app.bat — Windows One-Click Desktop Launcher for Banner QC Engine

title Lava Digital Group - Banner QC Engine
cd /d %~dp0

echo ==========================================================
echo   LAVA DIGITAL GROUP - ADVERTISING BANNER QC ENGINE
echo ==========================================================

REM 1. Virtual environment check
if exist .venv (
    echo [OK] Found Python virtual environment.
    call .venv\Scripts\activate.bat
) else (
    echo Creating virtual environment...
    python -m venv .venv
    call .venv\Scripts\activate.bat
    pip install -r requirements.txt
)

REM 2. Verify Playwright Chromium & Database initialization
echo Verifying Playwright browser binaries...
python -m playwright install chromium

echo Initializing SQLite database index...
python -c "import database; database.ensure_db_exists()"

REM 3. Boot backend and open default browser
echo Starting QC Engine on http://localhost:8000 ...
start "" "http://localhost:8000"

REM No --reload: on Windows it switches to an event loop that cannot launch Chromium
python -m uvicorn server:app --host 127.0.0.1 --port 8000
pause
