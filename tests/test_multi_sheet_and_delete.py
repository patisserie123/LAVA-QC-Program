"""
tests/test_multi_sheet_and_delete.py
────────────────────────────────────
Tests for:
1. Multi-worksheet Excel media plan parsing with distinct campaigns.
2. Campaign deletion via SQLite and filesystem.
"""

from pathlib import Path
import openpyxl
import pytest

import database
from parser import parse_excel_media_plan


def test_multi_sheet_excel_parsing(tmp_path):
    excel_file = tmp_path / "multi_campaign_plan.xlsx"
    wb = openpyxl.Workbook()

    headers = [
        "Advertiser ID", "Advertiser Name", "Campaign ID", "Campaign Name",
        "Placement ID", "Placement External ID", "Site", "Placement Name",
        "Placement Compatibility", "Dimensions", "Start Date", "End Date",
        "Standard Tag", "Iframes/JavaScript Tag", "Internal Redirect Tag", "JavaScript Tag",
    ]

    def _fill_sheet(ws, adv_id, adv_name, camp_id, camp_name, pid, site, pname, dim, start, end, tag):
        ws["B2"] = "Contract Information"
        ws.merge_cells("B2:M2")
        for r, label, val in [
            (3, "Advertiser ID", adv_id),
            (4, "Advertiser Name", adv_name),
            (5, "Campaign ID", camp_id),
            (6, "Campaign Name", camp_name),
        ]:
            ws[f"B{r}"] = label
            ws.merge_cells(f"B{r}:H{r}")
            ws[f"I{r}"] = val
            ws.merge_cells(f"I{r}:M{r}")
        for col_idx, h in enumerate(headers, start=2):
            ws.cell(13, col_idx, h)
        row = [
            adv_id, adv_name, camp_id, camp_name,
            pid, "", site, pname,
            "Display", dim, start, end,
            "", "", "", tag,
        ]
        for col_idx, val in enumerate(row, start=2):
            ws.cell(14, col_idx, val)

    # Sheet 1: Ranger Campaign
    ws1 = wb.active
    ws1.title = "Ranger_Campaign"
    tag_ranger = (
        "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' "
        "data-dcm-placement='N1234/B36796573.1001' data-dcm-rendering-mode='script' data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )
    _fill_sheet(
        ws1, 8803572, "Ford Vietnam Display", 36796573, "Ranger Campaign",
        1001, "VnExpress", "f_vn_t1_ranger_oct26_ds_300x250_cpl_raq-XLS",
        "300x250", "2026-10-01", "2026-12-31", tag_ranger,
    )

    # Sheet 2: Everest Campaign
    ws2 = wb.create_sheet(title="Everest_Campaign")
    tag_everest = (
        "<ins class='dcmads' style='display:inline-block;width:970px;height:250px' "
        "data-dcm-placement='N1234/B36968867.2001' data-dcm-rendering-mode='script' data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )
    _fill_sheet(
        ws2, 8803572, "Ford Vietnam Display", 36968867, "Everest Campaign",
        2001, "Dantri", "f_vn_t1_everest_q1_ds_970x250_cpl_raq-Platinum+",
        "970x250", "2027-01-01", "2027-03-31", tag_everest,
    )

    wb.save(excel_file)

    # Parse multi-worksheet file
    placements = parse_excel_media_plan(excel_file)
    assert len(placements) == 2

    # Verify both sheets/campaigns were extracted
    p1 = next(p for p in placements if p.campaign_id == 36796573)
    assert p1.sheet_name == "Ranger_Campaign"
    assert p1.series_canonical == "XLS"
    assert p1.declared_dimension == "300x250"

    p2 = next(p for p in placements if p.campaign_id == 36968867)
    assert p2.sheet_name == "Everest_Campaign"
    assert p2.series_canonical == "Platinum+"
    assert p2.declared_dimension == "970x250"


def test_campaign_deletion(tmp_path):
    db_file = tmp_path / "test_delete.db"
    database.init_db(db_file)

    # Insert campaign and checks
    database.upsert_campaign(99999, "output/99999", db_path=db_file)
    database.insert_check(
        campaign_id=99999,
        check_date="2026-11-18T15:00:00Z",
        check_scope="FULL",
        check_result="PASS",
        report_path="output/99999/checks/1/report.json",
        summary_path="output/99999/checks/1/summary.md",
        db_path=db_file,
    )

    camps_before = database.list_campaigns(db_path=db_file)
    assert any(c["campaign_id"] == 99999 for c in camps_before)

    # Delete campaign
    deleted = database.delete_campaign(99999, db_path=db_file)
    assert deleted is True

    camps_after = database.list_campaigns(db_path=db_file)
    assert not any(c["campaign_id"] == 99999 for c in camps_after)

    # Cascade check deletion
    checks_after = database.get_campaign_checks(99999, db_path=db_file)
    assert len(checks_after) == 0


def test_per_campaign_check_num_resolution(tmp_path):
    db_file = tmp_path / "test_check_num.db"
    database.init_db(db_file)

    database.upsert_campaign(101, "output/101", campaign_json_path="output/101/campaign_101.json", db_path=db_file)
    database.upsert_campaign(202, "output/202", campaign_json_path="output/202/campaign_202.json", db_path=db_file)

    database.insert_check(
        campaign_id=101,
        check_date="2026-11-18T15:00:00Z",
        check_scope="FULL",
        check_result="PASS",
        report_path="output/101/checks/1/report_campaign101_check1.json",
        summary_path="output/101/checks/1/summary_campaign101_check1.md",
        check_num=1,
        db_path=db_file,
    )
    database.insert_check(
        campaign_id=202,
        check_date="2026-11-18T15:05:00Z",
        check_scope="FULL",
        check_result="FAIL",
        report_path="output/202/checks/1/report_campaign202_check1.json",
        summary_path="output/202/checks/1/summary_campaign202_check1.md",
        check_num=1,
        db_path=db_file,
    )

    c101 = database.get_check(101, 1, db_path=db_file)
    c202 = database.get_check(202, 1, db_path=db_file)
    assert c101 is not None and c101["check_num"] == 1
    assert c101["report_path"].endswith("report_campaign101_check1.json")
    assert c202 is not None and c202["check_num"] == 1
    assert c202["report_path"].endswith("report_campaign202_check1.json")
    assert database.get_next_check_num(101, db_path=db_file) == 2
    assert database.get_next_check_num(202, db_path=db_file) == 2


def test_multi_sheet_fallback_placement_ids(tmp_path, monkeypatch):
    """Fallback placement IDs must not collide across worksheets when Placement ID is missing."""
    import parser as parser_mod
    monkeypatch.setattr(parser_mod, "validate_excel_format", lambda *a, **kw: [])
    excel_file = tmp_path / "missing_pid_multi_sheet.xlsx"
    wb = openpyxl.Workbook()

    headers = ["Placement Name", "Campaign ID", "Campaign Name", "Dimension", "JavaScript Tag"]
    tag = (
        "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' "
        "data-dcm-placement='N1234/B36796573' data-dcm-rendering-mode='script' data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )

    ws1 = wb.active
    ws1.title = "Sheet_One"
    ws1.append(headers)
    ws1.append(["f_vn_t1_ranger_oct26_ds_300x250_cpl_raq-XLS", 36796573, "Ranger Campaign", "300x250", tag])

    ws2 = wb.create_sheet(title="Sheet_Two")
    ws2.append(headers)
    ws2.append(["f_vn_t1_everest_q1_ds_300x250_cpl_raq-Titanium", 36796573, "Ranger Campaign", "300x250", tag])

    wb.save(excel_file)

    placements = parse_excel_media_plan(excel_file)
    assert len(placements) == 2
    assert placements[0].placement_id != placements[1].placement_id


@pytest.mark.asyncio
async def test_multi_sheet_run_full_audit(tmp_path, monkeypatch):
    """run_full_audit must process all worksheets/campaigns, not just the last one."""
    import audit_service
    import parser as parser_mod
    from models import Creative

    monkeypatch.setattr(parser_mod, "validate_excel_format", lambda *a, **kw: [])
    excel_file = tmp_path / "multi_audit.xlsx"
    wb = openpyxl.Workbook()
    headers = [
        "Placement ID", "Placement Name", "Campaign ID", "Campaign Name",
        "Dimension", "JavaScript Tag"
    ]

    ws1 = wb.active
    ws1.title = "Ranger_Sheet"
    ws1.append(headers)
    tag1 = (
        "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' "
        "data-dcm-placement='N1234/B36796573/P1001' data-dcm-rendering-mode='script' data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )
    ws1.append([1001, "f_vn_t1_ranger_oct26_ds_300x250_cpl_raq-XLS", 36796573, "Ranger Campaign", "300x250", tag1])

    ws2 = wb.create_sheet(title="Everest_Sheet")
    ws2.append(headers)
    tag2 = (
        "<ins class='dcmads' style='display:inline-block;width:970px;height:250px' "
        "data-dcm-placement='N1234/B36968867/P2001' data-dcm-rendering-mode='script' data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )
    ws2.append([2001, "f_vn_t1_everest_q1_ds_970x250_cpl_raq-Titanium", 36968867, "Everest Campaign", "970x250", tag2])
    wb.save(excel_file)

    out_dir = tmp_path / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(audit_service, "OUTPUT_DIR", out_dir)

    test_db = tmp_path / "test_multi_audit.db"
    orig_get_conn = database.get_connection
    monkeypatch.setattr(database, "get_connection", lambda db_path=None: orig_get_conn(test_db))

    async def fake_audit_single_placement(**kwargs):
        creative = Creative(
            creative_id=f"c_{kwargs['placement_id']}",
            screenshot_path="",
            ocr_text="Ford Ranger Everest",
            landing_url="https://www.ford.com.vn/test",
            cta_intent="RAQ",
            ad_safe_ok=True,
        )
        return [creative], None

    monkeypatch.setattr(audit_service, "audit_single_placement", fake_audit_single_placement)

    events = []
    await audit_service.run_full_audit(
        excel_path=excel_file,
        concurrency=2,
        on_event=lambda name, data: events.append((name, data)),
    )

    started_campaigns = {d["campaign_id"] for n, d in events if n == "campaign_start"}
    completed_campaigns = {d["campaign_id"] for n, d in events if n == "campaign_complete"}
    done_placements = {d["placement_id"] for n, d in events if n == "placement_done"}

    assert started_campaigns == {36796573, 36968867}
    assert completed_campaigns == {36796573, 36968867}
    assert done_placements == {1001, 2001}

    assert (out_dir / "36796573" / "checks" / "1" / "report_campaign36796573_check1.json").exists()
    assert (out_dir / "36968867" / "checks" / "1" / "report_campaign36968867_check1.json").exists()
    assert (out_dir / "36796573" / "checks" / "1" / "summary_campaign36796573_check1.md").exists()
    assert (out_dir / "36968867" / "checks" / "1" / "summary_campaign36968867_check1.md").exists()


@pytest.mark.asyncio
async def test_run_full_audit_uses_check_start_time_and_series_counts(tmp_path, monkeypatch):
    """check_date must reflect check start time and campaign_start must include series_counts."""
    import asyncio
    import json
    from datetime import datetime, timezone
    import audit_service
    import parser as parser_mod
    from models import Creative

    monkeypatch.setattr(parser_mod, "validate_excel_format", lambda *a, **kw: [])
    excel_file = Path(__file__).parent / "sample_media_plan.xlsx"
    assert excel_file.exists()

    out_dir = tmp_path / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(audit_service, "OUTPUT_DIR", out_dir)

    test_db = tmp_path / "test_start_time.db"
    orig_get_conn = database.get_connection
    monkeypatch.setattr(database, "get_connection", lambda db_path=None: orig_get_conn(test_db))

    timestamps = {}

    async def slow_audit_single_placement(**kwargs):
        await asyncio.sleep(0.15)
        timestamps["after_sleep"] = datetime.now(timezone.utc)
        creative = Creative(
            creative_id="c_1001",
            screenshot_path="",
            ocr_text="Ford Ranger",
            landing_url="https://www.ford.com.vn/test",
            cta_intent="RAQ",
            ad_safe_ok=True,
        )
        return [creative], None

    monkeypatch.setattr(audit_service, "audit_single_placement", slow_audit_single_placement)

    events = []
    before_start = datetime.now(timezone.utc)
    await audit_service.run_full_audit(
        excel_path=excel_file,
        concurrency=1,
        on_event=lambda name, data: events.append((name, data)),
    )

    camp_start_events = [d for n, d in events if n == "campaign_start"]
    assert len(camp_start_events) == 1
    assert "series_counts" in camp_start_events[0]
    assert sum(camp_start_events[0]["series_counts"].values()) == camp_start_events[0]["total_placements"]

    report_path = out_dir / "36796573" / "checks" / "1" / "report_campaign36796573_check1.json"
    report_data = json.loads(report_path.read_text(encoding="utf-8"))
    recorded_dt = datetime.fromisoformat(report_data["check_date"])
    assert before_start <= recorded_dt < timestamps["after_sleep"]

    db_checks = database.get_campaign_checks(36796573, db_path=test_db)
    assert len(db_checks) == 1
    assert db_checks[0]["check_date"] == report_data["check_date"]
