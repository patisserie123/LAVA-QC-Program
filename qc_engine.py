"""
qc_engine.py
────────────
The 6-Point Quality Control Validation Engine.
Runs validation checks in one unified pass and reports all independent failures at once.
"""

from __future__ import annotations

import re
from typing import Any, Optional
from catalog import FORD_SERIES_ALIAS_MAP, MODEL_FAMILY_MAP, OFFICIAL_MODELS, has_cta_match
from models import Creative, Placement


def evaluate_placement_checks(
    placement: Placement,
    target_model: str,
    campaign_type: str,
) -> tuple[str, list[str]]:
    """
    Evaluates Checks 1 through 7 on a placement.
    Returns (verdict, failures).
    verdict is 'PASS' or 'FAIL'.
    """
    failures: list[str] = []

    # If already failed pre-check, keep those failures and return FAIL
    if not placement.pre_check_passed:
        return "FAIL", list(placement.failures)

    # ── Check 1: Load Check (Gate Check) ─────────────────────────
    if not placement.creatives:
        failures.append("Check 1 (Load): The banner did not load. No creatives were discovered.")
        return "FAIL", failures

    target_model_clean = target_model.strip().lower()
    canonical_series = placement.series_canonical.strip() if placement.series_canonical else None

    # Evaluate per-creative checks (Checks 2, 3, 4, 5, 6)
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

        # ── Check 4: Text Extraction & CTA Presence ──────────────────
        ocr_status = getattr(c, "ocr_status", "not_run")
        if ocr_status == "failed":
            failures.append(
                f"Check 4 (Text & CTA — OCR ERROR): Creative {c_id}: "
                f"OCR infrastructure failed. This creative cannot be evaluated for CTA compliance."
            )
        elif not c.extracted_texts:
            failures.append(
                f"Check 4 (Text & CTA): Creative {c_id}: No text was extracted from the banner screenshot. "
                f"Expected a visible '{campaign_type}' CTA."
            )
        else:
            full_ocr_text = " ".join(c.extracted_texts)
            if not has_cta_match(full_ocr_text, campaign_type):
                failures.append(
                    f"Check 4 (Text & CTA): Creative {c_id}: Banner text found but no '{campaign_type}' "
                    f"CTA detected."
                )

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

    verdict = "FAIL" if failures else "PASS"
    return verdict, failures
