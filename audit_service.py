"""
audit_service.py
────────────────
Audit Execution & Orchestration Service.
Coordinates Excel parsing, concurrent Playwright execution, 6-point QC evaluation,
conditional DOM snapshotting, report generation, and SQLite index maintenance.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import tempfile
from typing import Any, Callable, Optional

from catalog import detect_campaign_type, detect_target_model
from config import SYNTHETIC_TAG_AUDIT_CAMPAIGN_ID
import database
from models import CheckReport, Creative, Placement
from parser import ParsedPlacement, parse_excel_media_plan, validate_dcm_tag_syntax, extract_tag_dimension, extract_dcm_placement_id
from qc_engine import evaluate_placement_checks
from reporter.template import render_summary, write_summary
from runner import audit_single_placement

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)
PLACEMENT_TIMEOUT = 300.0  # Max seconds allowed per placement audit


def update_campaign_json(
    campaign_id: int,
    campaign_name: str,
    target_model: str,
    campaign_type: str,
    advertiser_id: int,
    advertiser_name: str,
    check_id: int,
    placements: list[Placement],
) -> Path:
    """Updates output/{campaign_id}/campaign_{campaign_id}.json source of truth."""
    camp_dir = OUTPUT_DIR / str(campaign_id)
    camp_dir.mkdir(parents=True, exist_ok=True)
    json_path = camp_dir / f"campaign_{campaign_id}.json"
    legacy_path = camp_dir / "campaign.json"

    data = {
        "campaign_id": campaign_id,
        "campaign_name": campaign_name,
        "target_model": target_model,
        "campaign_type": campaign_type,
        "advertiser_id": advertiser_id,
        "advertiser_name": advertiser_name,
        "last_updated": datetime.now(timezone.utc).isoformat(),
        "checks": [],
        "series": {},
        "placements": [],
    }

    if json_path.exists():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    elif legacy_path.exists():
        try:
            data = json.loads(legacy_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    if check_id not in data.get("checks", []):
        data.setdefault("checks", []).append(check_id)

    # Rebuild series map and placement list
    series_map: dict[str, list[int]] = {}
    placement_dicts = []

    for p in placements:
        s_label = p.series_canonical or "No Series"
        series_map.setdefault(s_label, []).append(p.placement_id)
        p_dict = asdict(p)
        # remove internal raw html if present
        placement_dicts.append(p_dict)

    data["series"] = series_map
    data["placements"] = placement_dicts

    json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return json_path


async def test_single_tag(
    tag_html: str,
    declared_dim: Optional[str] = None,
    target_model: str = "Ranger",
    target_series: Optional[str] = None,
    campaign_type: str = "RAQ",
    preview_subdir: Optional[str] = None,
    placement_label: str = "Single_Tag_Test",
    clean_preview: bool = True,
) -> dict[str, Any]:
    """
    Evaluates a single tag.
    Analyzes dimension from the tag itself and checks it with the creative.
    Saves preview screenshots under output/preview/ (or output/preview/{preview_subdir}/)
    so they are served to the UI.
    """
    check_start_iso = datetime.now(timezone.utc).isoformat()
    base_preview_dir = OUTPUT_DIR / "preview"
    if preview_subdir:
        preview_dir = base_preview_dir / preview_subdir
        url_prefix = f"/output/preview/{preview_subdir}"
        folder_rel = f"output/preview/{preview_subdir}"
    else:
        preview_dir = base_preview_dir
        url_prefix = "/output/preview"
        folder_rel = "output/preview"

    # Clean previous preview files
    if clean_preview and preview_dir.exists():
        shutil.rmtree(preview_dir, ignore_errors=True)
    preview_dir.mkdir(parents=True, exist_ok=True)

    series_val = target_series.strip() if target_series and str(target_series).strip() and str(target_series).strip() != "No Serie" else None

    # Pre-check
    syntax_ok, syntax_err = validate_dcm_tag_syntax(tag_html)
    tag_dim = extract_tag_dimension(tag_html)
    extracted_pid = extract_dcm_placement_id(tag_html)
    placement_id = extracted_pid if extracted_pid is not None else 0

    # Analyze dimension from the tag itself:
    # If declared_dim is omitted, empty, or "auto", use tag_dim directly
    if not declared_dim or not str(declared_dim).strip() or str(declared_dim).strip().lower() == "auto":
        effective_dim = tag_dim
    else:
        effective_dim = declared_dim.strip()

    pre_check_passed = True
    pre_check_error = None
    failures = []

    if not syntax_ok:
        pre_check_passed = False
        pre_check_error = syntax_err
        failures.append(f"Pre-Check Error: {syntax_err}")

    if not effective_dim:
        pre_check_passed = False
        pre_check_error = "Could not analyze banner dimension from tag style (missing width/height)."
        failures.append(f"Pre-Check: {pre_check_error}")

    # When the caller supplies an explicit declared_dim AND the tag has a different dimension → fail
    _explicit_dim = declared_dim and str(declared_dim).strip() and str(declared_dim).strip().lower() != "auto"
    if _explicit_dim and tag_dim and declared_dim.strip() != tag_dim:
        pre_check_passed = False
        dim_err = f"Declared dimension {declared_dim.strip()} ≠ tag dimension {tag_dim}"
        pre_check_error = dim_err
        failures.append(f"Pre-Check: {dim_err}")

    placement = Placement(
        placement_id=placement_id,
        placement_name=placement_label,
        series_raw=series_val,
        series_canonical=series_val,
        declared_dimension=effective_dim or "Unknown",
        tag_path=str(preview_dir / "tag.html"),
        pre_check_passed=pre_check_passed,
        verdict="PASS" if pre_check_passed else "FAIL",
        failures=failures,
        creatives=[],
        pre_check_excel_dimension=effective_dim,
        pre_check_tag_dimension=tag_dim,
        pre_check_error=pre_check_error,
        folder_path=folder_rel,
        tag_html=tag_html,
    )

    if pre_check_passed:
        placement_metrics: dict = {}
        try:
            creatives, err = await asyncio.wait_for(
                audit_single_placement(
                    placement_id=placement_id,
                    placement_name=placement_label,
                    declared_dimension=effective_dim,
                    tag_html=tag_html,
                    placement_dir=preview_dir,
                    target_model=target_model,
                    campaign_type=campaign_type,
                    metrics_out=placement_metrics,
                ),
                timeout=PLACEMENT_TIMEOUT,
            )
        except asyncio.TimeoutError:
            creatives, err = [], f"Check 1 (Load): Single tag audit exceeded {int(PLACEMENT_TIMEOUT)}s timeout."
            placement_metrics["outcome"] = "TIMEOUT"
        except Exception as exc:
            creatives, err = [], f"Execution error: {str(exc)}"
            placement_metrics["outcome"] = "NO_CREATIVE_DISCOVERED"

        if err and not creatives:
            placement.verdict = "FAIL"
            placement.outcome = placement_metrics.get("outcome", "NO_CREATIVE_DISCOVERED")
            placement.failures.append(err)
        else:
            placement.creatives = creatives
            placement.outcome = (
                "PARTIAL_SUCCESS" if err
                else placement_metrics.get("outcome", "SUCCESS" if creatives else "NO_CREATIVE_DISCOVERED")
            )
            verdict, check_failures, check_warnings = evaluate_placement_checks(placement, target_model, campaign_type)
            placement.verdict = verdict
            placement.failures = check_failures
            placement.warnings = check_warnings

    w_count = 1 if placement.verdict == "WARNING" else 0
    fw_count = 1 if placement.verdict == "FAIL_WARNING" else 0
    f_count = 1 if placement.verdict == "FAIL" else 0
    p_count = 1 if placement.verdict == "PASS" else 0

    report_obj = CheckReport(
        check_id=1,
        campaign_id=SYNTHETIC_TAG_AUDIT_CAMPAIGN_ID,
        campaign_name="Single Tag Test",
        advertiser_id=8803572,
        advertiser_name="Ford Vietnam Display",
        target_model=target_model,
        campaign_type=campaign_type,
        check_date=check_start_iso,
        check_scope="TAG_AUDIT",
        check_result=placement.verdict,
        total_placements=1,
        passed_placements=p_count,
        failed_placements=f_count,
        warning_placements=w_count,
        fail_warning_placements=fw_count,
        check_folder_path="output/preview",
        placements=[placement],
    )
    summary_md = render_summary(report_obj)
    res = asdict(placement)
    res["summary_markdown"] = summary_md

    # Attach relative screenshot URLs accessible from web UI (cache-busted per run)
    cache_bust = int(datetime.now(timezone.utc).timestamp() * 1000)
    for c in res.get("creatives", []):
        if c.get("screenshot_path"):
            p_name = Path(c["screenshot_path"]).name
            c["screenshot_url"] = f"{url_prefix}/{p_name}?t={cache_bust}"

    return res


async def test_tag_list(
    tags: list[dict[str, Any]],
    campaign_id: int = SYNTHETIC_TAG_AUDIT_CAMPAIGN_ID,
    campaign_name: Optional[str] = None,
    clean_base_preview: bool = True,
    tag_offset: int = 0,
    is_multi_tag: Optional[bool] = None,
) -> dict[str, Any]:
    """
    Evaluates one or more tags in-memory and returns a unified CheckReport dict
    containing all tested tag placements and combined summary_markdown.
    """
    check_start_iso = datetime.now(timezone.utc).isoformat()
    base_preview_dir = OUTPUT_DIR / "preview"
    if clean_base_preview:
        if base_preview_dir.exists():
            shutil.rmtree(base_preview_dir, ignore_errors=True)
    base_preview_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    placements: list[Placement] = []
    multi = is_multi_tag if is_multi_tag is not None else (len(tags) > 1)

    for idx, item in enumerate(tags):
        global_idx = tag_offset + idx + 1
        subdir = f"tag_{global_idx}" if multi else None
        label = f"Tag #{global_idx}" if multi else "Single_Tag_Test"
        res = await test_single_tag(
            tag_html=item.get("tag_html", ""),
            declared_dim=item.get("declared_dimension"),
            target_model=item.get("target_model", "Ranger"),
            target_series=item.get("target_series"),
            campaign_type=item.get("campaign_type", "RAQ"),
            preview_subdir=subdir,
            placement_label=label,
            clean_preview=not multi,
        )
        results.append(res)

        valid_c = []
        for c in res.get("creatives", []):
            if isinstance(c, dict):
                c_copy = {k: v for k, v in c.items() if k != "screenshot_url"}
                valid_c.append(Creative(**c_copy))
        placements.append(
            Placement(
                placement_id=res["placement_id"],
                placement_name=res["placement_name"],
                series_raw=res.get("series_raw"),
                series_canonical=res.get("series_canonical"),
                declared_dimension=res.get("declared_dimension", "Unknown"),
                tag_path=res.get("tag_path", ""),
                pre_check_passed=res.get("pre_check_passed", True),
                verdict=res.get("verdict", "FAIL"),
                failures=res.get("failures", []),
                warnings=res.get("warnings", []),
                creatives=valid_c,
                pre_check_excel_dimension=res.get("pre_check_excel_dimension"),
                pre_check_tag_dimension=res.get("pre_check_tag_dimension"),
                pre_check_error=res.get("pre_check_error"),
                folder_path=res.get("folder_path", "output/preview"),
                tag_html=res.get("tag_html"),
                outcome=res.get("outcome", "SUCCESS"),
            )
        )

    p_count = sum(1 for p in placements if p.verdict == "PASS")
    f_count = sum(1 for p in placements if p.verdict == "FAIL")
    w_count = sum(1 for p in placements if p.verdict == "WARNING")
    fw_count = sum(1 for p in placements if p.verdict == "FAIL_WARNING")

    if f_count > 0:
        overall_verdict = "FAIL"
    elif fw_count > 0:
        overall_verdict = "FAIL_WARNING"
    elif w_count > 0:
        overall_verdict = "WARNING"
    else:
        overall_verdict = "PASS"

    first_model = tags[0].get("target_model", "Ranger") if tags else "Ranger"
    first_type = tags[0].get("campaign_type", "RAQ") if tags else "RAQ"

    report_obj = CheckReport(
        check_id=1,
        campaign_id=campaign_id,
        campaign_name=campaign_name or ("Single Tag Test" if not multi else f"Multi-Tag Test ({len(tags)} Tags)"),
        advertiser_id=8803572,
        advertiser_name="Ford Vietnam Display",
        target_model=first_model,
        campaign_type=first_type,
        check_date=check_start_iso,
        check_scope="TAG_AUDIT",
        check_result=overall_verdict,
        total_placements=len(placements),
        passed_placements=p_count,
        failed_placements=f_count,
        warning_placements=w_count,
        fail_warning_placements=fw_count,
        check_folder_path="output/preview",
        placements=placements,
    )
    summary_md = render_summary(report_obj)
    return {
        "verdict": overall_verdict,
        "total": len(results),
        "results": results,
        "summary_markdown": summary_md,
        "report_json": asdict(report_obj),
    }


def resolve_campaign_model_and_type(campaign_name: str, placements: list[ParsedPlacement]) -> tuple[str, str]:
    """Resolves target_model and campaign_type, using placement names as fallback if campaign_name alone returns 'undefined'."""
    t_model = detect_target_model(campaign_name)
    if t_model == "undefined":
        for p in placements:
            m = detect_target_model(p.placement_name)
            if m != "undefined":
                t_model = m
                break

    c_type = detect_campaign_type(campaign_name)
    if c_type == "undefined":
        for p in placements:
            ct = detect_campaign_type(p.placement_name)
            if ct != "undefined":
                c_type = ct
                break

    return t_model, c_type


def placements_from_report(report: dict[str, Any]) -> list[ParsedPlacement]:
    """Rebuilds the audit input from a saved check report, dropping the old results."""
    placements = []
    for p in report["placements"]:
        failures = p.get("failures") or []
        # A crashed placement is saved as a failed pre-check, but its tag was fine
        crashed = any(f.startswith("Fatal execution exception") for f in failures)
        pre_check_passed = p["pre_check_passed"] or crashed
        placements.append(ParsedPlacement(
            campaign_id=report["campaign_id"],
            campaign_name=report["campaign_name"],
            advertiser_id=report["advertiser_id"],
            advertiser_name=report["advertiser_name"],
            placement_id=p["placement_id"],
            placement_name=p["placement_name"],
            declared_dimension=p["declared_dimension"],
            tag_html=p["tag_html"],
            series_raw=p.get("series_raw"),
            series_canonical=p.get("series_canonical"),
            pre_check_passed=pre_check_passed,
            pre_check_excel_dimension=p.get("pre_check_excel_dimension"),
            pre_check_tag_dimension=p.get("pre_check_tag_dimension"),
            pre_check_error=None if pre_check_passed else p.get("pre_check_error"),
            failures=[] if pre_check_passed else failures,
            sheet_name=p.get("sheet_name"),
        ))
    return placements


async def run_full_audit(
    excel_path: Optional[Path] = None,
    concurrency: int = 8,
    on_event: Optional[Callable[[str, dict], None]] = None,
    cancel_event: Optional[asyncio.Event] = None,
    job_id: Optional[str] = None,
    fencing_token: Optional[int] = None,
    selected_sheets: Optional[list[str]] = None,
    placements: Optional[list[ParsedPlacement]] = None,
) -> dict[str, Any]:
    """
    Runs full campaign audit from an uploaded Excel file, or from already parsed placements (re-run).
    Supports workbooks containing multiple worksheets for different campaigns.
    Streams events via on_event(event_name, data).
    Supports cooperative and task-level cancellation with partial report generation.
    """
    database.init_db()

    def _is_cancelled() -> bool:
        if cancel_event is not None and cancel_event.is_set():
            return True
        if job_id is not None and database.is_cancel_requested(job_id):
            if cancel_event is not None:
                cancel_event.set()
            return True
        return False

    try:
        if selected_sheets is not None and len(selected_sheets) == 0:
            raise ValueError("No valid placements found in the selected worksheets.")
        parsed_list = placements or parse_excel_media_plan(excel_path, selected_sheets=selected_sheets)
        if not parsed_list:
            raise ValueError("No valid placements found in the selected worksheets.")

        # Group placements by campaign_id
        campaign_groups: dict[int, list[ParsedPlacement]] = {}
        for p in parsed_list:
            campaign_groups.setdefault(p.campaign_id, []).append(p)

        def _next_check_id(cid: int) -> int:
            checks_dir = OUTPUT_DIR / str(cid) / "checks"
            fs_next = 1
            if checks_dir.exists():
                existing = [int(p.name) for p in checks_dir.iterdir() if p.is_dir() and p.name.isdigit()]
                fs_next = max(existing, default=0) + 1
            return max(fs_next, database.get_next_check_num(cid))

        total_workbook_placements = len(parsed_list)
        campaigns_meta = []
        for cid, plist in campaign_groups.items():
            c_name = plist[0].campaign_name
            t_model, c_type = resolve_campaign_model_and_type(c_name, plist)
            c_series_counts = {}
            for p in plist:
                s_name = p.series_canonical or p.series_raw or "No Series"
                c_series_counts[s_name] = c_series_counts.get(s_name, 0) + 1
            campaigns_meta.append({
                "campaign_id": cid,
                "campaign_name": c_name,
                "target_model": t_model,
                "campaign_type": c_type,
                "check_id": _next_check_id(cid),
                "total_placements": len(plist),
                "series_counts": c_series_counts,
            })

        primary_campaign = campaigns_meta[0]

        if job_id is not None and fencing_token is not None:
            database.update_job_totals(
                job_id,
                fencing_token,
                total_workbook_placements,
                metadata={"campaigns": campaigns_meta},
            )

        if on_event:
            on_event("start", {
                "campaign_id": primary_campaign["campaign_id"],
                "campaign_name": primary_campaign["campaign_name"],
                "target_model": primary_campaign["target_model"],
                "campaign_type": primary_campaign["campaign_type"],
                "check_id": primary_campaign["check_id"],
                "total_campaigns": len(campaign_groups),
                "total_placements": total_workbook_placements,
                "campaigns": campaigns_meta,
            })

        semaphore = asyncio.Semaphore(concurrency)
        last_report_dict: dict[str, Any] = {}
        campaign_results_summary: list[dict[str, Any]] = []
        campaign_items = list(campaign_groups.items())
        was_cancelled = False
        unrun_parts: list[str] = []

        for camp_idx, (campaign_id, c_placements) in enumerate(campaign_items):
            if _is_cancelled():
                was_cancelled = True
                for rem_cid, rem_plist in campaign_items[camp_idx:]:
                    unrun_parts.append(f"{len(rem_plist)} placement tags in campaign {rem_cid}")
                break

            campaign_name = c_placements[0].campaign_name
            advertiser_id = c_placements[0].advertiser_id
            advertiser_name = c_placements[0].advertiser_name
            target_model, campaign_type = resolve_campaign_model_and_type(campaign_name, c_placements)

            # Setup directories for this campaign
            camp_dir = OUTPUT_DIR / str(campaign_id)
            camp_dir.mkdir(parents=True, exist_ok=True)
            checks_base = camp_dir / "checks"
            checks_base.mkdir(parents=True, exist_ok=True)

            check_id = _next_check_id(campaign_id)
            check_start_iso = datetime.now(timezone.utc).isoformat()

            check_dir = checks_base / str(check_id)
            check_dir.mkdir(parents=True, exist_ok=True)

            series_counts = {}
            for p in c_placements:
                s_name = p.series_canonical or p.series_raw or "No Series"
                series_counts[s_name] = series_counts.get(s_name, 0) + 1

            if on_event:
                on_event("campaign_start", {
                    "campaign_id": campaign_id,
                    "campaign_name": campaign_name,
                    "target_model": target_model,
                    "campaign_type": campaign_type,
                    "check_id": check_id,
                    "total_placements": len(c_placements),
                    "series_counts": series_counts,
                })

            camp_json_path = camp_dir / f"campaign_{campaign_id}.json"
            database.upsert_campaign(campaign_id, str(camp_dir), campaign_json_path=str(camp_json_path))

            final_placements: list[Placement] = []

            async def process_placement(p_data: ParsedPlacement) -> Optional[Placement]:
                if _is_cancelled():
                    return None
                async with semaphore:
                    if _is_cancelled():
                        return None
                    p_dir = check_dir / str(p_data.placement_id)
                    tag_path = p_dir / "tag.html"

                    placement_obj = Placement(
                        placement_id=p_data.placement_id,
                        placement_name=p_data.placement_name,
                        series_raw=p_data.series_raw,
                        series_canonical=p_data.series_canonical,
                        declared_dimension=p_data.declared_dimension,
                        tag_path=str(tag_path),
                        pre_check_passed=p_data.pre_check_passed,
                        verdict="FAIL" if not p_data.pre_check_passed else "PASS",
                        failures=list(p_data.failures),
                        creatives=[],
                        pre_check_excel_dimension=p_data.pre_check_excel_dimension,
                        pre_check_tag_dimension=p_data.pre_check_tag_dimension,
                        pre_check_error=p_data.pre_check_error,
                        sheet_name=p_data.sheet_name,
                        folder_path=f"output/{campaign_id}/checks/{check_id}/{p_data.placement_id}",
                        tag_html=p_data.tag_html,
                    )

                    # Fast Pre-Browser Fail Rule: If pre-check failed, skip browser!
                    if not p_data.pre_check_passed:
                        payload = asdict(placement_obj)
                        payload["campaign_id"] = campaign_id
                        if job_id is not None and fencing_token is not None:
                            database.record_job_placement_result(
                                job_id, fencing_token, placement_obj.placement_id, campaign_id, payload
                            )
                        if on_event:
                            on_event("placement_done", payload)
                        return placement_obj

                    # Execute Playwright Runner with placement-level timeout guard
                    placement_metrics: dict = {}
                    try:
                        creatives, err = await asyncio.wait_for(
                            audit_single_placement(
                                placement_id=p_data.placement_id,
                                placement_name=p_data.placement_name,
                                declared_dimension=p_data.declared_dimension,
                                tag_html=p_data.tag_html,
                                placement_dir=p_dir,
                                target_model=target_model,
                                campaign_type=campaign_type,
                                metrics_out=placement_metrics,
                            ),
                            timeout=PLACEMENT_TIMEOUT,
                        )
                    except asyncio.CancelledError:
                        raise
                    except asyncio.TimeoutError:
                        creatives, err = [], f"Check 1 (Load): Placement exceeded maximum runtime limit of {int(PLACEMENT_TIMEOUT)}s."
                        placement_metrics["outcome"] = "TIMEOUT"
                    except Exception as exc:
                        creatives, err = [], f"Execution error: {str(exc)}"
                        placement_metrics["outcome"] = "NO_CREATIVE_DISCOVERED"

                    if err and not creatives:
                        placement_obj.verdict = "FAIL"
                        placement_obj.outcome = placement_metrics.get("outcome", "NO_CREATIVE_DISCOVERED")
                        placement_obj.failures.append(err)
                    else:
                        placement_obj.creatives = creatives
                        placement_obj.outcome = (
                            "PARTIAL_SUCCESS" if err
                            else placement_metrics.get("outcome", "SUCCESS" if creatives else "NO_CREATIVE_DISCOVERED")
                        )
                        # Evaluate 8 QC Checks
                        verdict, failures, warnings = evaluate_placement_checks(
                            placement_obj,
                            target_model=target_model,
                            campaign_type=campaign_type,
                        )
                        placement_obj.verdict = verdict
                        placement_obj.failures = failures
                        placement_obj.warnings = warnings

                    payload = asdict(placement_obj)
                    payload["campaign_id"] = campaign_id
                    for c_dict in payload.get("creatives", []):
                        sp = c_dict.get("screenshot_path")
                        if sp:
                            try:
                                rel = Path(sp).relative_to(OUTPUT_DIR)
                                c_dict["screenshot_url"] = f"/output/{rel.as_posix()}"
                            except ValueError:
                                pass

                    if job_id is not None and fencing_token is not None:
                        database.record_job_placement_result(
                            job_id, fencing_token, placement_obj.placement_id, campaign_id, payload
                        )

                    if on_event:
                        on_event("placement_done", payload)

                    return placement_obj

            # Execute placements for this campaign concurrently with exception isolation & cancellation
            tasks = [asyncio.create_task(process_placement(p)) for p in c_placements]

            async def _cancel_watcher():
                while True:
                    if _is_cancelled():
                        if job_id is not None and fencing_token is not None:
                            database.update_job_status(job_id, fencing_token, "CANCELLING")
                        for t in tasks:
                            if not t.done():
                                t.cancel()
                        return
                    if all(t.done() for t in tasks):
                        return
                    if cancel_event is not None:
                        try:
                            await asyncio.wait_for(cancel_event.wait(), timeout=0.25)
                        except asyncio.TimeoutError:
                            pass
                    else:
                        await asyncio.sleep(0.25)

            watcher_task = asyncio.create_task(_cancel_watcher())
            try:
                raw_results = await asyncio.gather(*tasks, return_exceptions=True)
            finally:
                watcher_task.cancel()
                try:
                    await watcher_task
                except BaseException:
                    pass

            final_placements = []
            for idx, res in enumerate(raw_results):
                if res is None or isinstance(res, asyncio.CancelledError):
                    continue
                if isinstance(res, Exception):
                    p_fallback = c_placements[idx]
                    fallback_obj = Placement(
                        placement_id=p_fallback.placement_id,
                        placement_name=p_fallback.placement_name,
                        series_raw=p_fallback.series_raw,
                        series_canonical=p_fallback.series_canonical,
                        declared_dimension=p_fallback.declared_dimension,
                        tag_path="",
                        pre_check_passed=False,
                        verdict="FAIL",
                        failures=[f"Fatal execution exception: {str(res)}"],
                        creatives=[],
                        pre_check_excel_dimension=p_fallback.pre_check_excel_dimension,
                        pre_check_tag_dimension=p_fallback.pre_check_tag_dimension,
                        pre_check_error=str(res),
                        sheet_name=p_fallback.sheet_name,
                        folder_path=f"output/{campaign_id}/checks/{check_id}/{p_fallback.placement_id}",
                        tag_html=p_fallback.tag_html,
                    )
                    final_placements.append(fallback_obj)
                else:
                    final_placements.append(res)

            if _is_cancelled():
                was_cancelled = True
                unrun_curr = len(c_placements) - len(final_placements)
                if unrun_curr > 0:
                    unrun_parts.append(f"{unrun_curr} placement tags in campaign {campaign_id}")
                for rem_cid, rem_plist in campaign_items[camp_idx + 1:]:
                    unrun_parts.append(f"{len(rem_plist)} placement tags in campaign {rem_cid}")

            total = len(final_placements)
            passed = sum(1 for p in final_placements if p.verdict == "PASS")
            warning_only = sum(1 for p in final_placements if p.verdict == "WARNING")
            failed_only = sum(1 for p in final_placements if p.verdict == "FAIL")
            fail_warning = sum(1 for p in final_placements if p.verdict == "FAIL_WARNING")

            cancellation_notice: Optional[str] = None
            check_scope = "FULL"
            if was_cancelled:
                overall_verdict = "CANCELLED"
                if unrun_parts:
                    cancellation_notice = f"Check was Cancelled. Remaining {', '.join(unrun_parts)} were not run."
                else:
                    cancellation_notice = "Check was Cancelled."
            else:
                has_fail = (failed_only + fail_warning) > 0
                has_warn = (warning_only + fail_warning) > 0
                if has_fail and has_warn:
                    overall_verdict = "FAIL_WARNING"
                elif has_fail:
                    overall_verdict = "FAIL"
                elif has_warn:
                    overall_verdict = "WARNING"
                else:
                    overall_verdict = "PASS"
            now_iso = datetime.now(timezone.utc).isoformat()

            report_obj = CheckReport(
                check_id=check_id,
                campaign_id=campaign_id,
                campaign_name=campaign_name,
                advertiser_id=advertiser_id,
                advertiser_name=advertiser_name,
                target_model=target_model,
                campaign_type=campaign_type,
                check_date=check_start_iso,
                check_scope=check_scope,
                check_result=overall_verdict,
                total_placements=total,
                passed_placements=passed,
                failed_placements=failed_only,
                warning_placements=warning_only,
                fail_warning_placements=fail_warning,
                check_folder_path=str(check_dir.resolve()),
                placements=final_placements,
                cancellation_notice=cancellation_notice,
            )

            # 1. Write report_campaign{campaign_id}_check{check_id}.json
            report_json_path = check_dir / f"report_campaign{campaign_id}_check{check_id}.json"
            report_dict = {
                "check_id": check_id,
                "campaign_id": campaign_id,
                "campaign_name": campaign_name,
                "advertiser_id": advertiser_id,
                "advertiser_name": advertiser_name,
                "target_model": target_model,
                "campaign_type": campaign_type,
                "check_date": check_start_iso,
                "check_scope": check_scope,
                "check_result": overall_verdict,
                "cancellation_notice": cancellation_notice,
                "summary": {
                    "total_placements": total,
                    "passed_placements": passed,
                    "warning_placements": warning_only,
                    "failed_placements": failed_only,
                    "fail_warning_placements": fail_warning,
                },
                "placements": [asdict(p) for p in final_placements],
            }
            report_json_path.write_text(json.dumps(report_dict, indent=2, ensure_ascii=False), encoding="utf-8")

            # 2. Write summary_campaign{campaign_id}_check{check_id}.md (Deterministic ASD-STE100)
            summary_md_path = check_dir / f"summary_campaign{campaign_id}_check{check_id}.md"
            write_summary(report_obj, summary_md_path)

            # 3. Update campaign_{campaign_id}.json
            update_campaign_json(
                campaign_id=campaign_id,
                campaign_name=campaign_name,
                target_model=target_model,
                campaign_type=campaign_type,
                advertiser_id=advertiser_id,
                advertiser_name=advertiser_name,
                check_id=check_id,
                placements=final_placements,
            )

            # 4. Update SQLite index
            db_check_id = database.insert_check(
                campaign_id=campaign_id,
                check_date=check_start_iso,
                check_scope=check_scope,
                check_result=overall_verdict,
                report_path=str(report_json_path),
                summary_path=str(summary_md_path),
                check_num=check_id,
                warning_placements=warning_only,
                fail_warning_placements=fail_warning,
            )
            database.insert_history(
                campaign_id=campaign_id,
                event_type="IMPORT" if excel_path else "UPDATE",
                event_date=now_iso,
                excel_filename=excel_path.name if excel_path else None,
                check_id=db_check_id,
            )

            campaign_results_summary.append({
                "campaign_id": campaign_id,
                "check_id": check_id,
                "verdict": overall_verdict,
                "total": total,
                "passed": passed,
                "warning": warning_only,
                "failed": failed_only,
                "fail_warning": fail_warning,
                "report_path": str(report_json_path),
                "summary_path": str(summary_md_path),
            })

            if on_event:
                on_event("campaign_complete", {
                    "campaign_id": campaign_id,
                    "check_id": check_id,
                    "verdict": overall_verdict,
                    "total": total,
                    "passed": passed,
                    "warning": warning_only,
                    "failed": failed_only,
                    "fail_warning": fail_warning,
                    "report_path": str(report_json_path),
                    "summary_path": str(summary_md_path),
                })

            last_report_dict = report_dict
            if was_cancelled:
                break

        if was_cancelled:
            unrun_summary = (
                f"Check was Cancelled. Remaining {', '.join(unrun_parts)} were not run."
                if unrun_parts
                else "Check was Cancelled."
            )
            if job_id is not None and fencing_token is not None:
                database.update_job_status(
                    job_id,
                    fencing_token,
                    "CANCELLED",
                    verdict="CANCELLED",
                    metadata={
                        "unrun_summary": unrun_summary,
                        "campaigns": campaign_results_summary,
                    },
                )
            if on_event:
                on_event("cancelled", {
                    "check_id": last_report_dict.get("check_id", 1),
                    "campaign_id": last_report_dict.get("campaign_id", primary_campaign["campaign_id"]),
                    "verdict": "CANCELLED",
                    "total": total_workbook_placements,
                    "completed": sum(c["total"] for c in campaign_results_summary),
                    "unrun_summary": unrun_summary,
                    "campaigns": campaign_results_summary,
                })
            if last_report_dict:
                last_report_dict["unrun_summary"] = unrun_summary
            return last_report_dict

        has_wb_fail = any(c["verdict"] in ["FAIL", "FAIL_WARNING"] for c in campaign_results_summary)
        has_wb_warn = any(c["verdict"] in ["WARNING", "FAIL_WARNING"] for c in campaign_results_summary)
        if has_wb_fail and has_wb_warn:
            overall_workbook_verdict = "FAIL_WARNING"
        elif has_wb_fail:
            overall_workbook_verdict = "FAIL"
        elif has_wb_warn:
            overall_workbook_verdict = "WARNING"
        else:
            overall_workbook_verdict = "PASS"

        if job_id is not None and fencing_token is not None:
            database.update_job_status(
                job_id,
                fencing_token,
                "COMPLETED",
                verdict=overall_workbook_verdict,
                metadata={"campaigns": campaign_results_summary},
            )

        if on_event:
            on_event("complete", {
                "check_id": last_report_dict.get("check_id", 1),
                "campaign_id": last_report_dict.get("campaign_id", primary_campaign["campaign_id"]),
                "verdict": overall_workbook_verdict,
                "total": total_workbook_placements,
                "report_path": str(last_report_dict and (OUTPUT_DIR / str(last_report_dict["campaign_id"]) / "checks" / str(last_report_dict["check_id"]) / f"report_campaign{last_report_dict['campaign_id']}_check{last_report_dict['check_id']}.json")),
                "summary_path": str(last_report_dict and (OUTPUT_DIR / str(last_report_dict["campaign_id"]) / "checks" / str(last_report_dict["check_id"]) / f"summary_campaign{last_report_dict['campaign_id']}_check{last_report_dict['check_id']}.md")),
                "campaigns": campaign_results_summary,
            })

        return last_report_dict
    finally:
        # Keep staged excel file if the job was cancelled so the user can re-run it
        # from the still-visible staged card without re-uploading.
        if excel_path and excel_path.exists() and not (cancel_event and cancel_event.is_set()):
            try:
                if "staging" in excel_path.parts:
                    excel_path.unlink(missing_ok=True)
            except Exception:
                pass
