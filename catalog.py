"""
catalog.py
──────────
Official Ford Vietnam Vehicle Catalog & Alias Dictionary.
Handles:
  - Canonical Model & Series resolution
  - Placement suffix parsing
  - CTA button intent classification (RAQ / TD)
  - Landing page query parsing & matching
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional
from urllib.parse import parse_qs, unquote, urlparse


def strip_diacritics(s: str) -> str:
    """Remove diacritic marks from a Unicode string, mapping Vietnamese đ/Đ to d/D."""
    s = s.replace("đ", "d").replace("Đ", "D")
    return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode("utf-8")

# Canonical model list
OFFICIAL_MODELS = [
    "Ranger",
    "Ranger Raptor",
    "Everest",
    "Territory",
    "Explorer",
    "Transit",
]

# Canonical series list (prioritized for dropdowns)
OFFICIAL_SERIES = [
    "No Serie",
    "XLS",
    "Wildtrak",
    "Raptor",
    "Platinum+",
    "Trend",
    "New KV",
    "Premium 16S",
    "Premium 18S",
    "Other Variant",
    "Ambiente",
    "Limited",
    "Platinum",
    "Premium",
    "Sport",
    "Stormtrak",
    "Titanium",
    "Titanium X",
    "XL",
]

# Valid series options per Target Model (canonical spellings from OFFICIAL_SERIES)
MODEL_SERIES_MAP = {
    "Ranger": ["Wildtrak", "XLS", "Raptor"],
    "Everest": ["Platinum+", "Other Variant"],
    "Territory": ["No Serie"],
    "Transit": ["Trend", "New KV", "Premium 16S", "Premium 18S"],
    "Explorer": ["No Serie"],
}

# Maps sub-models/variants to their parent campaign model family
MODEL_FAMILY_MAP = {
    "Ranger Raptor": "Ranger",
}

# Placement suffix & Series mapping
FORD_SERIES_ALIAS_MAP = {
    # Ranger
    "WT": "Wildtrak",
    "WILDTRAK": "Wildtrak",
    "RT": "Raptor",
    "RAPTOR": "Raptor",
    "XLS": "XLS",
    "XL": "XL",
    "STORMTRAK": "Stormtrak",
    # Everest
    "PLATINUM+": "Platinum+",
    "PLATINUM +": "Platinum+",
    "PLATINUM PLUS": "Platinum+",
    "PLATINUM": "Platinum",
    "TITANIUM+": "Titanium+",
    "TITANIUM PLUS": "Titanium+",
    "TITANIUM": "Titanium",
    "AMBIENTE": "Ambiente",
    # Territory & Shared
    "SPORT": "Sport",
    "TREND": "Trend",
    "TITANIUM X": "Titanium X",
    "TITANIUMX": "Titanium X",
    "LIMITED": "Limited",
    "PREMIUM": "Premium",
    #Transit
    "PREMIUM 18S": "Premium 18S",
    "PREMIUM 18S_": "Premium 18S",
    "PREMIUM 16S": "Premium 16S",
    "PREMIUM 16S_": "Premium 16S",
    "New KV": "New KV",
    # Generic / Multi-trim
    "OTHER VARIANT": "Other Variant",
    "OTHER VARIANTS": "Other Variant",
    "OTHER": "Other Variant",
    "ALL": "Other Variant",
}

# Regex to detect series from placement name
# Placements often look like:
# 'f_vn_t1_ranger_oct26_ds_300x600_cpl_raq-XLS'
# 'f_vn_t1_ranger_oct26_ds_970x250_cpl_raq-WT'
# '..._RAQ_other variant'
SERIES_SUFFIX_PATTERN = re.compile(
    r"[_\-](?:raq|td)?[_\-]?([a-zA-Z0-9\+\s]+)$",
    re.IGNORECASE,
)

# CTA button intent patterns (stored without diacritics; input text is normalized before matching)
CTA_RAQ_PATTERNS = [
    r"yeu\s*cau\s*bao\s*gia",
    r"nhan\s*bao\s*gia",
    r"bao\s*gia\s*ngay",
    r"bao\s*gia",
    r"request\s*(?:a\s*)?quote",
    r"get\s*(?:a\s*)?quote",
    r"quote",
]

CTA_TD_PATTERNS = [
    r"dang\s*ky\s*lai\s*thu",
    r"dat\s*lich\s*lai\s*thu",
    r"lai\s*thu\s*ngay",
    r"lai\s*thu",
    r"test\s*drive",
    r"book\s*(?:a\s*)?test\s*drive",
]

def resolve_series(placement_name: str) -> tuple[Optional[str], Optional[str]]:
    """
    Given a placement name, extracts (raw_series, canonical_series).
    Returns (raw, canonical) or (None, None).
    """
    clean_name = placement_name.strip()

    # Check for 'other variant' explicitly first
    if re.search(r"other[\s_]*variants?", clean_name, re.IGNORECASE):
        return ("other variant", "Other Variant")

    # Try suffix match
    match = SERIES_SUFFIX_PATTERN.search(clean_name)
    if match:
        raw = match.group(1).strip()
        canonical = FORD_SERIES_ALIAS_MAP.get(raw.upper())
        if canonical:
            return (raw, canonical)

    # Secondary check: search anywhere in name for known tokens
    # Sort keys by length descending so TITANIUM+ matches before TITANIUM
    for key in sorted(FORD_SERIES_ALIAS_MAP.keys(), key=len, reverse=True):
        pattern = rf"(?:[_\-\s]|^){re.escape(key)}(?:[_\-\s]|$)"
        if re.search(pattern, clean_name, re.IGNORECASE):
            return (key, FORD_SERIES_ALIAS_MAP[key])

    return (None, None)


def detect_campaign_type(name: str) -> str:
    """
    Determines if campaign/placement is RAQ or TD.
    Returns 'undefined' if unable to determine.
    """
    lower = strip_diacritics(name.lower())
    if "_td" in lower or "-td" in lower or "test_drive" in lower or "testdrive" in lower or "lai thu" in lower:
        return "TD"
    if "_raq" in lower or "-raq" in lower or "bao gia" in lower or "quote" in lower:
        return "RAQ"
    return "undefined"


def detect_target_model(name: str) -> str:
    """
    Infers target vehicle model from campaign name or placement name.
    Returns 'undefined' if unable to determine.
    """
    lower = name.lower()
    if "raptor" in lower:
        return "Ranger Raptor"
    if "ranger" in lower:
        return "Ranger"
    if "everest" in lower:
        return "Everest"
    if "territory" in lower:
        return "Territory"
    if "explorer" in lower:
        return "Explorer"
    if "transit" in lower:
        return "Transit"
    return "undefined"


def has_cta_match(text: str, campaign_type: str) -> bool:
    """Return True if text contains a CTA matching campaign_type ('RAQ' or 'TD'), ignoring diacritics and case."""
    if not text:
        return False
    normalized = strip_diacritics(text).lower()
    patterns = CTA_RAQ_PATTERNS if campaign_type.upper() == "RAQ" else CTA_TD_PATTERNS
    return any(re.search(pat, normalized, re.IGNORECASE) for pat in patterns)


def classify_cta_intent(text: str) -> Optional[str]:
    """
    Classify CTA text as 'RAQ', 'TD', or None, ignoring diacritics and case.
    """
    if not text:
        return None
    normalized = strip_diacritics(text.strip()).lower()

    for pat in CTA_RAQ_PATTERNS:
        if re.search(pat, normalized, re.IGNORECASE):
            return "RAQ"

    for pat in CTA_TD_PATTERNS:
        if re.search(pat, normalized, re.IGNORECASE):
            return "TD"

    return None


def decode_landing_url(url: str) -> tuple[str, bool]:
    """Decodes DoubleClick adclick wrapper URLs to extract the final adurl parameter."""
    try:
        parsed = urlparse(url)
        if "adclick.g.doubleclick.net" in parsed.netloc:
            qs = parse_qs(parsed.query)
            if "adurl" in qs and qs["adurl"]:
                return qs["adurl"][0].strip(), True
    except Exception:
        pass
    return url, False


def parse_landing_page(url: Optional[str]) -> dict[str, Optional[str]]:
    """
    Parses a landing page URL to extract:
      - url (str)
      - model (canonical Ford model or raw query)
      - series (canonical series or raw query)
      - page_type ('RAQ' | 'TD' | None)
    """
    result = {
        "url": url,
        "model": None,
        "series": None,
        "page_type": None,
    }
    if not url:
        return result

    parsed = urlparse(url)
    path = parsed.path.lower()
    query = parse_qs(parsed.query)

    # Unwrap CM360 click-tracker URL: real destination is in the `adurl` param
    # e.g. adclick.g.doubleclick.net/pcs/click?...&adurl=https://www.ford.com.vn/...
    adurl_list = query.get("adurl", [])
    if adurl_list:
        real_url = adurl_list[0].strip()
        if real_url:
            parsed = urlparse(real_url)
            path = parsed.path.lower()
            query = parse_qs(parsed.query)
            result["url"] = real_url  # report the unwrapped URL

    # Detect page type from path
    if "request-a-quote" in path or "bao-gia" in path:
        result["page_type"] = "RAQ"
    elif "test-drive" in path or "lai-thu" in path:
        result["page_type"] = "TD"

    # Extract model query
    raw_models = query.get("model", [])
    if raw_models:
        raw_model = unquote(raw_models[0]).strip()
        # Canonicalize model
        lower_m = raw_model.lower()
        if "raptor" in lower_m:
            result["model"] = "Ranger Raptor"
        elif "ranger" in lower_m:
            result["model"] = "Ranger"
        elif "everest" in lower_m:
            result["model"] = "Everest"
        elif "territory" in lower_m:
            result["model"] = "Territory"
        elif "explorer" in lower_m:
            result["model"] = "Explorer"
        elif "transit" in lower_m:
            result["model"] = "Transit"
        else:
            result["model"] = raw_model

    # Extract series query
    raw_series = query.get("series", [])
    if raw_series:
        s_val = unquote(raw_series[0]).strip()
        canonical = FORD_SERIES_ALIAS_MAP.get(s_val.upper())
        result["series"] = canonical if canonical else s_val

    return result
