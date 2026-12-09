"""
reporter/template.py
────────────────────
Deterministic ASD-STE100 summary.md generator.

Reads a report.json dataclass (or dict) and writes a summary.md file.
No LLM is required. Every sentence is ≤ 20 words, active voice, one fact per sentence.

Usage
-----
    from reporter.template import render_summary
    render_summary(report, output_path="output/36796573/checks/1/summary.md")
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

from catalog import has_cta_match
from models import CheckReport, Creative, Placement


# ──────────────────────────────────────────────
#  Check ID → human label mapping
# ──────────────────────────────────────────────

_CHECK_LABELS: dict[int, str] = {
    1: "Load",
    2: "Brand Safety",
    3: "Dimensions",
    4: "Text & CTA",
    5: "Campaign Type & CTA",
    6: "Vehicle Model",
    7: "Vehicle Series",
}


# ──────────────────────────────────────────────
#  Sentence builders (ASD-STE100)
#  Rules:
#  • ≤ 20 words per sentence
#  • Active voice
#  • One fact per sentence
#  • No "however", "therefore", "unfortunately"
# ──────────────────────────────────────────────

def _fmt_pct(pct: float) -> str:
    """'90.0' → '90%'  |  '33.33' → '33%'"""
    return f"{round(pct)}%"


def _fmt_rotation(c: Creative) -> str:
    """Formats percentage with optional fractional count, e.g. '79% (11/14)'."""
    pct_str = _fmt_pct(c.rotation_percentage)
    return f"{pct_str} ({c.rotation_fraction})" if c.rotation_fraction else pct_str


def _series_label(p: Placement) -> str:
    return p.series_canonical if p.series_canonical else "No Series"


def _creative_failures(c: Creative, target_model: str, campaign_type: str) -> list[str]:
    """Return one ASD-STE100 sentence per failure detected on a creative."""
    lines: list[str] = []

    # Check 2 — Brand Safety
    if not c.adsafe_observed:
        lines.append(f"The fw.adsafe script did not fire.")

    # Check 4 — Text & CTA
    if c.ocr_status == "failed":
        lines.append("OCR could not extract text due to an internal error.")
    elif not c.extracted_texts:
        lines.append(f"No text was extracted from the banner. Expected a '{campaign_type}' CTA.")
    else:
        full_text = " ".join(c.extracted_texts)
        if not has_cta_match(full_text, campaign_type):
            lines.append(f"Banner text does not contain a '{campaign_type}' CTA.")

    # Check 5 — CTA intent
    if c.cta_intent and c.cta_intent != campaign_type:
        lines.append(
            f"The CTA button intent is '{c.cta_intent}'. "
            f"The campaign requires '{campaign_type}'."
        )

    # Check 5 — Landing page type
    if c.landing_page_type and c.landing_page_type != campaign_type:
        lines.append(
            f"The landing page type is '{c.landing_page_type}'. "
            f"The campaign requires '{campaign_type}'."
        )

    # Check 6 — Model match
    if c.landing_page_model and c.landing_page_model.lower() != target_model.lower():
        lines.append(
            f"The landing page URL specifies the {c.landing_page_model} model. "
            f"The campaign requires the {target_model} model."
        )

    # Check 6 — Series match (only reported when explicitly wrong, not when absent)
    # A missing series= in the URL is a pass per plan rules; we only flag a mismatch.
    # The placement-level failures list covers this case; nothing extra needed here.

    return lines


def _pre_check_block(p: Placement) -> list[str]:
    """Lines for a placement that failed the pre-browser validator."""
    lines: list[str] = []
    if p.pre_check_excel_dimension and p.pre_check_tag_dimension:
        lines.append(f"- Pre-Check: The declared dimension in the Excel file is {p.pre_check_excel_dimension}.")
        lines.append(f"- Pre-Check: The JavaScript tag declares {p.pre_check_tag_dimension}.")
        lines.append(f"- These values do not match. The browser check was skipped.")
    elif p.pre_check_error:
        lines.append(f"- Pre-Check Error: {p.pre_check_error}")
        lines.append(f"- The browser check was skipped.")
    else:
        lines.append(f"- Pre-Check: The tag structure is invalid. The browser check was skipped.")
    return lines


def _check_3_dimension_failure(c: Creative, declared: str) -> list[str]:
    """Return Check 3 sentence if rendered dimension mismatches the declared dimension."""
    lines: list[str] = []
    if c.rendered_dimension and c.rendered_dimension != declared:
        lines.append(
            f"The rendered size is {c.rendered_dimension}. "
            f"The declared size is {declared}. These values do not match."
        )
    return lines


def _format_landing_queries(url: Optional[str]) -> list[str]:
    """Returns ASD-STE100 lines detailing query parameters from landing page URL."""
    lines: list[str] = []
    if not url:
        lines.append("- Landing Page URL: None")
        lines.append("- Landing Page Queries: None")
        return lines

    lines.append(f"- Landing Page URL: {url}")
    parsed = urlparse(url)
    if not parsed.query:
        lines.append("- Landing Page Queries: None")
        return lines

    query_dict = parse_qs(parsed.query, keep_blank_values=True)
    lines.append("- Landing Page Queries:")
    for k, v_list in sorted(query_dict.items()):
        val_str = ", ".join(v_list)
        lines.append(f"  - {k}: {val_str}")
    return lines


def _format_extracted_text(texts: list[str]) -> list[str]:
    """Returns ASD-STE100 lines detailing text extracted from banner image and DOM."""
    lines: list[str] = []
    if not texts:
        lines.append("- Text Extraction: None")
        return lines

    lines.append("- Text Extraction from Image:")
    for t in texts:
        cleaned = " ".join(str(t).split())
        if cleaned:
            lines.append(f"  - \"{cleaned}\"")
    return lines


def _format_placement_tag(p: Placement) -> list[str]:
    """Returns markdown lines containing the full placement HTML + JS tag string."""
    tag_str = (p.tag_html or "").strip()
    if not tag_str and p.tag_path:
        tag_file = Path(p.tag_path)
        if tag_file.exists() and tag_file.is_file():
            try:
                tag_str = tag_file.read_text(encoding="utf-8").strip()
            except Exception:
                tag_str = ""
    if not tag_str:
        return []
    return [
        "- Placement Tag:",
        "```html",
        tag_str,
        "```",
    ]


# ──────────────────────────────────────────────
#  Series breakdown helper
# ──────────────────────────────────────────────

def _series_breakdown(placements: list[Placement]) -> dict[str, dict]:
    """
    Returns:
        { "XLS": {"total": 6, "passed": 5, "failed": 1}, ... }
    Ordered by series label.
    """
    tally: dict[str, dict] = defaultdict(lambda: {"total": 0, "passed": 0, "failed": 0})
    for p in placements:
        label = _series_label(p)
        tally[label]["total"] += 1
        if p.verdict == "PASS":
            tally[label]["passed"] += 1
        else:
            tally[label]["failed"] += 1
    return dict(sorted(tally.items()))


# ──────────────────────────────────────────────
#  Main renderer
# ──────────────────────────────────────────────

def render_summary(report: CheckReport) -> str:
    """
    Render the full summary.md content as a string.
    Call write_summary() to also save it to disk.
    """
    lines: list[str] = []

    # ── Header ──────────────────────────────────────────────────────────
    lines += [
        "# Quality Control Audit Report",
        "",
        "## Campaign Summary",
        f"- Campaign ID: {report.campaign_id}",
        f"- Campaign Name: {report.campaign_name}",
        f"- Advertiser ID: {report.advertiser_id}",
        f"- Advertiser Name: {report.advertiser_name}",
        f"- Target Vehicle Model: {report.target_model}",
        f"- Target Campaign Type: {report.campaign_type}",
        f"- Audit Date: {report.check_date}",
        f"- Audit Scope: {report.check_scope}",
        f"- Overall Verdict: {report.check_result}",
        "",
    ]

    # ── Results Overview ─────────────────────────────────────────────────
    verdict_icon = "✅" if report.check_result == "PASS" else "❌"
    lines += [
        "## Results Overview",
        f"- Total Placements: {report.total_placements}",
        f"- Passed Placements: {report.passed_placements}",
        f"- Failed Placements: {report.failed_placements}",
        f"- Overall Result: {verdict_icon} {report.check_result}",
        "",
    ]

    # ── Series Breakdown ─────────────────────────────────────────────────
    breakdown = _series_breakdown(report.placements)
    lines.append("## Series Breakdown")
    for series_name, counts in breakdown.items():
        icon = "✅" if counts["failed"] == 0 else "❌"
        lines.append(
            f"- {series_name}: "
            f"{counts['total']} placements checked. "
            f"{counts['passed']} passed. "
            f"{counts['failed']} failed. "
            f"{icon}"
        )
    lines.append("")

    # ── Passed Placements (detailed) ──────────────────────────────────────
    passed = [p for p in report.placements if p.verdict == "PASS"]
    if passed:
        lines.append("## Passed Placements Detail")
        lines.append("")
        for p in passed:
            n_creatives = len(p.creatives)
            creative_word = "banner" if n_creatives == 1 else "banners"
            lines.append(
                f"### Placement {p.placement_id} "
                f"(Dimension: {p.declared_dimension} | Series: {_series_label(p)})"
            )
            lines.append("- Overall Result: ✅ PASS")
            lines += _format_placement_tag(p)
            lines.append(f"- Discovered Creatives: {n_creatives} rotating {creative_word}.")
            for c in p.creatives:
                rot_str = _fmt_rotation(c)
                lines.append(f"- Creative {c.creative_id}: ✅ Passed all checks. ({rot_str} rotation).")
                for q_line in _format_landing_queries(c.landing_page_url):
                    lines.append(f"  {q_line}")
                for t_line in _format_extracted_text(c.extracted_texts):
                    lines.append(f"  {t_line}")
                if c.screenshot_path:
                    lines.append(f"  - Evidence Image: {c.screenshot_path}")
            lines.append("")

    # ── Failed Placements (detailed) ─────────────────────────────────────
    failed = [p for p in report.placements if p.verdict == "FAIL"]
    if failed:
        lines.append("## Failed Placements Detail")
        lines.append("")

        for p in failed:
            lines.append(
                f"### Placement {p.placement_id} "
                f"(Dimension: {p.declared_dimension} | Series: {_series_label(p)})"
            )
            lines.append(f"- Overall Result: ❌ FAIL")
            lines += _format_placement_tag(p)

            # ── Pre-check failure path ──────────────────────────────────
            if not p.pre_check_passed:
                lines += _pre_check_block(p)
                lines.append("")
                continue

            # ── Browser-check failure path ──────────────────────────────
            # 1. Summary of discovered creatives
            n_creatives = len(p.creatives)
            if n_creatives == 0:
                lines.append(f"- Check 1 (Load): The banner did not load. No creatives were discovered.")
                lines.append("")
                continue

            creative_word = "banner" if n_creatives == 1 else "banners"
            lines.append(f"- Discovered Creatives: {n_creatives} rotating {creative_word}.")

            # 2. Per-creative detail
            for c in p.creatives:
                rot_str = _fmt_rotation(c)

                # ── Dimension failure (Check 3) ─────────────────────
                dim_failures = _check_3_dimension_failure(c, p.declared_dimension)
                for msg in dim_failures:
                    lines.append(f"- Creative {c.creative_id}: {msg}")

                # ── All other per-creative failures ──────────────────
                content_failures = _creative_failures(c, report.target_model, report.campaign_type)
                for msg in content_failures:
                    lines.append(f"- Creative {c.creative_id}: {msg}")

                # ── Placement-level failures that name this creative ──
                # (Fallback: Check 6 mismatch or extra details stored at placement level)
                for f_msg in p.failures:
                    if f"Creative {c.creative_id}" in f_msg:
                        parts = f_msg.split(":")
                        core_msg = parts[-1].strip() if len(parts) >= 2 else f_msg
                        if not any(core_msg in m or m in core_msg for m in dim_failures + content_failures):
                            lines.append(f"- Creative {c.creative_id}: {core_msg}")

                # ── Pass / Fail summary line for this creative ───────
                if dim_failures or content_failures:
                    lines.append(f"- Creative {c.creative_id}: ❌ Failed. ({rot_str} rotation).")
                else:
                    lines.append(f"- Creative {c.creative_id}: ✅ Passed all checks. ({rot_str} rotation).")

                for q_line in _format_landing_queries(c.landing_page_url):
                    lines.append(f"  {q_line}")
                for t_line in _format_extracted_text(c.extracted_texts):
                    lines.append(f"  {t_line}")

                # ── Evidence paths (only when files exist) ───────────
                if c.screenshot_path:
                    lines.append(f"  - Evidence Image: {c.screenshot_path}")

            lines.append("")

    # ── Footer ───────────────────────────────────────────────────────────
    lines += [
        "---",
        f"*Report generated by Lava Digital Group — Banner QC Engine.*",
        f"*Check ID: {report.check_id} | Scope: {report.check_scope}*",
    ]

    return "\n".join(lines)


def _failed_creatives(p: Placement) -> list[Creative]:
    """Return creatives that have at least one failure."""
    result = []
    for c in p.creatives:
        has_failure = not c.adsafe_observed
        if not has_failure and c.rendered_dimension and c.rendered_dimension != p.declared_dimension:
            has_failure = True
        if not has_failure:
            for msg in p.failures:
                if f"Creative {c.creative_id}" in msg:
                    has_failure = True
                    break
        if has_failure:
            result.append(c)
    return result


# ──────────────────────────────────────────────
#  Write to disk
# ──────────────────────────────────────────────

def write_summary(report: CheckReport, output_path: str | Path) -> Path:
    """
    Render summary.md and write it to output_path.
    Parent directories are created automatically.
    Returns the resolved Path.
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = render_summary(report)
    path.write_text(content, encoding="utf-8")
    return path


