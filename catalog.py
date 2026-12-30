"""
catalog.py
──────────
Official Ford Vietnam Vehicle Catalog & Alias Dictionary.
Loads models, series, families, keywords, and aliases from `ford_catalog.json`
as the single source of truth.

Handles:
  - Canonical Model & Series resolution
  - Placement suffix parsing
  - CTA button intent classification (RAQ / TD)
  - Landing page query parsing & matching
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

CATALOG_PATH = Path(__file__).with_name("ford_catalog.json")


def strip_diacritics(s: str) -> str:
    """Remove diacritic marks from a Unicode string, mapping Vietnamese đ/Đ to d/D."""
    s = s.replace("đ", "d").replace("Đ", "D")
    return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode("utf-8")


def load_catalog(path: Path = CATALOG_PATH) -> dict[str, Any]:
    """Load the Ford catalog definition from JSON."""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


_CATALOG: dict[str, Any] = load_catalog()

DEFAULT_MODEL: str = _CATALOG["default_model"]
DEFAULT_SERIES: str = _CATALOG["default_series"]

_MODELS_META: list[dict[str, Any]] = _CATALOG["models"]

# Canonical model list (all models, including hidden sub-models like Ranger Raptor)
OFFICIAL_MODELS: list[str] = [m["name"] for m in _MODELS_META]

# Models displayed in UI dropdowns
UI_MODELS: list[str] = [m["name"] for m in _MODELS_META if m.get("ui_visible", True)]

# Canonical series list (derived from unique series across all models)
OFFICIAL_SERIES: list[str] = list(
    dict.fromkeys(s for m in _MODELS_META for s in m["series"])
)

# Valid series options per Target Model (canonical spellings from OFFICIAL_SERIES)
MODEL_SERIES_MAP: dict[str, list[str]] = {
    m["name"]: list(m["series"]) for m in _MODELS_META if m.get("ui_visible", True)
}

# Maps sub-models/variants to their parent campaign model family
MODEL_FAMILY_MAP: dict[str, str] = {
    m["name"]: m["family"] for m in _MODELS_META if m.get("family") and m["family"] != m["name"]
}

# Placement suffix & Series mapping (uppercase keys for case-insensitive lookup)
FORD_SERIES_ALIAS_MAP: dict[str, str] = {
    k.upper(): v for k, v in _CATALOG["series_aliases"].items()
}

# Ordered (keyword, canonical_model) pairs for model detection
_MODEL_KEYWORDS: list[tuple[str, str]] = [
    (kw.lower(), m["name"])
    for m in _MODELS_META
    for kw in m.get("keywords", [])
]


def get_catalog_payload() -> dict[str, Any]:
    """Return the JSON-serializable catalog payload for API consumers."""
    return {
        "default_model": DEFAULT_MODEL,
        "default_series": DEFAULT_SERIES,
        "models": UI_MODELS,
        "series": OFFICIAL_SERIES,
        "by_model": MODEL_SERIES_MAP,
    }


def _match_model(text: str) -> Optional[str]:
    """Match a canonical Ford model name using keywords from ford_catalog.json."""
    lower = text.lower()
    for keyword, model_name in _MODEL_KEYWORDS:
        if keyword in lower:
            return model_name
    return None


# Regex to detect series from placement name
# Placements often look like:
# 'f_vn_t1_ranger_oct26_ds_300x600_cpl_raq-XLS'
# 'f_vn_t1_ranger_oct26_ds_970x250_cpl_raq-WT'
# 'f_vn_t2_everest_sustain_u704_970x250_cpl_LAVA_RAQ_Platinum+_New tag'
# '..._RAQ_other variant'
AFTER_CAMPAIGN_TYPE_PATTERN = re.compile(
    r"[_\-](?:raq|td)[_\-](.+)$",
    re.IGNORECASE,
)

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

    # Step 2: Check everything after RAQ_/RAQ-/TD_/TD-
    after_match = AFTER_CAMPAIGN_TYPE_PATTERN.search(clean_name)
    if after_match:
        raw_after = after_match.group(1).strip()
        canonical = FORD_SERIES_ALIAS_MAP.get(raw_after.upper())
        if canonical:
            return (raw_after, canonical)
        for key in sorted(FORD_SERIES_ALIAS_MAP.keys(), key=len, reverse=True):
            pattern = rf"(?:[_\-\s]|^){re.escape(key)}(?:[_\-\s]|$)"
            if re.search(pattern, raw_after, re.IGNORECASE):
                return (key, FORD_SERIES_ALIAS_MAP[key])

    # Fallback suffix match when no RAQ_/TD_ marker is present
    match = SERIES_SUFFIX_PATTERN.search(clean_name)
    if match:
        raw = match.group(1).strip()
        canonical = FORD_SERIES_ALIAS_MAP.get(raw.upper())
        if canonical:
            return (raw, canonical)

    # Secondary check: search anywhere in name for known tokens
    # Sort keys by length descending so longer tokens match before shorter prefixes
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
    matched = _match_model(name)
    return matched if matched else "undefined"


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
        matched = _match_model(raw_model)
        result["model"] = matched if matched else raw_model

    # Extract series query
    raw_series = query.get("series", [])
    if raw_series:
        s_val = unquote(raw_series[0]).strip()
        canonical = FORD_SERIES_ALIAS_MAP.get(s_val.upper())
        result["series"] = canonical if canonical else s_val

    return result
