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

import hashlib
import json
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

CATALOG_PATH = Path(__file__).with_name("ford_catalog.json")


class CatalogValidationError(ValueError):
    """Raised when a catalog payload fails structural validation."""

    def __init__(self, errors: list[dict[str, str]]):
        self.errors = errors
        summary = "; ".join(f"{e['field']}: {e['message']}" for e in errors)
        super().__init__(f"Catalog validation failed: {summary}")


class CatalogConflictError(RuntimeError):
    """Raised when saving a catalog whose expected_version does not match disk."""


@dataclass(frozen=True)
class CatalogSnapshot:
    """Immutable snapshot of the Ford catalog for consistent reads."""

    default_model: str
    default_series: str
    models: tuple[dict[str, Any], ...]
    official_models: tuple[str, ...]
    ui_models: tuple[str, ...]
    official_series: tuple[str, ...]
    model_series_map: dict[str, tuple[str, ...]]
    model_family_map: dict[str, str]
    series_alias_map: dict[str, str]
    model_keywords: tuple[tuple[str, str], ...]


def strip_diacritics(s: str) -> str:
    """Remove diacritic marks from a Unicode string, mapping Vietnamese đ/Đ to d/D."""
    s = s.replace("đ", "d").replace("Đ", "D")
    return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode("utf-8")


def load_catalog(path: Path = CATALOG_PATH) -> dict[str, Any]:
    """Load the Ford catalog definition from JSON."""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _build_snapshot(data: dict[str, Any]) -> CatalogSnapshot:
    models_meta = data["models"]
    official_models = tuple(m["name"] for m in models_meta)
    ui_models = tuple(m["name"] for m in models_meta if m.get("ui_visible", True))
    official_series = tuple(
        dict.fromkeys(s for m in models_meta for s in m["series"])
    )
    model_series_map = {
        m["name"]: tuple(m["series"]) for m in models_meta if m.get("ui_visible", True)
    }
    model_family_map = {
        m["name"]: m["family"] for m in models_meta if m.get("family") and m["family"] != m["name"]
    }
    series_alias_map = {
        k.upper(): v for k, v in data["series_aliases"].items()
    }
    model_keywords = tuple(
        (kw.lower(), m["name"])
        for m in models_meta
        for kw in m.get("keywords", [])
    )
    return CatalogSnapshot(
        default_model=data["default_model"],
        default_series=data["default_series"],
        models=tuple(dict(m, keywords=list(m.get("keywords", [])), series=list(m.get("series", []))) for m in models_meta),
        official_models=official_models,
        ui_models=ui_models,
        official_series=official_series,
        model_series_map=model_series_map,
        model_family_map=model_family_map,
        series_alias_map=series_alias_map,
        model_keywords=model_keywords,
    )


def get_raw_catalog(path: Path = CATALOG_PATH) -> tuple[dict[str, Any], str]:
    """Read raw bytes from disk, compute SHA-256 version hash, and return (data, version)."""
    raw_bytes = path.read_bytes()
    version = hashlib.sha256(raw_bytes).hexdigest()
    data = json.loads(raw_bytes.decode("utf-8"))
    return data, version


