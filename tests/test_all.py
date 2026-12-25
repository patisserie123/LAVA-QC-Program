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
from parser import validate_dcm_tag_syntax, extract_tag_dimension, normalize_dimension, extract_dcm_placement_id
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
        "data-dcm-placement='N1234/B5678.90123' data-dcm-rendering-mode='script' data-dcm-https-only>"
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
        landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS&dclid=%edclid!&fcid=98765",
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

    verdict, failures, warnings = evaluate_placement_checks(placement_pass, "Ranger", "RAQ")
    assert verdict == "PASS"
    assert len(failures) == 0
    assert len(warnings) == 0

    # Test failure: Brand safety did not fire & Model mismatch
    creative_fail = Creative(
        creative_id=2,
        rotation_percentage=10.0,
        rendered_dimension="300x250",
        adsafe_observed=False,
        landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Everest&dclid=%edclid!&fcid=98765",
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
    verdict, failures, warnings = evaluate_placement_checks(placement_fail, "Ranger", "RAQ")
    assert verdict in ("FAIL", "FAIL_WARNING")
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
        check_folder_path="/tmp/output/36796573/checks/1",
        placements=[placement],
    )
    summary_text = render_summary(report)
    assert "# Quality Control Audit Report" in summary_text
    assert "Overall Verdict: ✅ PASS" in summary_text
    assert "Check Folder: /tmp/output/36796573/checks/1" in summary_text
    assert "Total Placements: 1" in summary_text
    assert "Passed Placements: 1" in summary_text


