"""
models.py
─────────
Shared Domain Dataclasses & Contracts.
Must NOT import any internal project modules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ParsedPlacement:
    campaign_id: int
    campaign_name: str
    advertiser_id: int
    advertiser_name: str
    placement_id: int
    placement_name: str
    declared_dimension: str
    tag_html: str
    series_raw: Optional[str] = None
    series_canonical: Optional[str] = None
    pre_check_passed: bool = True
    pre_check_excel_dimension: Optional[str] = None
    pre_check_tag_dimension: Optional[str] = None
    pre_check_error: Optional[str] = None
    pre_check_tag_placement_id: Optional[int] = None
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sheet_name: Optional[str] = None


@dataclass
class Creative:
    creative_id: int
    rotation_percentage: float
    rendered_dimension: str
    adsafe_observed: bool
    landing_page_url: Optional[str]
    landing_page_model: Optional[str]
    landing_page_series: Optional[str]
    landing_page_type: Optional[str]   # 'RAQ' | 'TD' | None
    cta_text: Optional[str]
    cta_intent: Optional[str]          # 'RAQ' | 'TD' | None
    screenshot_path: Optional[str]
    extracted_texts: list[str] = field(default_factory=list)
    rotation_fraction: Optional[str] = None
    ocr_status: str = "not_run"       # "success" | "no_text" | "failed" | "not_run"
    ocr_error: Optional[str] = None
    ocr_error_code: Optional[str] = None
    is_static: Optional[bool] = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class Placement:
    placement_id: int
    placement_name: str
    series_raw: Optional[str]
    series_canonical: Optional[str]
    declared_dimension: str
    tag_path: str
    pre_check_passed: bool
    verdict: str                        # 'PASS' | 'WARNING' | 'FAIL' | 'FAIL_WARNING'
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    creatives: list[Creative] = field(default_factory=list)
    pre_check_excel_dimension: Optional[str] = None
    pre_check_tag_dimension: Optional[str] = None
    pre_check_error: Optional[str] = None
    pre_check_tag_placement_id: Optional[int] = None
    outcome: str = "SUCCESS"            # 'SUCCESS' | 'PARTIAL_SUCCESS' | 'NO_CREATIVE_DISCOVERED' | 'CAPTURE_FAILURE' | 'TIMEOUT'
    sheet_name: Optional[str] = None
    folder_path: Optional[str] = None
    tag_html: Optional[str] = None


@dataclass
class CheckReport:
    check_id: int
    campaign_id: int
    campaign_name: str
    advertiser_id: int
    advertiser_name: str
    target_model: str
    campaign_type: str                  # 'RAQ' | 'TD' | 'undefined'
    check_date: str                     # ISO 8601
    check_scope: str                    # 'FULL' | 'TAG_AUDIT'
    check_result: str                   # 'PASS' | 'WARNING' | 'FAIL' | 'FAIL_WARNING' | 'CANCELLED'
    total_placements: int
    passed_placements: int
    failed_placements: int
    warning_placements: int = 0
    fail_warning_placements: int = 0
    check_folder_path: Optional[str] = None
    placements: list[Placement] = field(default_factory=list)
    cancellation_notice: Optional[str] = None