def normalize_catalog(data: dict[str, Any]) -> dict[str, Any]:
    """Trim whitespace on catalog strings while preserving _note and alias key casing for collision checks."""
    out: dict[str, Any] = {}
    if "_note" in data and isinstance(data["_note"], str):
        out["_note"] = data["_note"]
    if "default_model" in data and isinstance(data["default_model"], str):
        out["default_model"] = data["default_model"].strip()
    else:
        out["default_model"] = data.get("default_model")
    if "default_series" in data and isinstance(data["default_series"], str):
        out["default_series"] = data["default_series"].strip()
    else:
        out["default_series"] = data.get("default_series")

    raw_models = data.get("models")
    if isinstance(raw_models, list):
        norm_models: list[dict[str, Any]] = []
        for m in raw_models:
            if not isinstance(m, dict):
                norm_models.append(m)
                continue
            nm = dict(m)
            if isinstance(nm.get("name"), str):
                nm["name"] = nm["name"].strip()
            if isinstance(nm.get("family"), str):
                nm["family"] = nm["family"].strip()
            if "ui_visible" not in nm:
                nm["ui_visible"] = True
            if isinstance(nm.get("keywords"), list):
                nm["keywords"] = [
                    kw.strip() if isinstance(kw, str) else kw for kw in nm["keywords"]
                ]
            if isinstance(nm.get("series"), list):
                nm["series"] = [
                    s.strip() if isinstance(s, str) else s for s in nm["series"]
                ]
            norm_models.append(nm)
        out["models"] = norm_models
    else:
        out["models"] = raw_models

    raw_aliases = data.get("series_aliases")
    if isinstance(raw_aliases, dict):
        norm_aliases: dict[str, str] = {}
        for k, v in raw_aliases.items():
            nk = k.strip() if isinstance(k, str) else k
            nv = v.strip() if isinstance(v, str) else v
            norm_aliases[nk] = nv
        out["series_aliases"] = norm_aliases
    else:
        out["series_aliases"] = raw_aliases

    # Preserve any extra/unknown top-level keys so validate_catalog() can reject them.
    for k, v in data.items():
        if k not in out:
            out[k] = v
    return out


