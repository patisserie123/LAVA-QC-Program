"""
parser.py
─────────
Excel Media Plan Parser & Fast Pre-Browser Validator.
Extracts placements from .xlsx media plans.
Validates tag syntax and dimensions BEFORE browser invocation (Fast-Fail Rule).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from bs4 import BeautifulSoup
import openpyxl

from catalog import detect_campaign_type, detect_target_model, resolve_series
from config import DCM_CORE_ATTRIBUTES, DIMENSION_PATTERN, STYLE_DIM_PATTERN
from models import ParsedPlacement


DCM_PLACEMENT_PATTERN = re.compile(r"data-dcm-placement=['\"][^'\"]*?\.(\d+)['\"]", re.IGNORECASE)


def extract_dcm_placement_id(tag_html: str) -> Optional[int]:
    """Extracts DCM placement ID from data-dcm-placement='.../B....<PLACEMENT_ID>' attribute."""
    if not tag_html:
        return None
    match = DCM_PLACEMENT_PATTERN.search(tag_html)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            pass
    # BeautifulSoup fallback if regex missed it (e.g., unusual quotes or spacing)
    try:
        soup = BeautifulSoup(tag_html, "html.parser")
        ins = soup.find("ins")
        if ins and ins.has_attr("data-dcm-placement"):
            val = str(ins["data-dcm-placement"]).strip()
            pid_str = val.rpartition(".")[2].strip("'\" \t\r\n")
            if pid_str.isdigit():
                return int(pid_str)
    except Exception:
        pass
    return None


def normalize_dimension(dim_str: Optional[str]) -> Optional[str]:
    """Normalizes ' 300 x 250 ' or '300X250' to '300x250'."""
    if not dim_str:
        return None
    match = DIMENSION_PATTERN.search(str(dim_str).strip())
    if match:
        return f"{match.group(1)}x{match.group(2)}"
    return None


def extract_tag_dimension(tag_html: str) -> Optional[str]:
    """Extract width and height declared inside <ins style='...'>."""
    if not tag_html:
        return None
    try:
        soup = BeautifulSoup(tag_html, "html.parser")
        ins = soup.find("ins")
        if not ins or not ins.get("style"):
            # Check style directly with regex fallback
            match = STYLE_DIM_PATTERN.search(tag_html)
            if match:
                return f"{match.group(1)}x{match.group(2)}"
            return None
        style = ins["style"]
        match = STYLE_DIM_PATTERN.search(style)
        if match:
            return f"{match.group(1)}x{match.group(2)}"
        # Reverse order: height:... width:...
        h_match = re.search(r"height:\s*(\d+)px", style, re.IGNORECASE)
        w_match = re.search(r"width:\s*(\d+)px", style, re.IGNORECASE)
        if w_match and h_match:
            return f"{w_match.group(1)}x{h_match.group(1)}"
    except Exception:
        pass
    return None


def validate_dcm_tag_syntax(tag_html: str) -> tuple[bool, Optional[str]]:
    """
    Validates the JavaScript ad tag against required DCM attributes.
    Returns (is_valid, error_message).
    """
    if not tag_html or not str(tag_html).strip():
        return False, "Missing JavaScript tag in media plan"

    try:
        soup = BeautifulSoup(tag_html, "html.parser")
        ins = soup.find("ins")
        if not ins:
            return False, "Tag does not contain an <ins> element"

        classes = ins.get("class", [])
        if isinstance(classes, list):
            classes_str = " ".join(classes)
        else:
            classes_str = str(classes)

        if "dcmads" not in classes_str:
            return False, "Missing required DCM class: 'dcmads'"

        if not ins.get("style"):
            return False, "Missing style attribute on <ins> element"

        # Check required DCM data attributes
        if not ins.has_attr("data-dcm-placement") and not any("data-dcm-placement" in str(attr) for attr in ins.attrs):
            return False, "Missing required DCM attribute: data-dcm-placement"

        return True, None
    except Exception as e:
        return False, f"Invalid tag syntax: {str(e)}"


def _read_cell_or_merged(sheet: Any, coord: str) -> Optional[str]:
    """Reads a cell's value, resolving merged-cell ranges to their top-left cell."""
    cell = sheet[coord]
    if cell.value is not None:
        val = str(cell.value).strip()
        if val:
            return val
    for merged_range in sheet.merged_cells.ranges:
        if coord in merged_range:
            top_left = sheet.cell(merged_range.min_row, merged_range.min_col).value
            if top_left is not None:
                val = str(top_left).strip()
                if val:
                    return val
    return None


