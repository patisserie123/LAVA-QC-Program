"""
tests/test_all.py
─────────────────
Comprehensive automated test suite for Banner QC Automation Engine.
"""

import asyncio
from pathlib import Path
import tempfile


from database import init_db, upsert_campaign, insert_check, insert_history, list_campaigns, get_campaign_checks
from catalog import resolve_series, detect_campaign_type, detect_target_model, classify_cta_intent, has_cta_match, parse_landing_page
from parser import validate_dcm_tag_syntax, extract_tag_dimension, normalize_dimension
from qc_engine import evaluate_placement_checks
from reporter.template import Creative, Placement, CheckReport, render_summary


def test_database():
    with tempfile.NamedTemporaryFile(suffix=".db") as f:
        db_path = f.name
        init_db(db_path)

        upsert_campaign(36796573, "output/36796573", db_path=db_path)
        camps = list_campaigns(db_path=db_path)
        assert len(camps) == 1
        assert camps[0]["campaign_id"] == 36796573

        check_id = insert_check(
            campaign_id=36796573,
            check_date="2026-11-18T14:30:00Z",
            check_scope="FULL",
            check_result="PASS",
            report_path="output/36796573/checks/1/report.json",
            summary_path="output/36796573/checks/1/summary.md",
            db_path=db_path,
        )
        assert check_id == 1

        insert_history(
            campaign_id=36796573,
            event_type="IMPORT",
            event_date="2026-11-18T14:30:00Z",
            excel_filename="media_plan.xlsx",
            check_id=check_id,
            db_path=db_path,
        )

        checks = get_campaign_checks(36796573, db_path=db_path)
        assert len(checks) == 1
        assert checks[0]["check_result"] == "PASS"


def test_catalog_series_and_model():
    raw, canonical = resolve_series("f_vn_t1_ranger_oct26_ds_300x600_cpl_raq-XLS")
    assert canonical == "XLS"

    raw, canonical = resolve_series("f_vn_t1_ranger_oct26_ds_970x250_cpl_raq-WT")
    assert canonical == "Wildtrak"

    raw, canonical = resolve_series("f_vn_t1_everest_ds_300x250_RAQ_Platinum+")
    assert canonical == "Platinum+"

    raw, canonical = resolve_series("f_vn_t1_ranger_ds_300x600_RAQ_other variant")
    assert canonical == "Other Variant"

    assert detect_target_model("f_vn_t1_ranger_oct26_dec26_sustain") == "Ranger"
    assert detect_target_model("f_vn_t1_everest_q1_launch") == "Everest"

    assert detect_campaign_type("f_vn_t1_ranger_oct26_ds_300x600_cpl_raq-XLS") == "RAQ"
    assert detect_campaign_type("f_vn_t1_ranger_oct26_ds_300x600_cpl_td-Sport") == "TD"


def test_cta_intent_and_landing_page():
    assert classify_cta_intent("Yêu Cầu Báo Giá") == "RAQ"
    assert classify_cta_intent("Nhận Báo Giá") == "RAQ"
    assert classify_cta_intent("Đăng Ký Lái Thử") == "TD"
    assert classify_cta_intent("Đặt Lịch Lái Thử") == "TD"

    lp = parse_landing_page("https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS")
    assert lp["model"] == "Ranger"
    assert lp["series"] == "XLS"
    assert lp["page_type"] == "RAQ"

    lp2 = parse_landing_page("https://www.ford.com.vn/showroom/request-a-quote-media/?model=Everest")
    assert lp2["model"] == "Everest"
    assert lp2["series"] is None
    assert lp2["page_type"] == "RAQ"


def test_pre_browser_validation():
    # Valid DCM Tag
    valid_tag = (
        "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' "
        "data-dcm-placement='N1234/B5678' data-dcm-rendering-mode='script' data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>"
    )
    ok, err = validate_dcm_tag_syntax(valid_tag)
    assert ok is True
    assert err is None

    # Invalid DCM Tag (missing data-dcm-placement)
    invalid_tag = "<ins class='dcmads' style='width:300px;height:250px'></ins>"
    ok, err = validate_dcm_tag_syntax(invalid_tag)
    assert ok is False
    assert "data-dcm-placement" in err

    # Extract tag dimensions
    dim = extract_tag_dimension(valid_tag)
    assert dim == "300x250"
    assert normalize_dimension(" 300 x 250 ") == "300x250"