def validate_catalog(data: dict[str, Any]) -> list[dict[str, str]]:
    """Validate catalog structure and return a list of {'field', 'message'} errors."""
    errors: list[dict[str, str]] = []
    if not isinstance(data, dict):
        return [{"field": "", "message": "Catalog must be a JSON object."}]

    required_keys = {"default_model", "default_series", "models", "series_aliases"}
    allowed_keys = required_keys | {"_note"}

    for key in sorted(required_keys):
        if key not in data:
            errors.append({"field": key, "message": f"Missing required key '{key}'."})

    for key in sorted(data.keys()):
        if key not in allowed_keys:
            errors.append({"field": key, "message": f"Unknown or obsolete key '{key}'."})

    if "_note" in data and not isinstance(data["_note"], str):
        errors.append({"field": "_note", "message": "'_note' must be a string."})

    models = data.get("models")
    seen_model_names: set[str] = set()
    ui_visible_models: dict[str, list[str]] = {}
    all_series_by_lower: dict[str, str] = {}

    if not isinstance(models, list) or len(models) == 0:
        errors.append({"field": "models", "message": "'models' must be a non-empty list."})
    else:
        for idx, m in enumerate(models):
            prefix = f"models[{idx}]"
            if not isinstance(m, dict):
                errors.append({"field": prefix, "message": "Each model entry must be an object."})
                continue

            name = m.get("name")
            if not isinstance(name, str) or not name.strip():
                errors.append({"field": f"{prefix}.name", "message": "Model name must be a non-empty string."})
            else:
                name_key = name.strip().lower()
                if name_key in seen_model_names:
                    errors.append({"field": f"{prefix}.name", "message": f"Duplicate model name '{name.strip()}'."})
                else:
                    seen_model_names.add(name_key)

            ui_visible = m.get("ui_visible", True)
            if not isinstance(ui_visible, bool):
                errors.append({"field": f"{prefix}.ui_visible", "message": "'ui_visible' must be a boolean."})

            family = m.get("family")
            if not isinstance(family, str) or not family.strip():
                errors.append({"field": f"{prefix}.family", "message": "'family' must be a non-empty string."})

            keywords = m.get("keywords")
            if not isinstance(keywords, list):
                errors.append({"field": f"{prefix}.keywords", "message": "'keywords' must be a list of strings."})
            else:
                seen_kw: set[str] = set()
                for k_idx, kw in enumerate(keywords):
                    if not isinstance(kw, str) or not kw.strip():
                        errors.append({"field": f"{prefix}.keywords[{k_idx}]", "message": "Keyword must be a non-empty string."})
                    else:
                        kw_lower = kw.strip().lower()
                        if kw_lower in seen_kw:
                            errors.append({"field": f"{prefix}.keywords[{k_idx}]", "message": f"Duplicate keyword '{kw.strip()}'."})
                        else:
                            seen_kw.add(kw_lower)

            series = m.get("series")
            valid_series: list[str] = []
            if not isinstance(series, list) or len(series) == 0:
                errors.append({"field": f"{prefix}.series", "message": "'series' must be a non-empty list of strings."})
            else:
                seen_series: set[str] = set()
                for s_idx, s in enumerate(series):
                    if not isinstance(s, str) or not s.strip():
                        errors.append({"field": f"{prefix}.series[{s_idx}]", "message": "Series must be a non-empty string."})
                    else:
                        s_clean = s.strip()
                        s_lower = s_clean.lower()
                        if s_lower in seen_series:
                            errors.append({"field": f"{prefix}.series[{s_idx}]", "message": f"Duplicate series '{s_clean}'."})
                        else:
                            seen_series.add(s_lower)
                            valid_series.append(s_clean)
                            all_series_by_lower.setdefault(s_lower, s_clean)

            if isinstance(name, str) and name.strip() and ui_visible is True:
                ui_visible_models[name.strip()] = valid_series

        if not ui_visible_models:
            errors.append({"field": "models", "message": "At least one model must have ui_visible: true."})

    default_model = data.get("default_model")
    default_series = data.get("default_series")
    if isinstance(default_model, str) and default_model.strip():
        dm = default_model.strip()
        if isinstance(models, list) and len(models) > 0:
            if dm not in ui_visible_models:
                errors.append({
                    "field": "default_model",
                    "message": f"default_model '{dm}' must exist in models and have ui_visible: true.",
                })
            elif isinstance(default_series, str) and default_series.strip():
                ds = default_series.strip()
                if ds not in ui_visible_models[dm]:
                    errors.append({
                        "field": "default_series",
                        "message": f"default_series '{ds}' must exist in series for '{dm}'.",
                    })
    elif "default_model" in data:
        errors.append({"field": "default_model", "message": "'default_model' must be a non-empty string."})

    if "default_series" in data and (not isinstance(default_series, str) or not default_series.strip()):
        errors.append({"field": "default_series", "message": "'default_series' must be a non-empty string."})

    aliases = data.get("series_aliases")
    if not isinstance(aliases, dict):
        errors.append({"field": "series_aliases", "message": "'series_aliases' must be an object."})
    else:
        seen_upper_keys: dict[str, str] = {}
        all_series_set = set(all_series_by_lower.values())
        for raw_key, raw_target in aliases.items():
            field = f"series_aliases.{raw_key}"
            if not isinstance(raw_key, str) or not raw_key.strip():
                errors.append({"field": field, "message": "Alias key must be a non-empty string."})
                continue
            key_clean = raw_key.strip()
            key_upper = key_clean.upper()
            if key_upper in seen_upper_keys:
                errors.append({
                    "field": field,
                    "message": f"Alias key '{key_clean}' collides with '{seen_upper_keys[key_upper]}' after uppercasing.",
                })
            else:
                seen_upper_keys[key_upper] = key_clean

            if key_clean != key_upper:
                errors.append({
                    "field": field,
                    "message": f"Alias key '{key_clean}' must be uppercase.",
                })

            if not isinstance(raw_target, str) or not raw_target.strip():
                errors.append({"field": field, "message": "Alias target must be a non-empty string."})
                continue
            target_clean = raw_target.strip()
            if all_series_set and target_clean not in all_series_set:
                errors.append({
                    "field": field,
                    "message": f"Alias target '{target_clean}' does not match any model's series.",
                })

            canonical_for_key = all_series_by_lower.get(key_clean.lower())
            if canonical_for_key and target_clean.lower() != canonical_for_key.lower():
                errors.append({
                    "field": field,
                    "message": f"Contradictory self-alias: '{key_clean}' matches canonical series '{canonical_for_key}' but maps to '{target_clean}'.",
                })

    return errors


_CATALOG: dict[str, Any] = load_catalog()
_SNAPSHOT: CatalogSnapshot = _build_snapshot(_CATALOG)

DEFAULT_MODEL: str = _CATALOG["default_model"]
DEFAULT_SERIES: str = _CATALOG["default_series"]

_MODELS_META: list[dict[str, Any]] = _CATALOG["models"]

# Canonical model list (all models, including hidden sub-models like Ranger Raptor)
OFFICIAL_MODELS: list[str] = list(_SNAPSHOT.official_models)

# Models displayed in UI dropdowns
UI_MODELS: list[str] = list(_SNAPSHOT.ui_models)

