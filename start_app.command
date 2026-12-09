#!/bin/bash
# start_app.command — macOS One-Click Desktop Launcher for Banner QC Engine

set -e

# Change to application directory
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" >/dev/null 2>&1 && pwd )"
cd "$DIR"

echo "=========================================================="
echo "  LAVA DIGITAL GROUP — ADVERTISING BANNER QC ENGINE"
echo "=========================================================="

# 1. Check or activate Python virtual environment
if [ -d ".venv" ]; then
    echo "✓ Found Python virtual environment."
    source .venv/bin/activate
elif command -v python3 &>/dev/null; then
    echo "Creating virtual environment..."
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
else
    echo "❌ Python 3 is required but not found. Please install Python 3."
    read -p "Press any key to exit..."
    exit 1
fi

# 2. First-Run Verification: Playwright Chromium binaries & Database initialization
echo "Verifying Playwright browser binaries..."
python -m playwright install chromium

echo "Initializing SQLite database index..."
python -c "import database; database.ensure_db_exists()"

# 3. Boot FastAPI backend via uvicorn & open browser
echo "Starting QC Engine on http://localhost:8000 ..."
(sleep 2 && open "http://localhost:8000") &

exec python -m uvicorn server:app --host 127.0.0.1 --port 8000 --reload
