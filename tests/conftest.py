import json
from pathlib import Path
import pytest
import catalog
import database
import audit_service

FIXED_CATALOG = {
    "_note": "Fixed test catalog fixture so tests do not depend on live ford_catalog.json edits.",
    "default_model": "Ranger",
    "default_series": "XLS",
    "models": [
        {
            "name": "Ranger",
            "ui_visible": True,
            "keywords": ["new ranger raptor", "raptor", "new ranger", "ranger"],
            "series": ["Wildtrak", "XLS", "Raptor"],
        },
        {
            "name": "Everest",
            "ui_visible": True,
            "keywords": ["everest"],
            "series": ["Platinum+", "Other Variant"],
        },
        {
            "name": "Territory",
            "ui_visible": True,
            "keywords": ["territory"],
            "series": ["No Serie"],
        },
        {
            "name": "Transit",
            "ui_visible": True,
            "keywords": ["transit"],
            "series": ["Trend", "New KV", "Premium 16S", "Premium 18S"],
        },
        {
            "name": "Explorer",
            "ui_visible": True,
            "keywords": ["explorer"],
            "series": ["No Serie"],
        },
    ],
    "series_aliases": {
        "WT": "Wildtrak",
        "WILDTRAK": "Wildtrak",
        "RT": "Raptor",
        "RAPTOR": "Raptor",
        "XLS": "XLS",
        "PLATINUM+": "Platinum+",
        "PLATINUM +": "Platinum+",
        "PLATINUM PLUS": "Platinum+",
        "PLATINUM+_NEW TAG": "Platinum+",
        "TREND": "Trend",
        "PREMIUM 18S": "Premium 18S",
        "PREMIUM 18S_": "Premium 18S",
        "PREMIUM 16S": "Premium 16S",
        "PREMIUM 16S_": "Premium 16S",
        "NEW KV": "New KV",
        "OTHER VARIANT": "Other Variant",
        "OTHER VARIANTS": "Other Variant",
    },
}


@pytest.fixture(autouse=True)
def _isolate_runtime_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate SQLite DB, output directory, and Ford catalog to tmp_path for every test."""
    test_db = tmp_path / "test_qc.db"
    test_output = tmp_path / "output"
    test_output.mkdir(parents=True, exist_ok=True)
    test_catalog = tmp_path / "ford_catalog.json"
    test_catalog.write_text(json.dumps(FIXED_CATALOG, indent=2) + "\n", encoding="utf-8")

    monkeypatch.setattr(database, "DB_FILE", test_db)
    database.init_db(test_db)

    monkeypatch.setattr(audit_service, "OUTPUT_DIR", test_output)
    monkeypatch.setattr(catalog, "CATALOG_PATH", test_catalog)
    catalog.reload_catalog(FIXED_CATALOG)