# Canonical series list (derived from unique series across all models)
OFFICIAL_SERIES: list[str] = list(_SNAPSHOT.official_series)

# Valid series options per Target Model (canonical spellings from OFFICIAL_SERIES)
MODEL_SERIES_MAP: dict[str, list[str]] = {
    k: list(v) for k, v in _SNAPSHOT.model_series_map.items()
}

# Maps sub-models/variants to their parent campaign model family
MODEL_FAMILY_MAP: dict[str, str] = dict(_SNAPSHOT.model_family_map)

# Placement suffix & Series mapping (uppercase keys for case-insensitive lookup)
FORD_SERIES_ALIAS_MAP: dict[str, str] = dict(_SNAPSHOT.series_alias_map)

# Ordered (keyword, canonical_model) pairs for model detection
_MODEL_KEYWORDS: list[tuple[str, str]] = list(_SNAPSHOT.model_keywords)


def get_catalog_snapshot() -> CatalogSnapshot:
    """Return the current immutable CatalogSnapshot."""
    return _SNAPSHOT


def get_default_model() -> str:
    """Return the current default model name."""
    return _SNAPSHOT.default_model


def get_default_series() -> str:
    """Return the current default series name."""
    return _SNAPSHOT.default_series


def reload_catalog(new_data: Optional[dict[str, Any]] = None) -> CatalogSnapshot:
    """Atomically swap the catalog snapshot and update legacy mutable collections in place."""
    global _SNAPSHOT, DEFAULT_MODEL, DEFAULT_SERIES
    data = load_catalog() if new_data is None else new_data
    snapshot = _build_snapshot(data)

    # Single synchronous block with no awaits
    _SNAPSHOT = snapshot
    _CATALOG.clear()
    _CATALOG.update(data)
    _MODELS_META[:] = data["models"]
    OFFICIAL_MODELS[:] = list(snapshot.official_models)
    UI_MODELS[:] = list(snapshot.ui_models)
    OFFICIAL_SERIES[:] = list(snapshot.official_series)
    MODEL_SERIES_MAP.clear()
    MODEL_SERIES_MAP.update({k: list(v) for k, v in snapshot.model_series_map.items()})
    MODEL_FAMILY_MAP.clear()
    MODEL_FAMILY_MAP.update(snapshot.model_family_map)
    FORD_SERIES_ALIAS_MAP.clear()
    FORD_SERIES_ALIAS_MAP.update(snapshot.series_alias_map)
    _MODEL_KEYWORDS[:] = list(snapshot.model_keywords)
    DEFAULT_MODEL = snapshot.default_model
    DEFAULT_SERIES = snapshot.default_series
    return snapshot


def save_catalog(
    data: dict[str, Any],
    expected_version: Optional[str] = None,
    path: Path = CATALOG_PATH,
) -> tuple[dict[str, Any], str]:
    """Validate, atomically write, and hot-reload the catalog JSON file."""
    if expected_version is not None and path.exists():
        current_version = hashlib.sha256(path.read_bytes()).hexdigest()
        if current_version != expected_version:
            raise CatalogConflictError(
                "Catalog file was modified externally since you loaded it. Please reload and try again."
            )

    normalized = normalize_catalog(data)
    errors = validate_catalog(normalized)
    if errors:
        raise CatalogValidationError(errors)

    serialized = json.dumps(normalized, indent=2, ensure_ascii=False) + "\n"
    raw_bytes = serialized.encode("utf-8")
    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            delete=False,
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
        ) as tmp_file:
            tmp_path = tmp_file.name
            tmp_file.write(raw_bytes)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise

    new_version = hashlib.sha256(raw_bytes).hexdigest()
    if path.resolve() == CATALOG_PATH.resolve():
        reload_catalog(normalized)
    return normalized, new_version


def get_catalog_payload() -> dict[str, Any]:
    """Return the JSON-serializable catalog payload for API consumers."""
    snap = _SNAPSHOT
    return {
        "default_model": snap.default_model,
        "default_series": snap.default_series,
        "models": list(snap.ui_models),
        "series": list(snap.official_series),
        "by_model": {k: list(v) for k, v in snap.model_series_map.items()},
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
