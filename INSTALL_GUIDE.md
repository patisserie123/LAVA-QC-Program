# Installation & Environment Setup Guide

This guide details all prerequisites, system libraries, Python virtual environment setup, and package dependencies required to run the Banner QC Automation tool on macOS.

---

## 1. System Requirements (macOS)

### 1.1 Homebrew
If Homebrew is not already installed:
```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

### 1.2 System Dependencies
Install Python 3, Tesseract OCR (with Vietnamese language training data), and MySQL client libraries:

```bash
# Install Python 3 (if needed)
brew install python@3.11

# Install Tesseract OCR engine and language data
brew install tesseract
brew install tesseract-lang

# Verify Tesseract installation and Vietnamese support
tesseract --version
tesseract --list-langs | grep -E "eng|vie"
```
*(Note: `vie` indicates Vietnamese language data for Tesseract, essential because banner text and CTAs are in Vietnamese).*

### 1.3 MySQL Server (Local or Remote)
Ensure MySQL server is installed and running, or obtain credentials to your remote MySQL server:
```bash
# Optional: install and start local MySQL if not already running
brew install mysql
brew services start mysql
```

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

## 3. Python Package Dependencies

Install all project dependencies into the virtual environment:

```bash
pip install -r requirements.txt
```

### `requirements.txt` Contents
```text
openpyxl>=3.1.2
beautifulsoup4>=4.12.3
playwright>=1.49.0
imagehash>=4.3.1
Pillow>=10.4.0
pytesseract>=0.3.13
google-generativeai>=0.8.3
mysql-connector-python>=9.1.0
```

---

## 4. Playwright Browser Binaries Installation

After installing the `playwright` Python package, install the required headless Chromium browser binary:

```bash
# While .venv is activated
playwright install chromium
```

---

## 5. Verification Checklist

Run this quick test script to confirm all dependencies are operational:

```bash
.venv/bin/python3 -c "
import openpyxl
import bs4
import playwright
import imagehash
import PIL
import pytesseract
import mysql.connector
import google.generativeai

print('✅ All Python modules successfully imported!')
print('Tesseract languages:', pytesseract.get_languages())
"
```