def test_qc_engine_checks():
    creative_pass = Creative(
        creative_id=1,
        rotation_percentage=100.0,
        rendered_dimension="300x250",
        adsafe_observed=True,
        landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS",
        landing_page_model="Ranger",
        landing_page_series="XLS",
        landing_page_type="RAQ",
        cta_text="Yêu Cầu Báo Giá",
        cta_intent="RAQ",
        screenshot_path="output/36796573/checks/1/457098811/creative_01.png",
        extracted_texts=["Ford Ranger XLS", "Yêu Cầu Báo Giá"],
        ocr_status="success",
    )

    placement_pass = Placement(
        placement_id=457098811,
        placement_name="f_vn_t1_ranger_oct26_ds_300x250_cpl_raq-XLS",
        series_raw="XLS",
        series_canonical="XLS",
        declared_dimension="300x250",
        tag_path="tag.html",
        pre_check_passed=True,
        verdict="PASS",
        creatives=[creative_pass],
    )

    verdict, failures = evaluate_placement_checks(placement_pass, "Ranger", "RAQ")
    assert verdict == "PASS"
    assert len(failures) == 0

    # Test failure: Brand safety did not fire & Model mismatch
    creative_fail = Creative(
        creative_id=2,
        rotation_percentage=10.0,
        rendered_dimension="300x250",
        adsafe_observed=False,
        landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Everest",
        landing_page_model="Everest",
        landing_page_series=None,
        landing_page_type="RAQ",
        cta_text="Yêu Cầu Báo Giá",
        cta_intent="RAQ",
        screenshot_path=None,
        extracted_texts=["Ford Everest"],
        ocr_status="success",
    )
    placement_fail = Placement(
        placement_id=457098850,
        placement_name="f_vn_t1_ranger_oct26_ds_300x250_cpl_raq-XLS",
        series_raw="XLS",
        series_canonical="XLS",
        declared_dimension="300x250",
        tag_path="tag.html",
        pre_check_passed=True,
        verdict="FAIL",
        creatives=[creative_fail],
    )
    verdict, failures = evaluate_placement_checks(placement_fail, "Ranger", "RAQ")
    assert verdict == "FAIL"
    assert any("Brand Safety" in f for f in failures)
    assert any("Model Match" in f for f in failures)


def test_deterministic_summary_generator():
    creative = Creative(
        creative_id=1,
        rotation_percentage=100.0,
        rendered_dimension="300x250",
        adsafe_observed=True,
        landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS",
        landing_page_model="Ranger",
        landing_page_series="XLS",
        landing_page_type="RAQ",
        cta_text="Yêu Cầu Báo Giá",
        cta_intent="RAQ",
        screenshot_path=None,
        extracted_texts=["Ford Ranger XLS", "Yêu Cầu Báo Giá"],
        ocr_status="success",
    )
    placement = Placement(
        placement_id=457098811,
        placement_name="f_vn_t1_ranger_oct26_ds_300x250_cpl_raq-XLS",
        series_raw="XLS",
        series_canonical="XLS",
        declared_dimension="300x250",
        tag_path="tag.html",
        pre_check_passed=True,
        verdict="PASS",
        creatives=[creative],
    )
    report = CheckReport(
        check_id=1,
        campaign_id=36796573,
        campaign_name="f_vn_t1_ranger_oct26_dec26_sustain",
        advertiser_id=8803572,
        advertiser_name="Ford Vietnam Display",
        target_model="Ranger",
        campaign_type="RAQ",
        check_date="2026-11-18T14:30:00Z",
        check_scope="FULL",
        check_result="PASS",
        total_placements=1,
        passed_placements=1,
        failed_placements=0,
        placements=[placement],
    )
    summary_text = render_summary(report)
    assert "# Quality Control Audit Report" in summary_text
    assert "Overall Verdict: PASS" in summary_text
    assert "Total Placements: 1" in summary_text
    assert "Passed Placements: 1" in summary_text


def _make_creative(**overrides) -> Creative:
    defaults = dict(
        creative_id=1,
        rotation_percentage=100.0,
        rendered_dimension="300x250",
        adsafe_observed=True,
        landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS",
        landing_page_model="Ranger",
        landing_page_series="XLS",
        landing_page_type="RAQ",
        cta_text="Yêu Cầu Báo Giá",
        cta_intent="RAQ",
        screenshot_path=None,
        extracted_texts=["Ford Ranger XLS", "Yêu Cầu Báo Giá"],
        ocr_status="success",
    )
    defaults.update(overrides)
    return Creative(**defaults)


def _make_placement(creative: Creative) -> Placement:
    return Placement(
        placement_id=457098811,
        placement_name="f_vn_t1_ranger_oct26_ds_300x250_cpl_raq-XLS",
        series_raw="XLS",
        series_canonical="XLS",
        declared_dimension="300x250",
        tag_path="tag.html",
        pre_check_passed=True,
        verdict="PASS",
        creatives=[creative],
    )