# ──────────────────────────────────────────────
#  Load from report.json
# ──────────────────────────────────────────────

def load_report_from_json(json_path: str | Path) -> CheckReport:
    """
    Deserialize a report.json file into a CheckReport dataclass.
    Use this to re-render summary.md from an existing report.
    """
    data = json.loads(Path(json_path).read_text(encoding="utf-8"))

    placements = []
    valid_creative_fields = set(Creative.__dataclass_fields__.keys())
    for pd in data.get("placements", []):
        creatives = [
            Creative(**{k: v for k, v in cd.items() if k in valid_creative_fields})
            for cd in pd.get("creatives", [])
        ]
        p = Placement(
            placement_id=pd["placement_id"],
            placement_name=pd["placement_name"],
            series_raw=pd.get("series_raw"),
            series_canonical=pd.get("series_canonical"),
            declared_dimension=pd["declared_dimension"],
            tag_path=pd["tag_path"],
            pre_check_passed=pd["pre_check_passed"],
            verdict=pd["verdict"],
            failures=pd.get("failures", []),
            creatives=creatives,
            pre_check_excel_dimension=pd.get("pre_check_excel_dimension"),
            pre_check_tag_dimension=pd.get("pre_check_tag_dimension"),
            pre_check_error=pd.get("pre_check_error"),
            outcome=pd.get("outcome", "SUCCESS"),
            sheet_name=pd.get("sheet_name"),
            folder_path=pd.get("folder_path"),
            tag_html=pd.get("tag_html"),
        )
        placements.append(p)

    return CheckReport(
        check_id=data["check_id"],
        campaign_id=data["campaign_id"],
        campaign_name=data["campaign_name"],
        advertiser_id=data["advertiser_id"],
        advertiser_name=data["advertiser_name"],
        target_model=data["target_model"],
        campaign_type=data["campaign_type"],
        check_date=data["check_date"],
        check_scope=data["check_scope"],
        check_result=data["check_result"],
        total_placements=data["summary"]["total_placements"],
        passed_placements=data["summary"]["passed_placements"],
        failed_placements=data["summary"]["failed_placements"],
        placements=placements,
    )


# ──────────────────────────────────────────────
#  CLI helper (re-render from an existing JSON)
# ──────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python template.py <path/to/report.json>")
        sys.exit(1)
    report_path = Path(sys.argv[1])
    report = load_report_from_json(report_path)
    out_path = report_path.parent / "summary.md"
    written = write_summary(report, out_path)
    print(f"Written: {written}")
