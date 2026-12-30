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
    assert detect_target_model("f_vn_t1_raptor_oct26_raq") == "Ranger"
    assert detect_target_model("f_vn_t1_ranger_oct26_raq") == "Ranger"
    assert detect_target_model("f_vn_t1_everest_oct26_td") == "Everest"

    lp = parse_landing_page("https://www.ford.com.vn/request-a-quote/?model=Ranger%20Raptor&series=RT")
    assert lp["model"] == "Ranger"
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
    ) == ("Platinum+_New tag", "Platinum+")
    assert resolve_series(
        "f_vn_t1_ranger_oct26_ds_300x600_cpl_raq-XLS"
    ) == ("XLS", "XLS")
    assert resolve_series(
        "f_vn_t1_ranger_oct26_ds_300x600_cpl_td_WT_final"
    ) == ("WT", "Wildtrak")


def test_specific_model_matches_before_parent_model():
    assert detect_target_model("Ford Ranger Raptor") == "Ranger"
    assert detect_target_model("Ford Ranger") == "Ranger"


def test_validate_catalog_accepts_current_file():
    import catalog

    data, version = catalog.get_raw_catalog(CATALOG_PATH)
    assert version
    assert catalog.validate_catalog(data) == []


def test_validate_catalog_rejects_bad_defaults():
    import catalog

    data, _ = catalog.get_raw_catalog(CATALOG_PATH)
    bad = json.loads(json.dumps(data))
    bad["models"].append({"name": "Hidden Model", "ui_visible": False, "keywords": ["hidden"], "series": ["No Serie"]})
    bad["default_model"] = "Hidden Model"  # ui_visible is False
    errs = catalog.validate_catalog(bad)
    assert any(e["field"] == "default_model" for e in errs)

    bad2 = json.loads(json.dumps(data))
    bad2["default_series"] = "NonExistent"
    errs2 = catalog.validate_catalog(bad2)
    assert any(e["field"] == "default_series" for e in errs2)


def test_validate_catalog_rejects_dangling_and_colliding_and_contradictory_aliases():
    import catalog

    data, _ = catalog.get_raw_catalog(CATALOG_PATH)

    dangling = json.loads(json.dumps(data))
    dangling["series_aliases"]["FOO"] = "DoesNotExist"
    errs = catalog.validate_catalog(dangling)
    assert any(e["field"] == "series_aliases.FOO" for e in errs)

    colliding = json.loads(json.dumps(data))
    colliding["series_aliases"]["wt"] = "Wildtrak"
    errs = catalog.validate_catalog(colliding)
    assert any("collides" in e["message"] for e in errs)

    contradictory = json.loads(json.dumps(data))
    contradictory["series_aliases"]["WILDTRAK"] = "XLS"
    errs = catalog.validate_catalog(contradictory)
    assert any("Contradictory self-alias" in e["message"] for e in errs)


def test_validate_catalog_rejects_duplicates_and_obsolete_keys():
    import catalog

    data, _ = catalog.get_raw_catalog(CATALOG_PATH)
    bad = json.loads(json.dumps(data))
    bad["series_order"] = ["XLS"]
    bad["models"].append(json.loads(json.dumps(bad["models"][0])))
    bad["models"][0]["keywords"].append("RAPTOR")
    errs = catalog.validate_catalog(bad)
    fields = {e["field"] for e in errs}
    assert "series_order" in fields
    assert any(f.endswith(".name") for f in fields)
    assert any(".keywords[" in f for f in fields)


def test_save_catalog_conflict_detection(tmp_path):
    import pytest
    import catalog

    tmp_file = tmp_path / "ford_catalog.json"
    orig_bytes = Path(CATALOG_PATH).read_bytes()
    tmp_file.write_bytes(orig_bytes)
    data = json.loads(orig_bytes.decode("utf-8"))

    with pytest.raises(catalog.CatalogConflictError):
        catalog.save_catalog(data, expected_version="stale-version", path=tmp_file)

    assert tmp_file.read_bytes() == orig_bytes


def test_save_catalog_cleans_up_temp_file_on_failure(tmp_path, monkeypatch):
    import pytest
    import catalog

    tmp_file = tmp_path / "ford_catalog.json"
    orig_bytes = Path(CATALOG_PATH).read_bytes()
    tmp_file.write_bytes(orig_bytes)
    data = json.loads(orig_bytes.decode("utf-8"))

    def fail_replace(src, dst):
        raise OSError("Simulated replace failure")

    monkeypatch.setattr(catalog.os, "replace", fail_replace)
    with pytest.raises(OSError, match="Simulated replace failure"):
        catalog.save_catalog(data, path=tmp_file)

    assert list(tmp_path.glob("*.tmp")) == []
    assert tmp_file.read_bytes() == orig_bytes


def test_save_and_reload_updates_qc_engine_references(tmp_path, monkeypatch):
    import catalog
    import qc_engine

    tmp_file = tmp_path / "ford_catalog.json"
    orig_data, orig_version = catalog.get_raw_catalog(CATALOG_PATH)
    tmp_file.write_bytes(Path(CATALOG_PATH).read_bytes())

    monkeypatch.setattr(catalog, "CATALOG_PATH", tmp_file)
    try:
        old_snapshot = catalog.get_catalog_snapshot()
        updated = json.loads(json.dumps(orig_data))
        updated["models"][2]["series"].append("Sport")
        updated["series_aliases"]["SPORT"] = "Sport"

        saved, new_version = catalog.save_catalog(updated, expected_version=orig_version, path=tmp_file)
        assert new_version != orig_version
        assert "SPORT" in qc_engine.FORD_SERIES_ALIAS_MAP
        assert qc_engine.FORD_SERIES_ALIAS_MAP["SPORT"] == "Sport"
        assert "Ranger" in qc_engine.OFFICIAL_MODELS

        # Old snapshot remains isolated and immutable
        assert "SPORT" not in old_snapshot.series_alias_map
        assert "SPORT" in catalog.get_catalog_snapshot().series_alias_map
        assert saved["default_model"] == catalog.get_default_model()
        assert saved["default_series"] == catalog.get_default_series()
    finally:
        catalog.reload_catalog(orig_data)
