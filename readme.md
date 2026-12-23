# Advertising Banner QC Engine

This tool checks HTML5 advertising banners against a media plan. It runs a local web server, opens each banner in a headless browser, and checks dimensions, click-through links, and text content.

---

## How the Project Works

The system has five main parts:

1. **Parser (`parser.py`)**: Reads the Excel media plan (`.xlsx`). It extracts campaigns, placements, banner dimensions, HTML tags, and target models or series.
2. **Browser Runner (`runner.py`)**: Opens each banner tag in headless Chromium via Playwright. It captures screenshots, records load errors, and tests click-through URLs.
3. **OCR Service (`ocr_service.py`)**: Reads text from banner screenshots. It uses Apple Vision on macOS or the Gemini Vision API.
4. **QC Engine (`qc_engine.py` & `audit_service.py`)**: Compares the live banner against the media plan. It checks dimensions, landing pages, and model/series text.
5. **Web Server & Database (`server.py` & `database.py`)**: Serves the web interface at `http://localhost:8000`, streams live audit progress, and saves results in a local SQLite database (`qc.db`).

---

## What You Can Do

### 1. Run a Full Campaign Audit
- Upload an Excel media plan (`.xlsx`) in the web interface.
- Select one or more worksheets from the `.xlsx` file to check only the sheets you need.
- Start the audit and watch live progress in the browser.
- View pass/fail results, screenshots, and error details for each placement.

> **Note:** Audits run on the backend server. You can close the web interface after you start an audit, and the program will continue to run in the background.
>
> You can send a request to `POST /api/audit` (e.g., via `curl` or a script) to start an audit without opening the web UI.

### 2. Test Single or Multiple Tags
- Paste one or more HTML banner tags directly into the Tag Tester.
- Set the expected dimensions, target model, series, and campaign type (such as `RAQ`).
- Run a quick check without uploading an Excel file.

### 3. Review Past Campaigns and Live Audit Counter
- Browse all saved campaigns and audit runs in the dashboard.
- Watch the **Live Audit Counter** to see real-time progress, completed checks, and active job counts.
- Wipe the Live Audit Counter at any time to reset the display.
- Inspect individual check reports, screenshots, and OCR text results.
- Export or review generated reports in the `output/` folder.

### 4. Manage Storage, History, and Settings
- Configure your Gemini API key in `.env` or through the web interface for cloud OCR.
- Wipe audit history and clean up old files with different options:
  - Choose a cleanup mode (such as removing old screenshots, temporary files, or full history).
  - Preview what will be deleted before deleting anything.
  - Exclude the currently active audit job so running checks are not interrupted.

---

## Quick Start

For full setup details, see [INSTALL_GUIDE.md](INSTALL_GUIDE.md).

1. **macOS**: Double-click `start_app.command` or run `./start_app.command` in Terminal.
2. **Windows**: Double-click `start_app.bat`.
3. Open `http://localhost:8000` in your web browser.

---

## Project Files

- `server.py` — FastAPI web server and API endpoints.
- `audit_service.py` — Coordinates full campaign audits and tag tests.
- `parser.py` — Parses Excel media plans.
- `runner.py` — Runs headless Chromium with Playwright.
- `qc_engine.py` — Evaluates banner dimensions, links, and content rules.
- `ocr_service.py` — Extracts text from screenshots (Apple Vision / Gemini).
- `database.py` — Manages the SQLite database (`qc.db`).
- `catalog.py` — Stores official vehicle models and series (`FORD_MODELS_AND_SERIES.md`).
- `reporter/` — Builds audit reports.
- `static/` — Frontend web interface files.
- `tests/` — Automated test suite (`pytest`).
