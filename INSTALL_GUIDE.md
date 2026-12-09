# Installation & Environment Setup Guide

This guide details all prerequisites, system dependencies, Python virtual environment setup, and package dependencies required to run the Advertising Banner QC Engine on macOS and Windows.

---

## 1. System Requirements

### 1.1 Homebrew (macOS)
If Homebrew is not already installed:
```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

### 1.2 System Dependencies
Install Python 3 (Python 3.10+ recommended):

```bash
# macOS via Homebrew
brew install python@3.11
```

> [!NOTE]
> **Zero-Config Database**: The QC Engine uses Python's built-in `sqlite3` module to manage `qc.db`. No separate database server (such as MySQL or PostgreSQL) is required.

---

## 2. Python Virtual Environment Setup

Always isolate project dependencies inside a local `.venv` within the project root (`QC_Antigravity`):

```bash
cd "/Users/gateau/Desktop/Gateau's Folder/Lava Digital Group/QC_Antigravity"

# Create virtual environment
python3 -m venv .venv

# Activate virtual environment
source .venv/bin/activate

# Upgrade pip
pip install --upgrade pip
```

---

## 3. Python Package Dependencies & OCR Backends

Install all project dependencies into the virtual environment:

```bash
pip install -r requirements.txt
```

### OCR Infrastructure Support
The QC Engine supports multi-backend OCR with intelligent fallback:
1. **Apple Vision Framework (macOS)**: Native high-speed OCR provided by `pyobjc-framework-Vision` (no external binaries required).
2. **EasyOCR**: Pure Python/PyTorch OCR for fallback text extraction.
3. **Gemini Vision API**: Cloud Multimodal LLM text extraction via `google-genai`.

### `requirements.txt` Contents
```text
fastapi>=0.110.0
uvicorn[standard]>=0.28.0
openpyxl>=3.1.2
beautifulsoup4>=4.12.3
playwright>=1.42.0
imagehash>=4.3.1
pillow>=10.2.0
python-multipart>=0.0.9
python-dotenv>=1.0.1
google-genai>=0.1.0
easyocr>=1.7.0
pyobjc-framework-Vision>=13.0; sys_platform == "darwin"
pyobjc-framework-Quartz>=13.0; sys_platform == "darwin"
```

---

## 4. Playwright Browser Binaries Installation

After installing dependencies, install the required headless Chromium browser binary:

```bash
# While .venv is activated
python -m playwright install chromium
```

---

## 5. One-Click Desktop Launchers

The repository includes pre-built desktop launcher scripts:
- **macOS**: Double-click `start_app.command` (or run `./start_app.command` in Terminal).
- **Windows**: Double-click `start_app.bat`.

These scripts automatically verify `.venv`, install Chromium binaries if missing, verify/initialize the SQLite database (`qc.db`), launch Uvicorn, and open `http://localhost:8000` in your default browser.

---

## 6. Verification Checklist

Run this verification check to confirm all system components and dependencies are operational:

```bash
.venv/bin/python -c "
import openpyxl
import bs4
import playwright
import imagehash
import PIL
import fastapi
import uvicorn
import sqlite3
import database

database.ensure_db_exists()
print('✅ All core Python modules and SQLite database successfully verified!')
"
```
