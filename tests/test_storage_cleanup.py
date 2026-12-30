"""
Tests for bulk storage cleanup helpers and API endpoints.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import json

from fastapi.testclient import TestClient
import pytest

import database
import server


def _seed_campaign(db_path: Path, out_dir: Path, campaign_id: int) -> None:
    camp_dir = out_dir / str(campaign_id)
    camp_dir.mkdir(parents=True, exist_ok=True)
    camp_json = camp_dir / f"campaign_{campaign_id}.json"
    camp_json.write_text(json.dumps({"campaign_id": campaign_id, "campaign_name": f"Camp {campaign_id}"}))
    database.upsert_campaign(campaign_id, str(camp_dir), str(camp_json), db_path=db_path)


def _seed_check(
    db_path: Path,
    out_dir: Path,
    campaign_id: int,
    check_num: int,
    check_date: str,
    check_result: str = "PASS",
) -> int:
    check_dir = out_dir / str(campaign_id) / "checks" / str(check_num)
    check_dir.mkdir(parents=True, exist_ok=True)
    report_path = check_dir / f"report_campaign{campaign_id}_check{check_num}.json"
    summary_path = check_dir / f"summary_campaign{campaign_id}_check{check_num}.md"
    report_path.write_text(json.dumps({"placements": []}))
    summary_path.write_text("# Summary\n")
    return database.insert_check(
        campaign_id=campaign_id,
        check_date=check_date,
        check_scope="FULL",
        check_result=check_result,
        report_path=str(report_path),
        summary_path=str(summary_path),
        check_num=check_num,
        db_path=db_path,
    )


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "qc_test.db"
    out_dir = tmp_path / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    database.init_db(db_path)
    monkeypatch.setattr(database, "DB_FILE", db_path)
    monkeypatch.setattr(server, "OUTPUT_DIR", out_dir)
    # Also redirect default db_path arg via wrapper
    orig_get_conn = database.get_connection

    def _patched_get_conn(p=None):
        return orig_get_conn(p or db_path)

    monkeypatch.setattr(database, "get_connection", _patched_get_conn)
    client = TestClient(server.app)
    return db_path, out_dir, client


def test_older_than_60_days_cleanup(isolated_env):
    db_path, out_dir, client = isolated_env
    now = datetime.now(timezone.utc)
    old_date = (now - timedelta(days=75)).isoformat()
    recent_date = (now - timedelta(days=10)).isoformat()

    _seed_campaign(db_path, out_dir, 100)
    _seed_check(db_path, out_dir, 100, 1, old_date)
    _seed_campaign(db_path, out_dir, 200)
    _seed_check(db_path, out_dir, 200, 1, old_date)
    _seed_check(db_path, out_dir, 200, 2, recent_date)
    _seed_check(db_path, out_dir, 200, 3, "not-a-valid-date")

    res = client.post("/api/storage/cleanup", json={"mode": "older_than_60_days"})
    assert res.status_code == 200
    body = res.json()
    assert body["deleted_checks"] == 2
    assert body["deleted_campaigns"] == 1
    assert body["skipped_invalid_dates"] == 1

    assert not (out_dir / "100").exists()
    assert (out_dir / "200").exists()
    assert not (out_dir / "200" / "checks" / "1").exists()
    assert (out_dir / "200" / "checks" / "2").exists()
    assert (out_dir / "200" / "checks" / "3").exists()


def test_keep_recent_2_cleanup(isolated_env):
    db_path, out_dir, client = isolated_env
    base = datetime(2026, 10, 1, tzinfo=timezone.utc)

    _seed_campaign(db_path, out_dir, 1)  # 0 checks
    _seed_campaign(db_path, out_dir, 2)  # 1 check
    _seed_check(db_path, out_dir, 2, 1, base.isoformat())

    _seed_campaign(db_path, out_dir, 3)  # 2 checks
    _seed_check(db_path, out_dir, 3, 1, base.isoformat())
    _seed_check(db_path, out_dir, 3, 2, (base + timedelta(days=1)).isoformat())

    _seed_campaign(db_path, out_dir, 4)  # 5 checks (with tie on latest date)
    _seed_check(db_path, out_dir, 4, 1, base.isoformat())
    _seed_check(db_path, out_dir, 4, 2, (base + timedelta(days=1)).isoformat())
    _seed_check(db_path, out_dir, 4, 3, (base + timedelta(days=2)).isoformat())
    same_dt = (base + timedelta(days=3)).isoformat()
    _seed_check(db_path, out_dir, 4, 4, same_dt)
    _seed_check(db_path, out_dir, 4, 5, same_dt)

    res = client.post("/api/storage/cleanup", json={"mode": "keep_recent_2"})
    assert res.status_code == 200
    assert res.json()["deleted_checks"] == 3
    assert res.json()["deleted_campaigns"] == 0

    remaining_4 = [c["check_num"] for c in database.get_campaign_checks(4, db_path=db_path)]
    assert remaining_4 == [5, 4]
    assert not (out_dir / "4" / "checks" / "1").exists()
    assert (out_dir / "4" / "checks" / "5").exists()


def test_delete_all_clears_db_and_output_root_preserved(isolated_env):
    db_path, out_dir, client = isolated_env
    _seed_campaign(db_path, out_dir, 10)
    _seed_check(db_path, out_dir, 10, 1, datetime.now(timezone.utc).isoformat())
    (out_dir / "staging").mkdir(exist_ok=True)
    (out_dir / "staging" / "temp.xlsx").write_text("x")
    (out_dir / "preview").mkdir(exist_ok=True)
    (out_dir / "preview" / "p.png").write_text("p")

    res = client.post("/api/storage/cleanup", json={"mode": "delete_all"})
    assert res.status_code == 200
    assert res.json()["deleted_checks"] == 1
    assert res.json()["deleted_campaigns"] == 1
    assert out_dir.exists()
    assert list(out_dir.iterdir()) == [] or [p.name for p in out_dir.iterdir()] == ["staging"]
    assert database.get_storage_counts(db_path=db_path)["total_campaigns"] == 0


def test_delete_all_active_job_guard_and_exclude(isolated_env):
    db_path, out_dir, client = isolated_env
    _seed_campaign(db_path, out_dir, 10)
    _seed_check(db_path, out_dir, 10, 1, datetime.now(timezone.utc).isoformat())
    _seed_campaign(db_path, out_dir, 20)
    _seed_check(db_path, out_dir, 20, 1, datetime.now(timezone.utc).isoformat())

    acquired, _, _ = database.acquire_job_lock(
        job_id="active-job-1",
        job_type="EXCEL",
        instance_id="inst-1",
        total_placements=1,
        metadata={"campaigns": [{"campaign_id": 20}]},
        db_path=db_path,
    )
    assert acquired is True

    conflict = client.post("/api/storage/cleanup", json={"mode": "delete_all", "exclude_active_job": False})
    assert conflict.status_code == 409
    assert "active-job-1" in conflict.json()["active_job_ids"]

    ok = client.post("/api/storage/cleanup", json={"mode": "delete_all", "exclude_active_job": True})
    assert ok.status_code == 200
    assert database.get_active_job_ids(db_path=db_path) == ["active-job-1"]
    assert not (out_dir / "10").exists()
    assert (out_dir / "20").exists()


def test_delete_campaign_refused_while_it_is_being_audited(isolated_env):
    db_path, out_dir, client = isolated_env
    for cid in (10, 20):
        _seed_campaign(db_path, out_dir, cid)
        _seed_check(db_path, out_dir, cid, 1, datetime.now(timezone.utc).isoformat())

    acquired, token, _ = database.acquire_job_lock(
        job_id="active-job-1",
        job_type="EXCEL",
        instance_id="inst-1",
        total_placements=1,
        metadata={"campaigns": [{"campaign_id": 20}]},
        db_path=db_path,
    )
    assert acquired is True

    refused = client.delete("/api/campaigns/20")
    assert refused.status_code == 409
    assert "being audited" in refused.json()["detail"]
    assert (out_dir / "20" / "checks" / "1").exists()
    assert database.get_campaign_checks(20, db_path=db_path)

    # Campaigns outside the running job stay deletable
    assert client.delete("/api/campaigns/10").status_code == 200
    assert not (out_dir / "10").exists()

    # Deletable again once the job ends
    database.update_job_status("active-job-1", token, "COMPLETED", verdict="PASS", db_path=db_path)
    assert client.delete("/api/campaigns/20").status_code == 200
    assert not (out_dir / "20").exists()


def _write_report(out_dir: Path, campaign_id: int, check_num: int, placements: list[dict]) -> None:
    path = out_dir / str(campaign_id) / "checks" / str(check_num) / f"report_campaign{campaign_id}_check{check_num}.json"
    path.write_text(json.dumps({
        "campaign_id": campaign_id,
        "campaign_name": "f_vn_t1_ranger_raq",
        "advertiser_id": 7,
        "advertiser_name": "Ford",
        "placements": placements,
    }))


def _report_placement(pid: int, **overrides) -> dict:
    return {
        "placement_id": pid,
        "placement_name": f"P{pid}",
        "series_raw": "XLS",
        "series_canonical": "XLS",
        "declared_dimension": "300x250",
        "tag_html": f"<ins>{pid}</ins>",
        "pre_check_passed": True,
        "pre_check_error": None,
        "failures": [],
        "sheet_name": "Sheet1",
        **overrides,
    }


def test_rerun_uses_tags_of_latest_complete_check(isolated_env, monkeypatch):
    import audit_service

    db_path, out_dir, client = isolated_env
    monkeypatch.setattr(audit_service, "OUTPUT_DIR", out_dir)
    now = datetime.now(timezone.utc).isoformat()
    _seed_campaign(db_path, out_dir, 20)
    _seed_check(db_path, out_dir, 20, 1, now, "FAIL")
    _write_report(out_dir, 20, 1, [
        _report_placement(1, failures=["Check 5 (CTA Intent): Creative 1: old result"]),
        _report_placement(2, pre_check_passed=False, pre_check_error="bad tag", failures=["Pre-Check: bad tag"]),
        _report_placement(3, pre_check_passed=False, pre_check_error="boom", failures=["Fatal execution exception: boom"]),
    ])
    # A cancelled check only holds the tags that ran, so it must not become the source
    _seed_check(db_path, out_dir, 20, 2, now, "CANCELLED")
    _write_report(out_dir, 20, 2, [_report_placement(1)])

    scanned = {}

    async def fake_audit(**kwargs):
        scanned[kwargs["placement_id"]] = kwargs["tag_html"]
        return [], "Check 1 (Load): new result"

    monkeypatch.setattr(audit_service, "audit_single_placement", fake_audit)

    res = client.post("/api/campaigns/20/rerun")
    assert res.status_code == 202
    assert "event: complete" in client.get(f"/api/stream/{res.json()['job_id']}").text

    assert scanned == {1: "<ins>1</ins>", 3: "<ins>3</ins>"}
    report = json.loads((out_dir / "20" / "checks" / "3" / "report_campaign20_check3.json").read_text(encoding="utf-8"))
    assert report["campaign_name"] == "f_vn_t1_ranger_raq"
    assert {p["placement_id"]: p["failures"] for p in report["placements"]} == {
        1: ["Check 1 (Load): new result"],
        2: ["Pre-Check: bad tag"],
        3: ["Check 1 (Load): new result"],
    }
    assert [c["check_num"] for c in database.get_campaign_checks(20, db_path=db_path)] == [3, 2, 1]


def test_rerun_without_usable_check_is_refused(isolated_env):
    db_path, out_dir, client = isolated_env
    assert client.post("/api/campaigns/99/rerun").status_code == 404
    _seed_campaign(db_path, out_dir, 20)
    _seed_check(db_path, out_dir, 20, 1, datetime.now(timezone.utc).isoformat(), "CANCELLED")
    assert client.post("/api/campaigns/20/rerun").status_code == 404
    assert database.get_active_job_ids(db_path=db_path) == []


def test_dry_run_and_preview_do_not_mutate(isolated_env):
    db_path, out_dir, client = isolated_env
    old_date = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
    _seed_campaign(db_path, out_dir, 50)
    _seed_check(db_path, out_dir, 50, 1, old_date)

    preview = client.get("/api/storage/cleanup-preview")
    assert preview.status_code == 200
    pdata = preview.json()
    assert pdata["older_than_60_days_checks"] == 1
    assert pdata["older_than_60_days_empty_campaigns"] == 1

    dry = client.post("/api/storage/cleanup", json={"mode": "older_than_60_days", "dry_run": True})
    assert dry.status_code == 200
    assert dry.json()["dry_run"] is True
    assert dry.json()["deleted_checks"] == 1
    assert database.get_storage_counts(db_path=db_path)["total_checks"] == 1
    assert (out_dir / "50" / "checks" / "1").exists()
