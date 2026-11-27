"""
tests/test_audit_pipeline.py
────────────────────────────
End-to-end integration test of full audit pipeline.
"""

import asyncio
from pathlib import Path
import pytest

from audit_service import run_full_audit
import database


@pytest.mark.asyncio
async def test_end_to_end_audit_pipeline():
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
    assert "placement_done" in event_names
    assert "complete" in event_names

    # Check placement 3 (457098852) fast-failed in pre-check
    p3 = next(p for p in report["placements"] if p["placement_id"] == 457098852)
    assert p3["pre_check_passed"] is False
    assert p3["verdict"] == "FAIL"
    assert p3["pre_check_excel_dimension"] == "300x250"
    assert p3["pre_check_tag_dimension"] == "300x600"

    # Verify generated files on disk
    check_id = report["check_id"]
    output_dir = Path("output") / "36796573"
    camp_json = output_dir / "campaign.json"
    report_json = output_dir / "checks" / str(check_id) / "report.json"
    summary_md = output_dir / "checks" / str(check_id) / "summary.md"

    assert camp_json.exists(), "campaign.json must exist"
    assert report_json.exists(), "report.json must exist"
    assert summary_md.exists(), "summary.md must exist"

    summary_content = summary_md.read_text(encoding="utf-8")
    assert "# Quality Control Audit Report" in summary_content
    assert "Pre-Check: The declared dimension in the Excel file is 300x250" in summary_content

    # Check SQLite database entries
    checks = database.get_campaign_checks(36796573)
    assert len(checks) >= 1
    history = database.get_campaign_history(36796573)
    assert len(history) >= 1