def test_check4_text_and_cta_matrix():
    # 1. RAQ campaign + RAQ CTA -> PASS
    v, f = evaluate_placement_checks(_make_placement(_make_creative()), "Ranger", "RAQ")
    assert v == "PASS" and not f

    # 2. TD campaign + TD CTA -> PASS
    td_c = _make_creative(
        landing_page_url="https://www.ford.com.vn/test-drive/?model=Ranger&series=XLS",
        landing_page_type="TD",
        cta_text="Lái Thử Ngay",
        cta_intent="TD",
        extracted_texts=["Ford Ranger XLS", "Lái Thử Ngay"],
    )
    v, f = evaluate_placement_checks(_make_placement(td_c), "Ranger", "TD")
    assert v == "PASS" and not f

    # 3. RAQ campaign + TD CTA only -> FAIL Check 4
    c_td_only = _make_creative(extracted_texts=["Ford Ranger XLS", "Lái Thử Ngay"], cta_intent=None)
    v, f = evaluate_placement_checks(_make_placement(c_td_only), "Ranger", "RAQ")
    assert v == "FAIL"
    assert any("Check 4 (Text & CTA)" in msg for msg in f)

    # 4. TD campaign + RAQ CTA only -> FAIL Check 4
    c_raq_only = _make_creative(
        landing_page_type="TD",
        cta_intent=None,
        extracted_texts=["Ford Ranger XLS", "Yêu Cầu Báo Giá"],
    )
    v, f = evaluate_placement_checks(_make_placement(c_raq_only), "Ranger", "TD")
    assert v == "FAIL"
    assert any("Check 4 (Text & CTA)" in msg for msg in f)

    # 5. Text detected, no CTA at all -> FAIL Check 4
    c_no_cta = _make_creative(extracted_texts=["Ford Ranger XLS", "Khám Phá Ngay"], cta_intent=None)
    v, f = evaluate_placement_checks(_make_placement(c_no_cta), "Ranger", "RAQ")
    assert v == "FAIL"
    assert any("Check 4 (Text & CTA)" in msg for msg in f)

    # 6. No text detected, OCR succeeded -> FAIL Check 4
    c_no_text = _make_creative(extracted_texts=[], ocr_status="no_text", cta_intent=None)
    v, f = evaluate_placement_checks(_make_placement(c_no_text), "Ranger", "RAQ")
    assert v == "FAIL"
    assert any("Check 4 (Text & CTA)" in msg and "No text" in msg for msg in f)

    # 7. OCR infrastructure error -> FAIL Check 4 with OCR ERROR prefix
    c_ocr_err = _make_creative(extracted_texts=[], ocr_status="failed", cta_intent=None)
    v, f = evaluate_placement_checks(_make_placement(c_ocr_err), "Ranger", "RAQ")
    assert v == "FAIL"
    assert any("Check 4 (Text & CTA — OCR ERROR)" in msg for msg in f)


