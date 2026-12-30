"""
config.py
─────────
Single Source of Truth (SSOT) for all tunable parameters, timeouts,
thresholds, selectors, and runtime defaults.
Must NOT import any internal project modules.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).parent
OUTPUT_DIR = BASE_DIR / "output"
DB_FILE = BASE_DIR / "qc.db"
STATIC_DIR = BASE_DIR / "static"

# Audit & Orchestration Defaults
DEFAULT_CONCURRENCY = 8
PLACEMENT_TIMEOUT_SEC = 300.0
SYNTHETIC_TAG_AUDIT_CAMPAIGN_ID = 99999999
DEFAULT_ADVERTISER_ID = 8803572
DEFAULT_ADVERTISER_NAME = "Ford Vietnam Display"
JOB_LEASE_SECONDS = 15
JOB_HEARTBEAT_INTERVAL_SECONDS = 5

# Playwright Runner Parameters
IMPRESSIONS_PER_PLACEMENT = 20
SOFT_PLACEMENT_BUDGET_SEC = 250.0
OPERATION_TIMEOUT_MS = 3000
PHASH_THRESHOLD = 10 # (looser threshold used later to group impressions as the same creative)
ANIMATION_STABLE_THRESHOLD = 2 # max pHash Hamming distance considered "unchanged"
ANIMATION_INTERVAL_SEC = 1.5 # interval between screenshots
ANIMATION_MAX_TIMEOUT_SEC = 20.0
STATIC_CHECK_FRAMES_REQUIRED = 2 # number of unchanged intervals (3.0s at 1.5s) to classify a banner as static
ANIMATION_STABLE_FRAMES_REQUIRED = 4 # number of intervals needed to be the same for animation to be considered as over
BLANK_RETRY_SLEEP_SEC = 0.5
FIRST_IMPRESSION_RETRY_SLEEP_SEC = 1.0
PAGE_GOTO_TIMEOUT_MS = 6000
PAGE_RELOAD_TIMEOUT_MS = 4000
POPUP_TIMEOUT_MS = 2500
CLICK_TIMEOUT_MS = 1500
POPUP_LOAD_TIMEOUT_MS = 3000
VIEWPORT_WIDTH = 1280
VIEWPORT_HEIGHT = 900

COMBINED_CREATIVE_SELECTOR = (
    "ins.dcmads img, "
    "ins.dcmads iframe, "
    "ins.dcmads a[href], "
    ".GoogleCreativeContainerClass, "
    "iframe:not([src='about:blank']), "
    "#banner, .banner"
)

AD_DOMAINS = (
    "googletagservices.com",
    "doubleclick.net",
    "googlesyndication.com",
)

# OCR & Gemini Configuration
OCR_LANGUAGES = ["vi", "en"]
OCR_CONFIDENCE_THRESHOLD = 0.5
OCR_MAX_CONCURRENCY = 1
UPSCALE_MIN_EDGE_PX = 400

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_DISCOVERY_TTL_SEC = 900.0
GEMINI_HEALTH_COOLDOWN_SEC = 60.0
GEMINI_HEALTH_FAILURE_THRESHOLD = 2
GEMINI_TOTAL_TIMEOUT_SEC = 20.0
GEMINI_MAX_MODELS = 3
GEMINI_RETRIES_PER_MODEL = 1
GEMINI_MAX_RETRY_DELAY_SEC = 5.0
GEMINI_RPM_LIMIT = max(1, int(os.getenv("GEMINI_RPM_LIMIT", "15")))
GEMINI_FLASH_RPM_LIMIT = max(1, int(os.getenv("GEMINI_FLASH_RPM_LIMIT", "5")))
GEMINI_MAX_CONCURRENT_REQUESTS = max(1, int(os.getenv("GEMINI_MAX_CONCURRENT_REQUESTS", "3")))

# Parser Patterns & Tag Attributes
DCM_CORE_ATTRIBUTES = [
    "class",
    "style",
    "data-dcm-placement",
    "data-dcm-rendering-mode",
    "data-dcm-https-only",
]
DIMENSION_PATTERN = re.compile(r"(\d+)\s*[xX*×]\s*(\d+)")
STYLE_DIM_PATTERN = re.compile(r"width:\s*(\d+)px.*height:\s*(\d+)px", re.IGNORECASE)
