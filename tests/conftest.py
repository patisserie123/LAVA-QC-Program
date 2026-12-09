from pathlib import Path
import pytest
import database
import audit_service


@pytest.fixture(autouse=True)
def _isolate_runtime_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate SQLite DB and output directory to tmp_path for every Specimens/unit test."""
    test_db = tmp_path / "test_qc.db"
    test_output = tmp_path / "output"
    test_output.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(database, "DB_FILE", test_db)
    database.init_db(test_db)

    monkeypatch.setattr(audit_service, "OUTPUT_DIR", test_output)