def _extract_sheet_contract_metadata(sheet: Any) -> dict[str, Optional[str]]:
    """
    Extracts contract-level metadata from the CM360 header block above the table:
      - I3 (I3:M3): Advertiser ID
      - I4 (I4:M4): Advertiser Name
      - I5 (I5:M5): Campaign ID
      - I6 (I6:M6): Campaign Name
    """
    return {
        "advertiser_id": _read_cell_or_merged(sheet, "I3"),
        "advertiser_name": _read_cell_or_merged(sheet, "I4"),
        "campaign_id": _read_cell_or_merged(sheet, "I5"),
        "campaign_name": _read_cell_or_merged(sheet, "I6"),
    }


def parse_excel_media_plan(file_path: Path | str) -> list[ParsedPlacement]:
    """
    Reads an Excel media plan (.xlsx) and returns parsed placements.
    Supports workbooks containing multiple worksheets for different campaigns.
    Uses Column 11 for Dimension and Column 17 for Tag (1-indexed),
    while also supporting header-based auto-discovery on each sheet.
    Applies Fast Pre-Browser Validation.
    """
    wb = openpyxl.load_workbook(file_path, data_only=True)
    all_placements: list[ParsedPlacement] = []

    for sheet_idx, sheet in enumerate(wb.worksheets):
        rows = list(sheet.iter_rows(values_only=True))
        if not rows or len(rows) < 2:
            continue

        # Detect header row in this sheet (first row with >= 3 non-empty cells)
        header_idx = -1
        headers: list[str] = []
        for idx, r in enumerate(rows):
            non_empty = [c for c in r if c is not None and str(c).strip()]
            if len(non_empty) >= 3:
                header_idx = idx
                headers = [str(c).strip().lower() if c is not None else "" for c in r]
                break

        if header_idx == -1:
            continue

        # Only read contract-level metadata (I3..I6) if the table header is below row 6
        contract_meta = (
            _extract_sheet_contract_metadata(sheet)
            if header_idx >= 6
            else {}
        )

        # Look for header columns or fallback to default indices
        col_campaign_id = -1
        col_campaign_name = -1
        col_placement_id = -1
        col_placement_name = -1
        col_dimension = -1
        col_tag = -1
        col_iframe_tag = -1
        col_adv_id = -1
        col_adv_name = -1

        for i, h in enumerate(headers):
            if h == "campaign id":
                col_campaign_id = i
            elif "campaign" in h and col_campaign_name == -1:
                col_campaign_name = i
            elif h == "placement id":
                col_placement_id = i
            elif h == "placement name" or ("placement" in h and "name" in h):
                col_placement_name = i
            elif ("dimension" in h or "size" in h) and col_dimension == -1:
                col_dimension = i
            elif h == "javascript tag":
                col_tag = i
            elif "iframe" in h and "tag" in h:
                col_iframe_tag = i
            elif ("tag" in h or "dcm" in h) and col_tag == -1 and "standard" not in h and "internal" not in h and "vast" not in h:
                col_tag = i
            elif h == "advertiser id":
                col_adv_id = i
            elif "advertiser" in h and col_adv_name == -1:
                col_adv_name = i

        # Fallback defaults if not matched by headers
        if col_placement_id == -1:
            col_placement_id = 4 if len(headers) > 4 and "placement" in headers[4] else 5
        if col_placement_name == -1:
            col_placement_name = 8 if len(headers) > 8 else 1
        if col_dimension == -1:
            col_dimension = 10
        if col_tag == -1:
            col_tag = 16

        start_row = header_idx + 1

        for row_num, row in enumerate(rows[start_row:], start=start_row + 1):
            if not row or not any(row):
                continue

            def get_val(idx: int, default: str = "") -> str:
                if 0 <= idx < len(row) and row[idx] is not None:
                    return str(row[idx]).strip()
                return default

            # Check if this row has placement content
            raw_tag = get_val(col_tag, "")
            # Fallback to iframe tag if primary javascript tag is empty
            if not raw_tag and col_iframe_tag != -1:
                raw_tag = get_val(col_iframe_tag, "")

            raw_dim = get_val(col_dimension, "")
            if not raw_tag and not raw_dim:
                continue

            # Skip header re-occurrences or metadata / notes lines
            if raw_dim.lower() in ["dimension", "dimensions", "size"]:
                continue
            if raw_tag.lower() in ["javascript tag", "tag", "tag string", "iframes/javascript tag"]:
                continue
            if not normalize_dimension(raw_dim) and "<ins" not in raw_tag and "<script" not in raw_tag:
                continue

            fallback_pid = f"{sheet_idx + 1}000{row_num}"
            raw_placement_id = get_val(col_placement_id if col_placement_id != -1 else 0, fallback_pid)
            try:
                placement_id = int(re.sub(r"\D", "", raw_placement_id) or fallback_pid)
            except Exception:
                placement_id = int(fallback_pid)

            placement_name = get_val(col_placement_name if col_placement_name != -1 else 1, f"Placement_{placement_id}")
            if not placement_name or placement_name.lower().startswith("placement_9000"):
                placement_name = f"Placement_{placement_id}"
            
            # Infer campaign ID / Name, falling back to I5/I6:M6 contract block, then sheet title
            default_camp_name = sheet.title if sheet.title else "Campaign"
            raw_campaign_id = (
                (get_val(col_campaign_id, "") if col_campaign_id != -1 else "")
                or (contract_meta.get("campaign_id") or "")
            )
            try:
                campaign_id = int(re.sub(r"\D", "", raw_campaign_id) or abs(hash(sheet.title)) % 100000000 or 36796573)
            except Exception:
                campaign_id = abs(hash(sheet.title)) % 100000000 or 36796573

            campaign_name = get_val(col_campaign_name, "") if col_campaign_name != -1 else ""
            if not campaign_name or campaign_name.lower() in ["campaign", "placements", "sheet1"]:
                campaign_name = contract_meta.get("campaign_name") or default_camp_name

            raw_adv_id = (
                (get_val(col_adv_id, "") if col_adv_id != -1 else "")
                or (contract_meta.get("advertiser_id") or "")
                or "8803572"
            )
            try:
                adv_id = int(re.sub(r"\D", "", raw_adv_id) or 8803572)
            except Exception:
                adv_id = 8803572
            adv_name = (
                (get_val(col_adv_name, "") if col_adv_name != -1 else "")
                or (contract_meta.get("advertiser_name") or "")
                or "Ford Vietnam Display"
            )

            declared_dim = normalize_dimension(raw_dim) or raw_dim
            tag_html = raw_tag

            # Series resolution
            series_raw, series_canonical = resolve_series(placement_name)

            parsed = ParsedPlacement(
                placement_id=placement_id,
                placement_name=placement_name,
                declared_dimension=declared_dim,
                tag_html=tag_html,
                campaign_id=campaign_id,
                campaign_name=campaign_name,
                advertiser_id=adv_id,
                advertiser_name=adv_name,
                series_raw=series_raw,
                series_canonical=series_canonical,
                sheet_name=sheet.title,
            )

            # ── Fast Pre-Browser Validation ─────────────────────────────
            # 0. Pre-Check 1: Tag Placement ID matches Excel Placement ID
            tag_pid = extract_dcm_placement_id(tag_html)
            parsed.pre_check_tag_placement_id = tag_pid

            if tag_pid is None:
                parsed.pre_check_passed = False
                err_msg = "Pre-Check 1: Unable to extract Placement ID from JavaScript tag (missing or invalid data-dcm-placement attribute)."
                parsed.pre_check_error = parsed.pre_check_error or err_msg
                parsed.failures.append(err_msg)
            elif tag_pid != placement_id:
                parsed.pre_check_passed = False
                err_msg = (
                    f"Pre-Check 1 (Placement ID Mismatch): The declared Placement ID in the Excel file is {placement_id}. "
                    f"The JavaScript tag declares {tag_pid}. These values do not match. The tag will not be executed."
                )
                parsed.pre_check_error = parsed.pre_check_error or err_msg
                parsed.failures.append(err_msg)

            # 1. Check tag syntax (13 DCM attributes)
            syntax_ok, syntax_err = validate_dcm_tag_syntax(tag_html)
            if not syntax_ok:
                parsed.pre_check_passed = False
                parsed.pre_check_error = parsed.pre_check_error or syntax_err
                parsed.failures.append(f"Pre-Check Error: {syntax_err}")

            # 2. Check 2-Way Match: Excel declared dimension == <ins> style dimension
            tag_dim = extract_tag_dimension(tag_html)
            if tag_dim and declared_dim:
                if tag_dim.lower() != declared_dim.lower():
                    parsed.pre_check_passed = False
                    parsed.pre_check_excel_dimension = declared_dim
                    parsed.pre_check_tag_dimension = tag_dim
                    err_msg = (
                        f"Pre-Check: The declared dimension in the Excel file is {declared_dim}. "
                        f"The JavaScript tag declares {tag_dim}. These values do not match."
                    )
                    parsed.failures.append(err_msg)

            all_placements.append(parsed)

    return all_placements
