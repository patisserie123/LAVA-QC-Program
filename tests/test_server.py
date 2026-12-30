"""
tests/test_server.py
────────────────────
FastAPI integration tests for QC Engine server.
"""

from fastapi.testclient import TestClient
import pytest
from server import app

client = TestClient(app)


def test_index_route():
    response = client.get("/")
    assert response.status_code == 200
    assert "LAVA DIGITAL GROUP — BANNER QC ENGINE" in response.text


def test_campaigns_list_route():
    response = client.get("/api/campaigns")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_single_tag_precheck_failure(tmp_path, monkeypatch):
    import database
    import time

    test_db = tmp_path / "test_qc.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)

    # Tag missing DCM required attributes
    bad_tag = "<div>not a tag</div>"
    response = client.post(
        "/api/test-tag",
        json={
            "tag_html": bad_tag,
            "declared_dimension": "300x250",
            "target_model": "Ranger",
            "campaign_type": "RAQ",
        },
    )
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    assert response.json()["status"] == "RUNNING"

    # Wait briefly for in-memory pre-check to finish
    data = None
    for _ in range(50):
        cur = client.get("/api/jobs/current").json()
        if cur["job_id"] == job_id and cur["status"] in ("COMPLETED", "FAILED"):
            data = cur
            break
        time.sleep(0.05)

    assert data is not None
    assert data["status"] == "COMPLETED"
    assert data["verdict"] == "FAIL"
    assert len(data["results"]) == 1
    res = data["results"][0]
    assert res["verdict"] == "FAIL"
    assert res["pre_check_passed"] is False
    assert any("Pre-Check Error" in f for f in res["failures"])


