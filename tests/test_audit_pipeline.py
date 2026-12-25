"""
tests/test_audit_pipeline.py
────────────────────────────
End-to-end integration test of full audit pipeline.
"""

import asyncio
from pathlib import Path
import pytest

import audit_service
from audit_service import run_full_audit
import database


@pytest.mark.asyncio
async def test_end_to_end_audit_pipeline(monkeypatch):
    import parser as parser_mod
    monkeypatch.setattr(parser_mod, "validate_excel_format", lambda *a, **kw: [])
    excel_path = Path(__file__).parent / "sample_media_plan.xlsx"
    assert excel_path.exists()

    events_captured = []

    def on_event(event_name, data):
        events_captured.append((event_name, data))

    # Run audit with concurrency 4
    report = await run_full_audit(
        excel_path=excel_path,
        concurrency=4,
        on_event=on_event,
    )

    assert report["campaign_id"] == 36796573
    assert report["summary"]["total_placements"] == 3
    assert report["summary"]["failed_placements"] >= 1  # Placement 3 guaranteed fail in pre-check

    # Check that events were emitted
    event_names = [e[0] for e in events_captured]
    assert "start" in event_names
    assert "campaign_start" in event_names
    assert "placement_done" in event_names
    assert "complete" in event_names

    start_payload = next(d for name, d in events_captured if name == "start")
    assert start_payload["target_model"] == "Ranger"
    assert start_payload["campaign_type"] == "RAQ"
    assert isinstance(start_payload["check_id"], int) and start_payload["check_id"] >= 1

    # Check placement 3 (457098852) fast-failed in pre-check
    p3 = next(p for p in report["placements"] if p["placement_id"] == 457098852)
    assert p3["pre_check_passed"] is False
    assert p3["verdict"] == "FAIL"
    assert p3["pre_check_excel_dimension"] == "300x250"
    assert p3["pre_check_tag_dimension"] == "300x600"

    # Verify generated files on disk
    check_id = report["check_id"]
    output_dir = audit_service.OUTPUT_DIR / "36796573"
    camp_json = output_dir / "campaign_36796573.json"
    report_json = output_dir / "checks" / str(check_id) / f"report_campaign36796573_check{check_id}.json"
    summary_md = output_dir / "checks" / str(check_id) / f"summary_campaign36796573_check{check_id}.md"

    assert camp_json.exists(), "campaign_36796573.json must exist"
    assert report_json.exists(), "report_campaign36796573_check#.json must exist"
    assert summary_md.exists(), "summary_campaign36796573_check#.md must exist"

    summary_content = summary_md.read_text(encoding="utf-8")
    assert "# Quality Control Audit Report" in summary_content
    assert "Pre-Check: The declared dimension in the Excel file is 300x250" in summary_content

    # Check SQLite database entries
    checks = database.get_campaign_checks(36796573)
    assert len(checks) >= 1
    history = database.get_campaign_history(36796573)
    assert len(history) >= 1


@pytest.mark.asyncio
async def test_audit_cancellation_writes_partial_report(tmp_path, monkeypatch):
    from unittest.mock import patch
    from models import Creative
    from parser import ParsedPlacement

    test_db = tmp_path / "cancel_qc.db"
    database.init_db(test_db)
    monkeypatch.setattr(database, "DB_FILE", test_db)
    monkeypatch.setattr(audit_service, "OUTPUT_DIR", tmp_path / "output")
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)

    dummy_excel = tmp_path / "dummy_5.xlsx"
    dummy_excel.write_bytes(b"placeholder")

    placements = [
        ParsedPlacement(
            campaign_id=123456,
            campaign_name="Ford Ranger Q4 RAQ",
            advertiser_id=8803572,
            advertiser_name="Ford Vietnam Display",
            placement_id=1000 + i,
            placement_name=f"Placement_{i}",
            declared_dimension="300x250",
            tag_html="<ins class='dcmads' style='width:300px;height:250px'></ins>",
            pre_check_passed=True,
        )
        for i in range(5)
    ]

    cancel_event = asyncio.Event()
    completed_count = 0

    async def fake_audit_single_placement(**kwargs):
        nonlocal completed_count
        pid = kwargs["placement_id"]
        if pid >= 1002:
            # Simulate slower in-flight placements that get cancelled
            await asyncio.sleep(5.0)
        return [
            Creative(
                creative_id=1,
                rotation_percentage=100.0,
                rendered_dimension="300x250",
                adsafe_observed=True,
                landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger",
                landing_page_model="Ranger",
                landing_page_series=None,
                landing_page_type="RAQ",
                cta_text="Nhận Báo Giá",
                cta_intent="RAQ",
                screenshot_path=None,
                extracted_texts=["Nhận Báo Giá"],
                ocr_status="success",
            )
        ], None

    events_captured = []

    def on_event(event_name, data):
        events_captured.append((event_name, data))
        if event_name == "placement_done":
            if sum(1 for n, _ in events_captured if n == "placement_done") >= 2:
                cancel_event.set()

    with (
        patch.object(audit_service, "parse_excel_media_plan", return_value=placements),
        patch.object(audit_service, "audit_single_placement", side_effect=fake_audit_single_placement),
    ):
        report = await run_full_audit(
            excel_path=dummy_excel,
            concurrency=2,
            on_event=on_event,
            cancel_event=cancel_event,
        )

    assert report["check_result"] == "CANCELLED"
    assert report["check_scope"] == "PARTIAL"
    assert report["summary"]["total_placements"] == 2
    assert len(report["placements"]) == 2
    assert any(n == "cancelled" for n, _ in events_captured)

    check_id = report["check_id"]
    camp_json = tmp_path / "output" / "123456" / "campaign_123456.json"
    summary_md = tmp_path / "output" / "123456" / "checks" / str(check_id) / f"summary_campaign123456_check{check_id}.md"
    assert camp_json.exists()
    assert summary_md.exists()

    summary_text = summary_md.read_text(encoding="utf-8")
    assert "Check was Cancelled. Remaining 3 placement tags in campaign 123456 were not run." in summary_text