def _make_creative(**overrides) -> Creative:
    defaults = dict(
        creative_id=1,
        rotation_percentage=100.0,
        rendered_dimension="300x250",
        adsafe_observed=True,
        landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS&dclid=%edclid!&fcid=98765",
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
    v, f, w = evaluate_placement_checks(_make_placement(_make_creative()), "Ranger", "RAQ")
    assert v == "PASS" and not f and not w

    # 2. TD campaign + TD CTA -> PASS
    td_c = _make_creative(
        landing_page_url="https://www.ford.com.vn/test-drive/?model=Ranger&series=XLS&dclid=%edclid!&fcid=98765",
        landing_page_type="TD",
        cta_text="Lái Thử Ngay",
        cta_intent="TD",
        extracted_texts=["Ford Ranger XLS", "Lái Thử Ngay"],
    )
    v, f, w = evaluate_placement_checks(_make_placement(td_c), "Ranger", "TD")
    assert v == "PASS" and not f and not w

    # 3. RAQ campaign + TD CTA only -> PASS Check 4 (any RAQ/TD CTA is valid; Check 5 handles intent)
    c_td_only = _make_creative(extracted_texts=["Ford Ranger XLS", "Lái Thử Ngay"], cta_intent=None)
    v, f, w = evaluate_placement_checks(_make_placement(c_td_only), "Ranger", "RAQ")
    assert v == "PASS" and not f and not w

    # 4. TD campaign + RAQ CTA only -> PASS Check 4 (any RAQ/TD CTA is valid; Check 5 handles intent)
    c_raq_only = _make_creative(
        landing_page_url="https://www.ford.com.vn/test-drive/?model=Ranger&series=XLS&dclid=%edclid!&fcid=98765",
        landing_page_type="TD",
        cta_intent=None,
        extracted_texts=["Ford Ranger XLS", "Yêu Cầu Báo Giá"],
    )
    v, f, w = evaluate_placement_checks(_make_placement(c_raq_only), "Ranger", "TD")
    assert v == "PASS" and not f and not w

    # 5. Text detected, no CTA at all -> WARNING Check 4
    c_no_cta = _make_creative(extracted_texts=["Ford Ranger XLS", "Khám Phá Ngay"], cta_intent=None)
    v, f, w = evaluate_placement_checks(_make_placement(c_no_cta), "Ranger", "RAQ")
    assert v == "WARNING" and not f
    assert any("Check 4 (Text & CTA)" in msg and "Human verification of CTA required" in msg for msg in w)

    # 6. No text detected, OCR succeeded -> WARNING Check 4
    c_no_text = _make_creative(extracted_texts=[], ocr_status="no_text", cta_intent=None)
    v, f, w = evaluate_placement_checks(_make_placement(c_no_text), "Ranger", "RAQ")
    assert v == "WARNING" and not f
    assert any("Check 4 (Text & CTA)" in msg and "Human verification of CTA required" in msg for msg in w)

    # 7. OCR infrastructure error -> WARNING Check 4
    c_ocr_err = _make_creative(extracted_texts=[], ocr_status="failed", cta_intent=None)
    v, f, w = evaluate_placement_checks(_make_placement(c_ocr_err), "Ranger", "RAQ")
    assert v == "WARNING" and not f
    assert any("Check 4 (Text & CTA)" in msg and "Human verification of CTA required" in msg for msg in w)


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
    verdict, failures, warnings = evaluate_placement_checks(raq_placement, "Ranger", "RAQ")
    assert verdict == "PASS", f"Unexpected RAQ failures: {failures}, warnings: {warnings}"
    assert failures == []
    assert warnings == []

    # evaluate_placement_checks Check 4 with scrambled TD text
    td_creative = _make_creative(
        landing_page_url="https://www.ford.com.vn/test-drive/?model=Ranger&series=XLS&dclid=%edclid!&fcid=98765",
        landing_page_type="TD",
        cta_text="Đang Ky Lai Thu",
        cta_intent="TD",
        extracted_texts=["Ford Ranger XLS", "Đang Ky Lai Thu"],
    )
    td_placement = _make_placement(td_creative)
    verdict_td, failures_td, warnings_td = evaluate_placement_checks(td_placement, "Ranger", "TD")
    assert verdict_td == "PASS", f"Unexpected TD failures: {failures_td}, warnings: {warnings_td}"
    assert failures_td == []
    assert warnings_td == []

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


def test_parse_excel_contract_metadata_i6_m6_fallback(tmp_path, monkeypatch):
    """When placement table omits Campaign Name/ID, parser falls back to I5 and merged I6:M6."""
    import openpyxl
    import parser as parser_mod
    from parser import parse_excel_media_plan

    monkeypatch.setattr(parser_mod, "validate_excel_format", lambda *a, **kw: [])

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


def test_extract_dcm_placement_id_complex_url():
    tag = (
        "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' "
        "data-dcm-placement='N952192.847587LAVADIGITAL.VN/B36796573.457100080' "
        "data-dcm-rendering-mode='script'></ins>"
    )
    assert extract_dcm_placement_id(tag) == 457100080


def test_pre_check_1_placement_id_mismatch(tmp_path):
    import openpyxl
    from parser import parse_excel_media_plan

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Campaign1"

    ws["B2"] = "Contract Information"
    ws.merge_cells("B2:M2")
    for r, label, val in [
        (3, "Advertiser ID", 8803572),
        (4, "Advertiser Name", "Ford Vietnam Display"),
        (5, "Campaign ID", 36796573),
        (6, "Campaign Name", "Ranger Campaign"),
    ]:
        ws[f"B{r}"] = label
        ws.merge_cells(f"B{r}:H{r}")
        ws[f"I{r}"] = val
        ws.merge_cells(f"I{r}:M{r}")

    row13_headers = [
        "Advertiser ID", "Advertiser Name", "Campaign ID", "Campaign Name",
        "Placement ID", "Placement External ID", "Site", "Placement Name",
        "Placement Compatibility", "Dimensions", "Start Date", "End Date",
        "Standard Tag", "Iframes/JavaScript Tag", "Internal Redirect Tag", "JavaScript Tag",
    ]
    for col_idx, header in enumerate(row13_headers, start=2):
        ws.cell(13, col_idx, header)

    tag = (
        "<ins class='dcmads' style='display:inline-block;width:300px;height:250px' "
        "data-dcm-placement='N952192.847587LAVADIGITAL.VN/B36796573.457100080'></ins>"
    )

    # Row 14: Mismatch (Excel = 111111, Tag = 457100080)
    row14 = [8803572, "Ford Vietnam Display", 36796573, "Ranger Campaign",
             111111, "", "SiteA", "f_vn_t1_ranger_300x250_raq-XLS",
             "Display", "300x250", "2026-10-01", "2026-12-31", "", "", "", tag]
    for col_idx, val in enumerate(row14, start=2):
        ws.cell(14, col_idx, val)

    # Row 15: Match (Excel = 457100080, Tag = 457100080)
    row15 = [8803572, "Ford Vietnam Display", 36796573, "Ranger Campaign",
             457100080, "", "SiteA", "f_vn_t1_ranger_300x250_raq-XLS",
             "Display", "300x250", "2026-10-01", "2026-12-31", "", "", "", tag]
    for col_idx, val in enumerate(row15, start=2):
        ws.cell(15, col_idx, val)

    xlsx_path = tmp_path / "precheck1.xlsx"
    wb.save(xlsx_path)

    placements = parse_excel_media_plan(xlsx_path)
    assert len(placements) == 2

    p_mismatch = placements[0]
    assert p_mismatch.pre_check_passed is False
    assert p_mismatch.pre_check_tag_placement_id == 457100080
    assert any("Pre-Check 1 (Placement ID Mismatch)" in f for f in p_mismatch.failures)

    p_match = placements[1]
    assert p_match.pre_check_passed is True
    assert p_match.pre_check_tag_placement_id == 457100080
    assert p_match.failures == []


def test_check_4_ocr_failure_triggers_yellow():
    c = _make_creative(extracted_texts=[], ocr_status="failed", ocr_error="Timeout", cta_intent=None)
    p = _make_placement(c)
    verdict, failures, warnings = evaluate_placement_checks(p, "Ranger", "RAQ")
    assert verdict == "WARNING"
    assert failures == []
    assert len(warnings) == 1
    assert "⚠️" in warnings[0]
    assert "Human verification of CTA required" in warnings[0]


def test_check_8_dclid_valid_cases():
    valid_dclids = [
        "%edclid!",
        "%EDCLID!",
        "%25edclid!",
        "CM-h95_typgDFfqIuQUdrmw0HQ",
    ]
    for token in valid_dclids:
        url = f"https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS&dclid={token}&fcid=abc123"
        c = _make_creative(landing_page_url=url)
        v, f, w = evaluate_placement_checks(_make_placement(c), "Ranger", "RAQ")
        assert v == "PASS", f"Expected PASS for dclid={token}, got {v} with warnings={w}"
        assert not f and not w


def test_check_8_dclid_invalid_cases():
    invalid_urls = [
        "https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS&fcid=abc123",
        "https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS&dclid=&fcid=abc123",
        "https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS&dclid=clid!&fcid=abc123",
        "https://www.ford.com.vn/request-a-quote/?model=Ranger&series=XLS&dclid=\ufffdclid!&fcid=abc123",
    ]
    for url in invalid_urls:
        c = _make_creative(landing_page_url=url)
        v, f, w = evaluate_placement_checks(_make_placement(c), "Ranger", "RAQ")
        assert v == "WARNING"
        assert not f
        assert any("dclid macro not found" in msg for msg in w), f"Missing dclid warning for {url}: {w}"


def test_check_8_fcid():
    # Valid non-empty fcid
    c_ok = _make_creative(landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger&dclid=%edclid!&fcid=123")
    v, f, w = evaluate_placement_checks(_make_placement(c_ok), "Ranger", "RAQ")
    assert v == "PASS" and not w

    # Missing fcid
    c_missing = _make_creative(landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger&dclid=%edclid!")
    v, f, w = evaluate_placement_checks(_make_placement(c_missing), "Ranger", "RAQ")
    assert v == "WARNING" and not f
    assert any("fcid is empty" in msg for msg in w)

    # Empty fcid=
    c_empty = _make_creative(landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger&dclid=%edclid!&fcid=")
    v, f, w = evaluate_placement_checks(_make_placement(c_empty), "Ranger", "RAQ")
    assert v == "WARNING" and not f
    assert any("fcid is empty" in msg for msg in w)


def test_4_state_verdicts():
    # 1. Clean PASS
    v, f, w = evaluate_placement_checks(_make_placement(_make_creative()), "Ranger", "RAQ")
    assert v == "PASS" and not f and not w

    # 2. WARNING only (Check 8 missing fcid)
    c_warn = _make_creative(landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger&dclid=%edclid!")
    v, f, w = evaluate_placement_checks(_make_placement(c_warn), "Ranger", "RAQ")
    assert v == "WARNING" and not f and len(w) == 1

    # 3. FAIL only (Brand safety failed, tracking ok, CTA ok)
    c_fail = _make_creative(adsafe_observed=False)
    v, f, w = evaluate_placement_checks(_make_placement(c_fail), "Ranger", "RAQ")
    assert v == "FAIL" and len(f) == 1 and not w

    # 4. FAIL_WARNING (Brand safety failed + Check 4 OCR failed)
    c_fw = _make_creative(adsafe_observed=False, extracted_texts=[], ocr_status="failed", cta_intent=None)
    v, f, w = evaluate_placement_checks(_make_placement(c_fw), "Ranger", "RAQ")
    assert v == "FAIL_WARNING" and len(f) == 1 and len(w) == 1


def test_summary_folder_path_and_4_bucket_counts():
    p_pass = _make_placement(_make_creative())
    p_pass.verdict = "PASS"

    p_warn = _make_placement(_make_creative(landing_page_url="https://www.ford.com.vn/request-a-quote/?model=Ranger&dclid=%edclid!"))
    p_warn.placement_id = 2
    p_warn.verdict = "WARNING"
    p_warn.warnings = ["⚠️ Check 8 (Tracking): Creative 1: fcid is empty"]

    p_fail = _make_placement(_make_creative(adsafe_observed=False))
    p_fail.placement_id = 3
    p_fail.verdict = "FAIL"
    p_fail.failures = ["Check 2 (Brand Safety): Creative 1: The fw.adsafe script did not fire."]

    p_fw = _make_placement(_make_creative(adsafe_observed=False, extracted_texts=[]))
    p_fw.placement_id = 4
    p_fw.verdict = "FAIL_WARNING"
    p_fw.failures = ["Check 2 (Brand Safety): Creative 1: The fw.adsafe script did not fire."]
    p_fw.warnings = ["⚠️ Check 4 (Text & CTA): Creative 1: Human verification of CTA required."]

    report = CheckReport(
        check_id=1,
        campaign_id=36796573,
        campaign_name="f_vn_t1_ranger_oct26_dec26_sustain",
        advertiser_id=8803572,
        advertiser_name="Ford Vietnam Display",
        target_model="Ranger",
        campaign_type="RAQ",
        check_date="2026-12-11T10:00:00Z",
        check_scope="FULL",
        check_result="FAIL_WARNING",
        total_placements=4,
        passed_placements=1,
        warning_placements=1,
        failed_placements=1,
        fail_warning_placements=1,
        check_folder_path="/Users/test/output/36796573/checks/1",
        placements=[p_pass, p_warn, p_fail, p_fw],
    )
    summary = render_summary(report)
    assert "- Check Folder: /Users/test/output/36796573/checks/1" in summary
    assert "- Overall Verdict: ❌ FAIL ⚠️" in summary
    assert "- Passed Placements: 1" in summary
    assert "- Warning Placements: 1" in summary
    assert "- Failed Placements: 1" in summary
    assert "- Fail + Warning Placements: 1" in summary
    assert "Warnings (Human Verification / Tracking ⚠️):" in summary
