"""Tests for the centralized Ford catalog (ford_catalog.json + catalog.py)."""

import json
from pathlib import Path

from catalog import (
    CATALOG_PATH,
    DEFAULT_MODEL,
    DEFAULT_SERIES,
    FORD_SERIES_ALIAS_MAP,
    MODEL_SERIES_MAP,
    OFFICIAL_SERIES,
    UI_MODELS,
    detect_target_model,
    get_catalog_payload,
    parse_landing_page,
    resolve_series,
)


def test_ford_catalog_json_integrity():
    data = json.loads(Path(CATALOG_PATH).read_text(encoding="utf-8"))
    assert "series_order" not in data

    series_set = {s for model in data["models"] for s in model["series"]}
    assert set(OFFICIAL_SERIES) == series_set

    # Every alias target must exist under at least one model
    for alias, target in data["series_aliases"].items():
        assert alias == alias.upper(), f"Alias key '{alias}' should be uppercase"
        assert target in series_set, f"Alias '{alias}' -> '{target}' not found under any model"

    # Removed aliases must not exist
    assert "OTHER" not in FORD_SERIES_ALIAS_MAP
    assert "ALL" not in FORD_SERIES_ALIAS_MAP

    # Defaults
    assert DEFAULT_MODEL == "Ranger"
    assert DEFAULT_SERIES == "XLS"
    assert DEFAULT_SERIES in MODEL_SERIES_MAP[DEFAULT_MODEL]


def test_model_detection_and_landing_page_match():
    assert detect_target_model("f_vn_t1_raptor_oct26_raq") == "Ranger Raptor"
    assert detect_target_model("f_vn_t1_ranger_oct26_raq") == "Ranger"
    assert detect_target_model("f_vn_t1_everest_oct26_td") == "Everest"

    lp = parse_landing_page("https://www.ford.com.vn/request-a-quote/?model=Ranger%20Raptor&series=RT")
    assert lp["model"] == "Ranger Raptor"
    assert lp["series"] == "Raptor"

    lp_ev = parse_landing_page("https://www.ford.com.vn/request-a-quote/?model=Everest&series=PLATINUM%20PLUS")
    assert lp_ev["model"] == "Everest"
    assert lp_ev["series"] == "Platinum+"


def test_get_catalog_payload():
    payload = get_catalog_payload()
    assert payload["default_model"] == "Ranger"
    assert payload["default_series"] == "XLS"
    assert payload["models"] == UI_MODELS
    assert payload["series"] == OFFICIAL_SERIES
    assert payload["by_model"] == MODEL_SERIES_MAP
    assert "Ranger Raptor" not in payload["models"]


def test_resolve_series_after_campaign_type():
    assert resolve_series(
        "f_vn_t2_everest_sustain_u704_970x250_cpl_LAVA_RAQ_Platinum+_New tag"
    ) == ("PLATINUM+", "Platinum+")
    assert resolve_series(
        "f_vn_t1_ranger_oct26_ds_300x600_cpl_raq-XLS"
    ) == ("XLS", "XLS")
    assert resolve_series(
        "f_vn_t1_ranger_oct26_ds_300x600_cpl_td_WT_final"
    ) == ("WT", "Wildtrak")
