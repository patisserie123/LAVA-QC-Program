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

    # Sheet 1: Ranger Campaign
    ws1 = wb.active
    ws1.title = "Ranger_Campaign"
    headers = [
        "Placement ID", "Placement Name", "Campaign ID", "Campaign Name",
        "Site ID", "Site Name", "Advertiser ID", "Advertiser Name",
        "Start Date", "End Date", "Dimension", "Cost Structure",
        "Units", "Rate", "Total Cost", "Status", "Tag String"
    ]
    ws1.append(headers)
    tag_ranger = (
        "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' "
        "data-dcm-placement='N1234/B36796573' data-dcm-rendering-mode='script' data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )
    ws1.append([
        1001, "f_vn_t1_ranger_oct26_ds_300x250_cpl_raq-XLS", 36796573, "Ranger Campaign",
        5021622, "VnExpress", 8803572, "Ford Vietnam Display",
        "2026-10-01", "2026-12-31", "300x250", "CPM",
        100000, 15.0, 1500.0, "Active", tag_ranger
    ])

    # Sheet 2: Everest Campaign
    ws2 = wb.create_sheet(title="Everest_Campaign")
    ws2.append(headers)
    tag_everest = (
        "<ins class='dcmads' style='display:inline-block;width:970px;height:250px' "
        "data-dcm-placement='N1234/B36968867' data-dcm-rendering-mode='script' data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )
    ws2.append([
        2001, "f_vn_t1_everest_q1_ds_970x250_cpl_raq-Titanium", 36968867, "Everest Campaign",
        5021622, "Dantri", 8803572, "Ford Vietnam Display",
        "2027-01-01", "2027-03-31", "970x250", "CPM",
        150000, 20.0, 3000.0, "Active", tag_everest
    ])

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
    assert p2.series_canonical == "Titanium"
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