def test_load_legacy_report_json_with_html_snapshot_path():
    import json
    from reporter.template import load_report_from_json

    legacy = {
        "check_id": 1,
        "campaign_id": 36796573,
        "campaign_name": "test",
        "advertiser_id": 1,
        "advertiser_name": "Ford",
        "target_model": "Ranger",
        "campaign_type": "RAQ",
        "check_date": "2026-11-18T00:00:00Z",
        "check_scope": "FULL",
        "check_result": "PASS",
        "summary": {"total_placements": 1, "passed_placements": 1, "failed_placements": 0},
        "placements": [
            {
                "placement_id": 123,
                "placement_name": "p1",
                "series_raw": None,
                "series_canonical": None,
                "declared_dimension": "300x250",
                "tag_path": "tag.html",
                "pre_check_passed": True,
                "verdict": "PASS",
                "failures": [],
                "creatives": [
                    {
                        "creative_id": 1,
                        "rotation_percentage": 100.0,
                        "rendered_dimension": "300x250",
                        "adsafe_observed": True,
                        "landing_page_url": None,
                        "landing_page_model": None,
                        "landing_page_series": None,
                        "landing_page_type": None,
                        "cta_text": None,
                        "cta_intent": None,
                        "screenshot_path": None,
                        "html_snapshot_path": "legacy/snap.html",
                        "extracted_texts": [],
                    }
                ],
            }
        ],
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        json.dump(legacy, tf)
        path = tf.name
    try:
        report = load_report_from_json(path)
        assert report.placements[0].creatives[0].ocr_status == "not_run"
    finally:
        Path(path).unlink(missing_ok=True)


def test_diacritic_insensitive_cta_matching():
    # RAQ variants including OCR diacritic scrambles
    for raq_text in ["& Nhận Báo Giả", "Nhan Bao Gia", "Yêu Cầu Báo Già", "BAO GIA NGAY"]:
        assert classify_cta_intent(raq_text) == "RAQ", f"Failed classify_cta_intent for {raq_text!r}"
        assert has_cta_match(raq_text, "RAQ"), f"Failed has_cta_match(RAQ) for {raq_text!r}"

    # TD variants including đ/d and OCR diacritic scrambles
    for td_text in ["Đang Ky Lai Thu", "Đặt Lịch Lái Thư", "dang ky lai thu", "Lái Thử Ngay"]:
        assert classify_cta_intent(td_text) == "TD", f"Failed classify_cta_intent for {td_text!r}"
        assert has_cta_match(td_text, "TD"), f"Failed has_cta_match(TD) for {td_text!r}"

    # evaluate_placement_checks Check 4 with "& Nhận Báo Giả" for RAQ
    raq_creative = _make_creative(
        cta_text="& Nhận Báo Giả",
        cta_intent="RAQ",
        extracted_texts=["Ford Ranger XLS", "& Nhận Báo Giả"],
    )
    raq_placement = _make_placement(raq_creative)
    verdict, failures = evaluate_placement_checks(raq_placement, "Ranger", "RAQ")
    assert verdict == "PASS", f"Unexpected RAQ failures: {failures}"
    assert failures == []

    # evaluate_placement_checks Check 4 with scrambled TD text
    td_creative = _make_creative(
        landing_page_url="https://www.ford.com.vn/test-drive/?model=Ranger&series=XLS",
        landing_page_type="TD",
        cta_text="Đang Ky Lai Thu",
        cta_intent="TD",
        extracted_texts=["Ford Ranger XLS", "Đang Ky Lai Thu"],
    )
    td_placement = _make_placement(td_creative)
    verdict_td, failures_td = evaluate_placement_checks(td_placement, "Ranger", "TD")
    assert verdict_td == "PASS", f"Unexpected TD failures: {failures_td}"
    assert failures_td == []

    # render_summary should not emit Check 4 failure for "& Nhận Báo Giả"
    report = CheckReport(
        check_id=1,
        campaign_id=36796573,
        campaign_name="f_vn_t1_ranger_oct26_dec26_sustain",
        advertiser_id=8803572,
        advertiser_name="Ford Vietnam Display",
        target_model="Ranger",
        campaign_type="RAQ",
        check_date="2026-11-18T14:30:00Z",
        check_scope="FULL",
        check_result="PASS",
        total_placements=1,
        passed_placements=1,
        failed_placements=0,
        placements=[raq_placement],
    )
    summary_text = render_summary(report)
    assert "Banner text does not contain a 'RAQ' CTA." not in summary_text


def test_parse_excel_contract_metadata_i6_m6_fallback(tmp_path):
    """When placement table omits Campaign Name/ID, parser falls back to I5 and merged I6:M6."""
    import openpyxl
    from parser import parse_excel_media_plan

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"

    ws["B3"] = "Advertiser ID"
    ws["I3"] = "8803572"
    ws.merge_cells("I3:M3")
    ws["B4"] = "Advertiser Name"
    ws["I4"] = "Ford Vietnam Display"
    ws.merge_cells("I4:M4")
    ws["B5"] = "Campaign ID"
    ws["I5"] = "36854557"
    ws["B6"] = "Campaign Name"
    ws["I6"] = "f_vn_t2_everest_oct26_dec26_sustain_lowerfunnel_td-u704"
    ws.merge_cells("I6:M6")

    # Placement header on row 13 WITHOUT Campaign Name or Campaign ID columns
    ws.cell(13, 2, "Placement ID")
    ws.cell(13, 3, "Placement Name")
    ws.cell(13, 4, "Dimensions")
    ws.cell(13, 5, "JavaScript Tag")

    ws.cell(14, 2, 457704478)
    ws.cell(14, 3, "f_vn_t2_everest_sustain_u704_320x480_cpl_LAVA_TD_Platinum+")
    ws.cell(14, 4, "320x480")
    ws.cell(
        14,
        5,
        "<ins class='dcmads' style='display:inline-block;width:320px;height:480px' "
        "data-dcm-placement='N952192.847587LAVADIGITAL.VN/B36854557.457704478'>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script></ins>",
    )

    xlsx_path = tmp_path / "contract_i6_m6.xlsx"
    wb.save(xlsx_path)

    placements = parse_excel_media_plan(xlsx_path)
    assert len(placements) == 1
    p = placements[0]
    assert p.campaign_id == 36854557
    assert p.campaign_name == "f_vn_t2_everest_oct26_dec26_sustain_lowerfunnel_td-u704"
    assert p.advertiser_id == 8803572
    assert p.advertiser_name == "Ford Vietnam Display"
    assert detect_target_model(p.campaign_name) == "Everest"
    assert detect_campaign_type(p.campaign_name) == "TD"
