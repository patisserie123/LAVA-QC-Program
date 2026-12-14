"""
qc_engine.py
────────────
The 6-Point Quality Control Validation Engine.
Runs validation checks in one unified pass and reports all independent failures at once.
"""

from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import urlparse
from catalog import FORD_SERIES_ALIAS_MAP, MODEL_FAMILY_MAP, OFFICIAL_MODELS, has_cta_match
from models import Creative, Placement


def evaluate_placement_checks(
    placement: Placement,
    target_model: str,
    campaign_type: str,
) -> tuple[str, list[str], list[str]]:
    """
    Evaluates Checks 1 through 8 on a placement.
    Returns (verdict, failures, warnings).
    verdict is 'PASS', 'WARNING', 'FAIL', or 'FAIL_WARNING'.
    """
    failures: list[str] = []
    warnings: list[str] = []

    # If already failed pre-check, keep those failures and return FAIL
    if not placement.pre_check_passed:
        return "FAIL", list(placement.failures), []

    # ── Check 1: Load Check (Gate Check) ─────────────────────────
    if not placement.creatives:
        failures.append("Check 1 (Load): The banner did not load. No creatives were discovered.")
        return "FAIL", failures, []

    target_model_clean = target_model.strip().lower()
    canonical_series = placement.series_canonical.strip() if placement.series_canonical else None

    # Evaluate per-creative checks (Checks 2, 3, 4, 5, 6, 7, 8)
    for c in placement.creatives:
        c_id = c.creative_id

        # ── Check 2: Brand Safety Check ──────────────────────────
        # fw.adsafe must fire on 100% of impressions for this creative
        if not c.adsafe_observed:
            failures.append(f"Check 2 (Brand Safety): Creative {c_id}: The fw.adsafe script did not fire.")

        # ── Check 3: Dimension Alignment ─────────────────────────
        # Excel declared size == rendered DOM bounding box
        if c.rendered_dimension and placement.declared_dimension:
            if c.rendered_dimension.lower() != placement.declared_dimension.lower():
                failures.append(
                    f"Check 3 (Dimensions): Creative {c_id}: Rendered size is {c.rendered_dimension}, "
                    f"declared size is {placement.declared_dimension}."
                )

        # ── Check 4: Text Extraction & CTA Presence (Yellow Warning ⚠️) ──
        ocr_status = getattr(c, "ocr_status", "not_run")
        if ocr_status == "failed":
            msg = (
                f"⚠️ Check 4 (Text & CTA): Creative {c_id}: Human verification of CTA required. "
                f"(OCR engine failure: {c.ocr_error or 'unknown error'})"
            )
            warnings.append(msg)
            c.warnings.append(msg)
        elif not c.extracted_texts:
            msg = (
                f"⚠️ Check 4 (Text & CTA): Creative {c_id}: Human verification of CTA required. "
                f"(No text extracted from banner screenshot)"
            )
            warnings.append(msg)
            c.warnings.append(msg)
        else:
            full_ocr_text = " ".join(c.extracted_texts)
            if not has_cta_match(full_ocr_text, campaign_type):
                msg = (
                    f"⚠️ Check 4 (Text & CTA): Creative {c_id}: Human verification of CTA required. "
                    f"(No '{campaign_type}' CTA detected in extracted text)"
                )
                warnings.append(msg)
                c.warnings.append(msg)

        # ── Check 5: Campaign Type & CTA Alignment ───────────────
        if c.cta_intent and c.cta_intent.upper() != campaign_type.upper():
            failures.append(
                f"Check 5 (CTA Intent): Creative {c_id}: CTA button intent is '{c.cta_intent}'. "
                f"The campaign requires '{campaign_type}'."
            )

        if c.landing_page_type and c.landing_page_type.upper() != campaign_type.upper():
            failures.append(
                f"Check 5 (Landing Page Type): Creative {c_id}: Landing page type is '{c.landing_page_type}'. "
                f"The campaign requires '{campaign_type}'."
            )

        # ── Check 6: Vehicle Model Match ─────────────────────────
        # Landing page model check (with Ranger Raptor -> Ranger family equivalence)
        target_family = MODEL_FAMILY_MAP.get(target_model, target_model).strip().lower()
        if c.landing_page_model:
            lp_model_clean = c.landing_page_model.strip().lower()
            lp_family = MODEL_FAMILY_MAP.get(c.landing_page_model.strip(), c.landing_page_model).strip().lower()
            if (
                target_model_clean not in lp_model_clean
                and lp_model_clean not in target_model_clean
                and target_family != lp_family
            ):
                failures.append(
                    f"Check 6 (Model Match): Creative {c_id}: Landing page URL specifies the "
                    f"'{c.landing_page_model}' model. The campaign requires the '{target_model}' model."
                )

        # Banner creative text check for model
        if c.extracted_texts:
            full_text = " ".join(c.extracted_texts).lower()
            other_known_models = [m.lower() for m in OFFICIAL_MODELS]
            # Flag if an explicitly different model is prominently stated
            for other_m in other_known_models:
                other_family = MODEL_FAMILY_MAP.get(other_m.title(), other_m).lower()
                if (
                    other_m in full_text
                    and other_m != target_model_clean
                    and other_family != target_family
                    and target_model_clean not in full_text
                ):
                    failures.append(
                        f"Check 6 (Model Match): Creative {c_id}: Banner creative text mentions '{other_m.title()}', "
                        f"expected target model '{target_model}'."
                    )
                    break

        # ── Check 7: Vehicle Series Match ────────────────────────
        # Omitting series in banner text or landing page is valid.
        # Only fail if landing page or banner text explicitly specifies a conflicting series.
        if canonical_series and canonical_series.lower() not in ["no series", "other variant"]:
            can_series_clean = canonical_series.strip().lower()
            if c.landing_page_series:
                lp_series_clean = c.landing_page_series.strip().lower()
                if lp_series_clean != can_series_clean and can_series_clean not in lp_series_clean:
                    failures.append(
                        f"Check 7 (Series Match): Creative {c_id}: Landing page specifies '{c.landing_page_series}' "
                        f"series, expected '{canonical_series}'."
                    )

            if c.extracted_texts:
                full_banner_text = " ".join(c.extracted_texts).lower()
                for alias_key, alias_canonical in FORD_SERIES_ALIAS_MAP.items():
                    alias_can_lower = alias_canonical.lower()
                    if alias_can_lower in ["other variant", can_series_clean]:
                        continue
                    if re.search(rf"\b{re.escape(alias_key.lower())}\b", full_banner_text):
                        if alias_can_lower not in can_series_clean and can_series_clean not in alias_can_lower:
                            failures.append(
                                f"Check 7 (Series Match): Creative {c_id}: Creative specifies '{alias_canonical}' "
                                f"series, expected '{canonical_series}'."
                            )
                            break

        # ── Check 8: URL Tracking Parameters (dclid & fcid — Yellow Warning ⚠️) ──
        if not c.landing_page_url:
            msg = f"⚠️ Check 8 (Tracking): Creative {c_id}: dclid macro not found (no landing page URL)"
            warnings.append(msg)
            c.warnings.append(msg)
            msg_fcid = f"⚠️ Check 8 (Tracking): Creative {c_id}: fcid is empty (no landing page URL)"
            warnings.append(msg_fcid)
            c.warnings.append(msg_fcid)
        else:
            parsed_lp = urlparse(c.landing_page_url)
            raw_query = parsed_lp.query

            # 8a. dclid check:
            # Acceptable: '%edclid!', '%EDCLID!', '%25edclid!', or non-empty expanded value.
            # Invalid: missing, empty, bare 'clid!', or replacement char '\ufffd'.
            dclid_match = re.search(r"(?:^|&)dclid=([^&]*)", raw_query, re.IGNORECASE)
            dclid_val = dclid_match.group(1).strip() if dclid_match else ""
            if not dclid_val or "\ufffd" in dclid_val or dclid_val.lower() == "clid!":
                msg = f"⚠️ Check 8 (Tracking): Creative {c_id}: dclid macro not found"
                warnings.append(msg)
                c.warnings.append(msg)

            # 8b. fcid check: must have a non-empty value
            fcid_match = re.search(r"(?:^|&)fcid=([^&]*)", raw_query, re.IGNORECASE)
            fcid_val = fcid_match.group(1).strip() if fcid_match else ""
            if not fcid_val:
                msg = f"⚠️ Check 8 (Tracking): Creative {c_id}: fcid is empty"
                warnings.append(msg)
                c.warnings.append(msg)

    if failures and warnings:
        verdict = "FAIL_WARNING"
    elif failures:
        verdict = "FAIL"
    elif warnings:
        verdict = "WARNING"
    else:
        verdict = "PASS"

    return verdict, failures, warnings
