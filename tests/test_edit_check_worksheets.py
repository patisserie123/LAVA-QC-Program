"""Tests for Edit Check multi-worksheet selection and deferred format validation."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import openpyxl
import pytest

from parser import (
    EXPECTED_CONTRACT_LABELS,
    EXPECTED_ROW_13_HEADERS,
    ExcelFormatError,
    list_excel_worksheets,
    parse_excel_media_plan,
    validate_excel_format,
)
import server


VALID_TAG = (
    "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' "
    "data-dcm-placement='N1234.5678/B1111.999001'>"
    "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
)


def _populate_valid_sheet(sheet, campaign_id: int, campaign_name: str, placement_id: int) -> None:
    sheet.merge_cells("B2:M2")
    sheet["B2"] = "Contract Information"

    contract_values = {
        3: 8803572,
        4: "Ford Vietnam Display",
        5: campaign_id,
        6: campaign_name,
    }
    for row_num, label in EXPECTED_CONTRACT_LABELS:
        sheet.merge_cells(f"B{row_num}:H{row_num}")
        sheet[f"B{row_num}"] = label
        sheet.merge_cells(f"I{row_num}:M{row_num}")
        sheet[f"I{row_num}"] = contract_values[row_num]

    for col_letter, header in EXPECTED_ROW_13_HEADERS:
        sheet[f"{col_letter}13"] = header

    tag_html = (
        "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' "
        f"data-dcm-placement='N1234.5678/B1111.{placement_id}'>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )
    sheet["B14"] = 8803572
    sheet["C14"] = "Ford Vietnam Display"
    sheet["D14"] = campaign_id
    sheet["E14"] = campaign_name
    sheet["F14"] = placement_id
    sheet["I14"] = f"Ranger_RAQ_{placement_id}"
    sheet["K14"] = "300x250"
    sheet["Q14"] = tag_html


def _build_mixed_workbook(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws_valid = wb.active
    ws_valid.title = "ValidSheet"
    _populate_valid_sheet(ws_valid, 1001, "Ranger RAQ Campaign", 999001)

    ws_a = wb.create_sheet("SheetA")
    _populate_valid_sheet(ws_a, 1002, "Everest TD Campaign", 999002)

    ws_invalid = wb.create_sheet("InvalidSheet")
    ws_invalid["A1"] = "Notes only - not a CM360 template"

    ws_empty = wb.create_sheet("EmptySheet")
    _ = ws_empty

    wb.save(path)
    return path


def test_list_excel_worksheets_preserves_order_and_skips_empty(tmp_path: Path):
    xlsx = _build_mixed_workbook(tmp_path / "mixed.xlsx")
    assert list_excel_worksheets(xlsx) == ["ValidSheet", "SheetA", "InvalidSheet"]


def test_validate_excel_format_selected_valid_sheet_passes(tmp_path: Path):
    xlsx = _build_mixed_workbook(tmp_path / "mixed.xlsx")
    errors = validate_excel_format(xlsx, selected_sheets=["ValidSheet"])
    assert errors == []


def test_validate_excel_format_selected_invalid_sheet_fails(tmp_path: Path):
    xlsx = _build_mixed_workbook(tmp_path / "mixed.xlsx")
    errors = validate_excel_format(xlsx, selected_sheets=["InvalidSheet"])
    assert errors
    assert any("InvalidSheet" in err for err in errors)


def test_parse_excel_media_plan_filters_selected_sheets(tmp_path: Path):
    xlsx = _build_mixed_workbook(tmp_path / "mixed.xlsx")
    placements = parse_excel_media_plan(xlsx, selected_sheets=["SheetA"])
    assert len(placements) == 1
    assert placements[0].sheet_name == "SheetA"
    assert placements[0].placement_id == 999002


def test_parse_excel_media_plan_default_none_parses_all_sheets(tmp_path: Path):
    xlsx = _build_mixed_workbook(tmp_path / "valid_multi.xlsx")
    wb = openpyxl.load_workbook(xlsx)
    del wb["InvalidSheet"]
    wb.save(xlsx)

    placements = parse_excel_media_plan(xlsx, selected_sheets=None)
    assert [p.sheet_name for p in placements] == ["ValidSheet", "SheetA"]


def test_upload_and_audit_endpoints_defer_validation(tmp_path: Path):
    xlsx = _build_mixed_workbook(tmp_path / "mixed.xlsx")
    client = TestClient(server.app)

    with xlsx.open("rb") as fh:
        resp = client.post(
            "/api/upload",
            files={"file": ("mixed.xlsx", fh, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["worksheets"] == ["ValidSheet", "SheetA", "InvalidSheet"]
    staged_path = data["staged_path"]

    # Empty selected_sheets array -> 400
    resp_empty = client.post(
        "/api/audit",
        data={"staged_path": staged_path, "selected_sheets": json.dumps([])},
    )
    assert resp_empty.status_code == 400

    # Selecting InvalidSheet -> 400 with format error
    resp_invalid = client.post(
        "/api/audit",
        data={"staged_path": staged_path, "selected_sheets": json.dumps(["InvalidSheet"])},
    )
    assert resp_invalid.status_code == 400
    assert "InvalidSheet" in resp_invalid.json()["detail"]

    # Selecting ValidSheet -> 202 Accepted
    with patch.object(server, "run_full_audit", new=AsyncMock(return_value={})):
        resp_valid = client.post(
            "/api/audit",
            data={"staged_path": staged_path, "selected_sheets": json.dumps(["ValidSheet"])},
        )
    assert resp_valid.status_code == 202