def test_single_tag_dimension_mismatch(tmp_path, monkeypatch):
    import database
    import time

    test_db = tmp_path / "test_qc.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)

    tag_with_diff_dim = (
        "<ins class='dcmads' style='display:inline-block;width:970px;height:250px' "
        "data-dcm-placement='N1234/B5678' data-dcm-rendering-mode='script' data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )
    response = client.post(
        "/api/test-tag",
        json={
            "tag_html": tag_with_diff_dim,
            "declared_dimension": "300x250",  # Declared 300x250, tag style is 970x250
            "target_model": "Ranger",
            "campaign_type": "RAQ",
        },
    )
    assert response.status_code == 202
    job_id = response.json()["job_id"]

    data = None
    for _ in range(50):
        cur = client.get("/api/jobs/current").json()
        if cur["job_id"] == job_id and cur["status"] in ("COMPLETED", "FAILED"):
            data = cur
            break
        time.sleep(0.05)

    assert data is not None
    res = data["results"][0]
    assert res["verdict"] == "FAIL"
    assert res["pre_check_passed"] is False
    assert res["pre_check_excel_dimension"] == "300x250"
    assert res["pre_check_tag_dimension"] == "970x250"


def test_index_excludes_ai_chat():
    response = client.get("/")
    assert response.status_code == 200
    assert 'id="btn-toggle-chat"' not in response.text
    assert 'id="chat-drawer"' not in response.text
    assert "Ad Ops QC Assistant" not in response.text
    assert "Powered by Gemini" not in response.text
    assert 'id="gemini-prompt-modal"' not in response.text


def test_chat_endpoint_removed():
    response = client.post("/api/chat", json={"message": "hello"})
    assert response.status_code == 404


def test_set_gemini_key_endpoint(tmp_path, monkeypatch):
    import server
    monkeypatch.setattr(server, "BASE_DIR", tmp_path)
    (tmp_path / ".env").write_text('GEMINI_API_KEY=""\nGEMINI_MODEL="gemini-3.8-flash"\n', encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    bad_resp = client.post("/api/config/gemini-key", json={"api_key": "   "})
    assert bad_resp.status_code == 400

    resp = client.post("/api/config/gemini-key", json={"api_key": "test-key-123"})
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "configured": True}
    assert server.os.environ["GEMINI_API_KEY"] == "test-key-123"
    env_text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert 'GEMINI_API_KEY="test-key-123"' in env_text
    assert 'GEMINI_MODEL="gemini-3.8-flash"' in env_text


def test_index_contains_ocr_error_modal():
    response = client.get("/")
    assert response.status_code == 200
    assert 'id="ocr-error-modal"' in response.text
    assert 'id="btn-ignore-ocr-error"' in response.text
    assert 'id="ocr-gemini-key-input"' in response.text


def test_index_contains_gemini_api_key_button_and_modal():
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    btn_pos = html.find('id="btn-gemini-api-key"')
    assert btn_pos != -1
    assert 'id="ocr-backend-select"' not in html
    assert 'id="ocr-scope-select"' not in html
    assert 'id="gemini-api-key-modal"' in html
    assert 'id="current-gemini-key-display"' in html
    assert 'id="btn-delete-gemini-key"' in html
    assert 'id="new-gemini-key-input"' in html


def test_get_gemini_key_and_device_prompt_lifecycle(tmp_path, monkeypatch):
    import database
    import server

    test_db = tmp_path / "test_qc.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)
    monkeypatch.setattr(server, "BASE_DIR", tmp_path)
    (tmp_path / ".env").write_text('GEMINI_API_KEY="initial-key-9999"\n', encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "initial-key-9999")

    # GET /api/config/gemini-key returns configured=True, masked_key, needs_prompt=False
    res1 = client.get("/api/config/gemini-key")
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["configured"] is True
    assert "api_key" not in d1
    assert d1["masked_key"] == "init••••••••9999"
    assert d1["needs_prompt"] is False

    # Saving a new key persists it to .env
    save_res = client.post(
        "/api/config/gemini-key",
        json={"api_key": "updated-key-5678"},
    )
    assert save_res.status_code == 200
    assert "updated-key-5678" in (tmp_path / ".env").read_text(encoding="utf-8")

    # Subsequent GET /api/config/gemini-key returns updated masked key
    res2 = client.get("/api/config/gemini-key")
    assert res2.status_code == 200
    d2 = res2.json()
    assert d2["configured"] is True
    assert "api_key" not in d2
    assert d2["masked_key"] == "upda••••••••5678"
    assert d2["needs_prompt"] is False

    # Deleting the key removes it from environment and .env
    del_res = client.delete("/api/config/gemini-key")
    assert del_res.status_code == 200
    assert del_res.json() == {"status": "ok", "configured": False}
    assert "GEMINI_API_KEY" not in server.os.environ
    assert "GEMINI_API_KEY=" not in (tmp_path / ".env").read_text(encoding="utf-8")

    res3 = client.get("/api/config/gemini-key")
    assert res3.status_code == 200
    d3 = res3.json()
    assert d3["configured"] is False
    assert d3["masked_key"] == ""
    assert d3["needs_prompt"] is True


def test_single_active_job_lock_and_lease_recovery(tmp_path, monkeypatch):
    import asyncio
    import database
    import server

    test_db = tmp_path / "lock_qc.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)

    staged_file = tmp_path / "plan.xlsx"
    staged_file.write_bytes(b"dummy")

    async def slow_audit(**kwargs):
        cancel_ev = kwargs.get("cancel_event")
        if cancel_ev:
            await cancel_ev.wait()
        return {"check_id": 1, "campaign_id": 1}

    monkeypatch.setattr(server, "run_full_audit", slow_audit)
    monkeypatch.setattr(server, "validate_excel_format", lambda *args, **kwargs: [])

    # Test 1.1: Start first Excel audit -> 202, second concurrent Excel audit -> 409
    r1 = client.post("/api/audit", data={"staged_path": str(staged_file), "concurrency": 2})
    assert r1.status_code == 202
    job1_id = r1.json()["job_id"]

    r2 = client.post("/api/audit", data={"staged_path": str(staged_file), "concurrency": 2})
    assert r2.status_code == 409
    assert r2.json()["active_job_id"] == job1_id

    # Test 1.2: Start Single-Tag check while Excel audit runs -> 409
    r3 = client.post("/api/test-tag", json={"tag_html": "<div>test</div>", "target_model": "Ranger", "campaign_type": "RAQ"})
    assert r3.status_code == 409
    assert r3.json()["active_job_id"] == job1_id

    # Test 2.4: Idempotent duplicate cancel calls -> 200 OK
    c1 = client.post(f"/api/jobs/{job1_id}/cancel")
    assert c1.status_code == 200
    assert c1.json()["status"] == "CANCEL_REQUESTED"
    c2 = client.post(f"/api/jobs/{job1_id}/cancel")
    assert c2.status_code == 200

    # Test 1.3: Expired lease simulation -> next job acquires lock and marks stale job FAILED/SERVER_LOST
    stale_id = "stale-job-id"
    conn = database.get_connection(test_db)
    with conn:
        conn.execute(
            """
            INSERT INTO job_runs (
                job_id, job_type, status, instance_id, fencing_token,
                total_placements, completed_placements, passed_count, warning_count,
                failed_count, fail_warning_count, verdict, cancel_requested,
                metadata_json, created_at, started_at, updated_at, heartbeat_at, lease_expires_at
            ) VALUES (?, 'EXCEL', 'RUNNING', 'dead-inst', 99, 5, 1, 1, 0, 0, 0, NULL, 0, '{}',
                      '2020-01-01T00:00:00+00:00', '2020-01-01T00:00:00+00:00', '2020-01-01T00:00:00+00:00',
                      '2020-01-01T00:00:00+00:00', '2020-01-01T00:00:15+00:00');
            """,
            (stale_id,),
        )
        # Also mark job1 terminal so only stale_id is active
        conn.execute("UPDATE job_runs SET status = 'CANCELLED', verdict = 'CANCELLED' WHERE job_id = ?;", (job1_id,))
    conn.close()

    r4 = client.post("/api/audit", data={"staged_path": str(staged_file), "concurrency": 2})
    assert r4.status_code == 202
    new_job_id = r4.json()["job_id"]
    stale_row = database.get_job(stale_id, db_path=test_db)
    assert stale_row["status"] == "FAILED"
    assert stale_row["verdict"] == "SERVER_LOST"
    client.post(f"/api/jobs/{new_job_id}/cancel")


def test_jobs_current_and_sse_replay(tmp_path, monkeypatch):
    import database

    test_db = tmp_path / "replay_qc.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)

    job_id = "job-replay-123"
    ok, token, _ = database.acquire_job_lock(
        job_id=job_id,
        job_type="EXCEL",
        instance_id="inst-1",
        total_placements=4,
        db_path=test_db,
    )
    assert ok is True

    database.record_job_placement_result(
        job_id, token, 101, 36796573, {"placement_id": 101, "campaign_id": 36796573, "verdict": "PASS"}, db_path=test_db
    )
    database.record_job_placement_result(
        job_id, token, 102, 36796573, {"placement_id": 102, "campaign_id": 36796573, "verdict": "WARNING"}, db_path=test_db
    )
    database.update_job_status(
        job_id, token, "CANCELLED", verdict="CANCELLED", metadata={"unrun_summary": "Check was Cancelled."}, db_path=test_db
    )

    ev1 = database.append_job_event(job_id, "start", {"total_placements": 4}, db_path=test_db)
    ev2 = database.append_job_event(job_id, "placement_done", {"placement_id": 101}, db_path=test_db)
    ev3 = database.append_job_event(job_id, "cancelled", {"verdict": "CANCELLED"}, db_path=test_db)

    # Test 4.1: GET /api/jobs/current returns latest state and derived progress_pct
    cur = client.get("/api/jobs/current")
    assert cur.status_code == 200
    body = cur.json()
    assert body["job_id"] == job_id
    assert body["status"] == "CANCELLED"
    assert body["progress_pct"] == 50
    assert body["metrics"] == {"passed": 1, "warning": 1, "failed": 0, "fail_warning": 0}
    assert len(body["results"]) == 2
    assert body["unrun_summary"] == "Check was Cancelled."

    # Test 4.2: SSE stream replays missing events starting after last_event_id
    sse = client.get(f"/api/stream/{job_id}?last_event_id={ev1}")
    assert sse.status_code == 200
    assert f"id: {ev2}" in sse.text
    assert f"id: {ev3}" in sse.text
    assert f"id: {ev1}" not in sse.text
    assert "event: eof" in sse.text


def test_orphaned_job_from_previous_instance_marked_server_lost(tmp_path, monkeypatch):
    import database

    test_db = tmp_path / "test_qc.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)

    job_id = "orphan-job-1"
    acquired, _, _ = database.acquire_job_lock(
        job_id=job_id,
        job_type="TAG_AUDIT",
        instance_id="previous-dead-instance",
        total_placements=1,
        lease_seconds=60,
        db_path=test_db,
    )
    assert acquired is True

    res = client.get("/api/jobs/current")
    assert res.status_code == 200
    body = res.json()
    assert body["job_id"] == job_id
    assert body["status"] == "FAILED"
    assert body["verdict"] == "SERVER_LOST"
    assert "interrupted" in (body.get("unrun_summary") or "").lower()


def test_expired_lease_job_stream_closes_with_eof(tmp_path, monkeypatch):
    import database
    import server

    test_db = tmp_path / "test_qc.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)

    job_id = "expired-lease-job-1"
    acquired, _, _ = database.acquire_job_lock(
        job_id=job_id,
        job_type="TAG_AUDIT",
        instance_id=server.INSTANCE_ID,
        total_placements=1,
        lease_seconds=-10,
        db_path=test_db,
    )
    assert acquired is True

    sse = client.get(f"/api/stream/{job_id}")
    assert sse.status_code == 200
    assert "event: eof" in sse.text

    job = database.get_job(job_id, db_path=test_db)
    assert job is not None
    assert job["status"] == "FAILED"
    assert job["verdict"] == "SERVER_LOST"


def test_delete_individual_check(tmp_path, monkeypatch):
    import database
    import server

    test_db = tmp_path / "test_delete_check.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)

    out_dir = tmp_path / "output"
    monkeypatch.setattr(server, "OUTPUT_DIR", out_dir)

    cid = 12345
    camp_dir = out_dir / str(cid)
    c1_dir = camp_dir / "checks" / "1"
    c2_dir = camp_dir / "checks" / "2"
    c1_dir.mkdir(parents=True, exist_ok=True)
    c2_dir.mkdir(parents=True, exist_ok=True)

    r1_path = c1_dir / f"report_campaign{cid}_check1.json"
    s1_path = c1_dir / f"summary_campaign{cid}_check1.md"
    r1_path.write_text('{"check_id": 1}', encoding="utf-8")
    s1_path.write_text("# Summary 1", encoding="utf-8")

    r2_path = c2_dir / f"report_campaign{cid}_check2.json"
    s2_path = c2_dir / f"summary_campaign{cid}_check2.md"
    r2_path.write_text('{"check_id": 2}', encoding="utf-8")
    s2_path.write_text("# Summary 2", encoding="utf-8")

    database.upsert_campaign(cid, str(camp_dir), db_path=test_db)
    database.insert_check(cid, "2026-12-16T01:00:00+00:00", "FULL", "PASS", str(r1_path), str(s1_path), check_num=1, db_path=test_db)
    database.insert_check(cid, "2026-12-16T02:00:00+00:00", "FULL", "FAIL", str(r2_path), str(s2_path), check_num=2, db_path=test_db)

    res = client.delete(f"/api/campaigns/{cid}/checks/1")
    assert res.status_code == 200
    assert res.json() == {"status": "success", "campaign_id": cid, "check_id": 1}

    assert not c1_dir.exists()
    assert c2_dir.exists()
    assert r2_path.exists()

    remaining = database.get_campaign_checks(cid, db_path=test_db)
    assert len(remaining) == 1
    assert remaining[0]["check_num"] == 2
    assert database.get_campaign_record(cid, db_path=test_db) is not None

    res_404 = client.delete(f"/api/campaigns/{cid}/checks/999")
    assert res_404.status_code == 404


def test_current_job_hydrates_campaign_metadata_from_report_path(tmp_path, monkeypatch):
    import json
    import database

    test_db = tmp_path / "test_qc.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)

    report_file = tmp_path / "report_campaign36796573_check1.json"
    report_file.write_text(
        json.dumps(
            {
                "campaign_id": "36796573",
                "campaign_name": "Ford Ranger RAQ",
                "target_model": "Ranger",
                "campaign_type": "RAQ",
                "summary": {"total_placements": 21},
            }
        ),
        encoding="utf-8",
    )

    missing_report = tmp_path / "missing_report.json"

    acquired, token, _ = database.acquire_job_lock(
        job_id="job-hydrate-1",
        job_type="EXCEL",
        instance_id="test-inst",
        total_placements=21,
        metadata={
            "campaigns": [
                {
                    "campaign_id": "36796573",
                    "report_path": str(report_file),
                    "total": 21,
                },
                {
                    "campaign_id": "99999999",
                    "report_path": str(missing_report),
                    "total": 5,
                },
            ]
        },
        db_path=test_db,
    )
    assert acquired is True
    assert token is not None
    database.update_job_status(
        job_id="job-hydrate-1",
        fencing_token=token,
        status="COMPLETED",
        verdict="PASS",
        db_path=test_db,
    )

    res = client.get("/api/jobs/current")
    assert res.status_code == 200
    data = res.json()
    assert data["job_id"] == "job-hydrate-1"
    campaigns = data["campaigns"]
    assert len(campaigns) == 2

    c1 = campaigns[0]
    assert c1["campaign_id"] == "36796573"
    assert c1["campaign_name"] == "Ford Ranger RAQ"
    assert c1["target_model"] == "Ranger"
    assert c1["campaign_type"] == "RAQ"
    assert c1["total_placements"] == 21

    c2 = campaigns[1]
    assert c2["campaign_id"] == "99999999"
    assert "target_model" not in c2
    assert "campaign_type" not in c2
    assert "total_placements" not in c2


def test_get_catalog_series():
    res = client.get("/api/catalog/series")
    assert res.status_code == 200
    data = res.json()
    series = data.get("series")
    assert isinstance(series, list) and len(series) > 0
    assert all(isinstance(s, str) and s for s in series)


def test_single_tag_with_series(tmp_path, monkeypatch):
    import database
    import server

    test_db = tmp_path / "test_single_series.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)

    captured = {}

    async def fake_test_single_tag(**kwargs):
        captured.update(kwargs)
        return {
            "placement_id": 111222,
            "placement_name": "Single_Tag_Test",
            "series_raw": kwargs.get("target_series"),
            "series_canonical": kwargs.get("target_series"),
            "declared_dimension": "300x250",
            "verdict": "PASS",
            "failures": [],
            "warnings": [],
            "creatives": [],
            "summary_markdown": "# Pass",
        }

    monkeypatch.setattr(server, "test_single_tag", fake_test_single_tag)

    res = client.post(
        "/api/test-tag",
        json={
            "tags": [
                {
                    "tag_html": "<ins class='dcmads' style='width:300px;height:250px'></ins>",
                    "target_model": "Ranger",
                    "target_series": "Wildtrak",
                    "campaign_type": "RAQ",
                }
            ],
        },
    )
    assert res.status_code == 202
    job_id = res.json()["job_id"]

    sse = client.get(f"/api/stream/{job_id}")
    assert sse.status_code == 200
    assert captured.get("target_series") == "Wildtrak"
    assert captured.get("target_model") == "Ranger"
    assert "event: complete" in sse.text


def test_multi_tag_payload(tmp_path, monkeypatch):
    import database
    import server

    test_db = tmp_path / "test_multi_tag.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)

    captured = {}

    async def fake_test_tag_list(**kwargs):
        captured.update(kwargs)
        return {
            "verdict": "PASS",
            "total": 2,
            "results": [
                {
                    "placement_id": 1001,
                    "placement_name": "Tag #1",
                    "series_raw": "Platinum+",
                    "series_canonical": "Platinum+",
                    "declared_dimension": "300x250",
                    "verdict": "PASS",
                    "failures": [],
                    "warnings": [],
                    "creatives": [],
                },
                {
                    "placement_id": 1002,
                    "placement_name": "Tag #2",
                    "series_raw": "Titanium",
                    "series_canonical": "Titanium",
                    "declared_dimension": "300x600",
                    "verdict": "PASS",
                    "failures": [],
                    "warnings": [],
                    "creatives": [],
                },
            ],
            "summary_markdown": "# Multi-Tag Pass",
        }

    monkeypatch.setattr(server, "test_tag_list", fake_test_tag_list)

    res = client.post(
        "/api/test-tag",
        json={
            "tags": [
                {
                    "tag_html": "<ins class='dcmads' style='width:300px;height:250px'></ins>",
                    "target_model": "Everest",
                    "target_series": "Platinum+",
                    "campaign_type": "TD",
                },
                {
                    "tag_html": "<ins class='dcmads' style='width:300px;height:600px'></ins>",
                    "target_model": "Everest",
                    "target_series": "Titanium",
                    "campaign_type": "TD",
                },
            ],
        },
    )
    assert res.status_code == 202
    job_id = res.json()["job_id"]

    sse = client.get(f"/api/stream/{job_id}")
    assert sse.status_code == 200
    assert len(captured.get("tags", [])) == 2
    assert captured["tags"][0]["target_series"] == "Platinum+"
    assert captured["tags"][1]["target_series"] == "Titanium"
    assert "event: complete" in sse.text

    cur = client.get("/api/jobs/current")
    assert cur.status_code == 200
    body = cur.json()
    assert body["status"] == "COMPLETED"
    assert len(body["results"]) == 2


def test_validate_dcm_tag_syntax_requires_placement_id():
    from parser import validate_dcm_tag_syntax

    bad_tag = "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' data-dcm-placement='invalid-no-id'></ins>"
    ok, err = validate_dcm_tag_syntax(bad_tag)
    assert ok is False
    assert "Could not extract DCM Placement ID" in (err or "")

    good_tag = "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' data-dcm-placement='N952192.847587LAVADIGITAL.VN/B36854557.457704478'></ins>"
    ok, err = validate_dcm_tag_syntax(good_tag)
    assert ok is True
    assert err is None


def test_multi_tag_campaign_permutations(monkeypatch):
    import server

    calls = []

    async def fake_test_tag_list(
        tags,
        ocr_backend="auto",
        campaign_id=99999999,
        campaign_name=None,
        clean_base_preview=True,
        tag_offset=0,
        is_multi_tag=None,
    ):
        calls.append({
            "campaign_id": campaign_id,
            "campaign_name": campaign_name,
            "clean_base_preview": clean_base_preview,
            "tag_offset": tag_offset,
            "count": len(tags),
        })
        results = []
        for idx, t in enumerate(tags):
            results.append({
                "placement_id": 457704478 + tag_offset + idx,
                "placement_name": f"Tag #{tag_offset + idx + 1}",
                "series_raw": t.get("target_series"),
                "series_canonical": t.get("target_series"),
                "declared_dimension": "300x250",
                "tag_path": "",
                "pre_check_passed": True,
                "verdict": "PASS",
                "failures": [],
                "warnings": [],
                "creatives": [],
                "outcome": "SUCCESS",
            })
        return {
            "verdict": "PASS",
            "total": len(results),
            "results": results,
            "summary_markdown": f"# Summary for {campaign_name}",
            "report_json": {"campaign_id": campaign_id, "campaign_name": campaign_name},
        }

    monkeypatch.setattr(server, "test_tag_list", fake_test_tag_list)
    client = TestClient(server.app)

    tag_template = "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' data-dcm-placement='N952192.847587LAVADIGITAL.VN/B36854557.457704478'></ins>"
    res = client.post(
        "/api/test-tag",
        json={
            "tags": [
                {"tag_html": tag_template, "target_model": "Ranger", "campaign_type": "RAQ"},
                {"tag_html": tag_template, "target_model": "Everest", "campaign_type": "RAQ"},
                {"tag_html": tag_template, "target_model": "Ranger", "campaign_type": "RAQ"},
                {"tag_html": tag_template, "target_model": "Everest", "campaign_type": "TD"},
            ]
        },
    )
    assert res.status_code == 202
    job_id = res.json()["job_id"]

    sse = client.get(f"/api/stream/{job_id}")
    assert sse.status_code == 200
    assert "event: complete" in sse.text

    assert len(calls) == 3
    assert calls[0]["campaign_id"] == 99999999
    assert calls[0]["campaign_name"] == "Multi-Tag Test (Ranger | RAQ | 2 Tags)"
    assert calls[0]["clean_base_preview"] is True
    assert calls[0]["tag_offset"] == 0

    assert calls[1]["campaign_id"] == 99999998
    assert calls[1]["campaign_name"] == "Multi-Tag Test (Everest | RAQ | 1 Tag)"
    assert calls[1]["clean_base_preview"] is False
    assert calls[1]["tag_offset"] == 2

    assert calls[2]["campaign_id"] == 99999997
    assert calls[2]["campaign_name"] == "Multi-Tag Test (Everest | TD | 1 Tag)"
    assert calls[2]["clean_base_preview"] is False
    assert calls[2]["tag_offset"] == 3

    cur = client.get("/api/jobs/current")
    assert cur.status_code == 200
    body = cur.json()
    assert body["job_type"] == "TAG_AUDIT"
    assert body["status"] == "COMPLETED"
    assert len(body["campaigns"]) == 3
    assert [c["campaign_id"] for c in body["campaigns"]] == [99999999, 99999998, 99999997]
    assert len(body["results"]) == 4


def test_cancelled_tag_audit_message_hides_synthetic_campaign_id(monkeypatch):
    import asyncio
    import server

    async def cancelled_run(**kwargs):
        raise asyncio.CancelledError

    monkeypatch.setattr(server, "test_single_tag", cancelled_run)
    client = TestClient(server.app)
    job_id = client.post("/api/test-tag", json={"tag_html": "<ins class='dcmads'></ins>"}).json()["job_id"]
    assert "event: cancelled" in client.get(f"/api/stream/{job_id}").text

    assert client.get("/api/jobs/current").json()["unrun_summary"] == (
        "Check was Cancelled. Remaining 1 placement tags were not run."
    )


@pytest.mark.parametrize("scope, shows_id", [("TAG_AUDIT", False), ("FULL", True)])
def test_summary_shows_campaign_id_only_for_real_campaigns(scope, shows_id):
    from models import CheckReport
    from reporter.template import render_summary

    summary = render_summary(CheckReport(
        check_id=1,
        campaign_id=99999999,
        campaign_name="My Campaign",
        advertiser_id=1,
        advertiser_name="Ford",
        target_model="Ranger",
        campaign_type="RAQ",
        check_date="2026-12-30T00:00:00+00:00",
        check_scope=scope,
        check_result="PASS",
        total_placements=0,
        passed_placements=0,
        failed_placements=0,
        placements=[],
    ))
    assert ("99999999" in summary) is shows_id
    assert "- Campaign Name: My Campaign" in summary


def test_catalog_api_get_put_conflict_and_validation(tmp_path, monkeypatch):
    import json
    import catalog
    import server

    tmp_file = tmp_path / "ford_catalog.json"
    orig_data, _ = catalog.get_raw_catalog(catalog.CATALOG_PATH)
    tmp_file.write_text(json.dumps(orig_data, indent=2) + "\n", encoding="utf-8")

    monkeypatch.setattr(catalog, "CATALOG_PATH", tmp_file)
    monkeypatch.setattr(server, "get_raw_catalog", lambda: catalog.get_raw_catalog(tmp_file))
    monkeypatch.setattr(
        server,
        "save_catalog",
        lambda body, expected_version=None: catalog.save_catalog(
            body, expected_version=expected_version, path=tmp_file
        ),
    )

    try:
        client = TestClient(server.app)

        # GET /api/catalog
        res = client.get("/api/catalog")
        assert res.status_code == 200
        body = res.json()
        assert "version" in body
        assert "catalog" in body
        assert "active_job_ids" in body
        assert "_note" in body["catalog"]
        version = body["version"]

        # PUT with valid payload and matching expected_version
        updated = json.loads(json.dumps(body["catalog"]))
        everest = next(m for m in updated["models"] if m["name"] == "Everest")
        everest["series"].append("Sport")
        updated["series_aliases"]["SPORT"] = "Sport"
        put_ok = client.put("/api/catalog", json={**updated, "expected_version": version})
        assert put_ok.status_code == 200
        put_data = put_ok.json()
        assert put_data["status"] == "ok"
        assert put_data["version"] != version
        assert "Sport" in put_data["series_payload"]["by_model"]["Everest"]

        # PUT with stale expected_version -> 409 Conflict
        put_conflict = client.put("/api/catalog", json={**updated, "expected_version": version})
        assert put_conflict.status_code == 409

        # PUT with forbidden extra field (series_order) -> 422
        bad_extra = json.loads(json.dumps(updated))
        bad_extra["series_order"] = ["XLS"]
        put_422 = client.put("/api/catalog", json={**bad_extra, "expected_version": put_data["version"]})
        assert put_422.status_code == 422

        # PUT with dangling alias -> 400 with structured errors
        bad_alias = json.loads(json.dumps(updated))
        bad_alias["series_aliases"]["BROKEN"] = "MissingSeries"
        put_400 = client.put("/api/catalog", json={**bad_alias, "expected_version": put_data["version"]})
        assert put_400.status_code == 400
        err_body = put_400.json()
        assert "errors" in err_body
        assert any(e["field"] == "series_aliases.BROKEN" for e in err_body["errors"])
    finally:
        catalog.reload_catalog(orig_data)
