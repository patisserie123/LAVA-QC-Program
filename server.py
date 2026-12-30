"""
server.py
─────────
FastAPI Backend Application for Advertising Banner QC Automation.
Endpoints:
  - POST /api/upload: Upload media plan and get preview
  - POST /api/audit: Trigger full campaign audit (runs async with SSE queue)
  - GET  /api/stream/{job_id}: Server-Sent Events (SSE) streaming live audit results
  - POST /api/test-tag: In-memory single tag evaluation
  - GET  /api/campaigns: List all campaigns
  - GET  /api/campaigns/{campaign_id}: Detailed campaign hierarchy
  - GET  /api/campaigns/{campaign_id}/checks/{check_id}: Specific check report & summary
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any, Optional
import uuid

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

import audit_service
from audit_service import OUTPUT_DIR, placements_from_report, run_full_audit, test_single_tag, test_tag_list
from catalog import (
    CatalogConflictError,
    CatalogValidationError,
    get_catalog_payload,
    get_raw_catalog,
    save_catalog,
)
from config import (
    JOB_HEARTBEAT_INTERVAL_SECONDS,
    JOB_LEASE_SECONDS,
    SYNTHETIC_TAG_AUDIT_CAMPAIGN_ID,
)
import database
from parser import ExcelFormatError, list_excel_worksheets, parse_excel_media_plan, validate_excel_format
from runner import BrowserManager

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env", override=True)

STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(exist_ok=True)

INSTANCE_ID = str(uuid.uuid4())
active_cancel_events: dict[str, asyncio.Event] = {}
job_event_signals: dict[str, asyncio.Event] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize SQLite database and reconcile any orphaned jobs from a previous server instance
    database.init_db()
    database.reconcile_stale_jobs(active_instance_id=INSTANCE_ID)
    # Warm up browser
    try:
        await BrowserManager.get_browser()
    except Exception as e:
        print(f"Warning: Browser pre-launch delayed: {e}")
    yield
    # Mark any active jobs belonging to this shutting-down instance as SERVER_LOST
    try:
        database.reconcile_stale_jobs(active_instance_id=INSTANCE_ID, mark_own_active_lost=True)
    except Exception:
        pass
    # Shutdown browser
    await BrowserManager.close()


app = FastAPI(title="Advertising Banner QC Automation Engine", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount outputs for screenshots and reports
app.mount("/output", StaticFiles(directory=str(OUTPUT_DIR)), name="output")
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class TestTagItem(BaseModel):
    tag_html: str
    declared_dimension: Optional[str] = None
    target_model: str = "Ranger"
    target_series: Optional[str] = "No Serie"
    campaign_type: str = "RAQ"


class TestTagRequest(BaseModel):
    tags: Optional[list[TestTagItem]] = None
    # Legacy single-tag fallback fields for backward compatibility
    tag_html: Optional[str] = None
    declared_dimension: Optional[str] = None
    target_model: str = "Ranger"
    target_series: Optional[str] = "No Serie"
    campaign_type: str = "RAQ"


class GeminiKeyRequest(BaseModel):
    api_key: str


class StorageCleanupRequest(BaseModel):
    mode: str
    dry_run: bool = False
    exclude_active_job: bool = False


@app.middleware("http")
async def add_no_cache_for_ui(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


@app.get("/", response_class=HTMLResponse)
async def serve_index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(
            str(index_file),
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )
    return HTMLResponse("<h1>Advertising Banner QC Engine is Running.</h1><p>Visit /static/index.html</p>")


def _emit_job_event(job_id: str, event_type: str, payload: dict[str, Any]) -> None:
    database.append_job_event(job_id, event_type, payload)
    sig = job_event_signals.get(job_id)
    if sig is not None:
        sig.set()


async def _heartbeat_loop(job_id: str, fencing_token: int, stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=JOB_HEARTBEAT_INTERVAL_SECONDS)
            break
        except asyncio.TimeoutError:
            database.renew_job_heartbeat(job_id, fencing_token, lease_seconds=JOB_LEASE_SECONDS)


class CatalogModelEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    ui_visible: bool = True
    keywords: list[str]
    series: list[str]


class CatalogPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    note: Optional[str] = Field(default=None, alias="_note")
    default_model: str
    default_series: str
    models: list[CatalogModelEntry]
    series_aliases: dict[str, str]
    expected_version: Optional[str] = None


_catalog_write_lock = asyncio.Lock()


@app.get("/api/catalog/series")
async def api_get_series():
    """Returns the official Ford catalog (models, series, per-model map, and defaults)."""
    return get_catalog_payload()


@app.get("/api/catalog")
async def api_get_catalog():
    """Returns the raw ford_catalog.json contents with its SHA-256 version hash."""
    data, version = get_raw_catalog()
    return {
        "version": version,
        "catalog": data,
        "active_job_ids": list(active_cancel_events.keys()),
    }


@app.put("/api/catalog")
async def api_update_catalog(payload: CatalogPayload):
    """Validates, persists atomically, and hot-reloads ford_catalog.json."""
    body = payload.model_dump(by_alias=True, exclude={"expected_version"}, exclude_none=True)
    async with _catalog_write_lock:
        try:
            saved, new_version = save_catalog(body, expected_version=payload.expected_version)
        except CatalogConflictError as exc:
            return JSONResponse(
                status_code=409,
                content={"detail": str(exc)},
            )
        except CatalogValidationError as exc:
            return JSONResponse(
                status_code=400,
                content={"detail": "Validation failed", "errors": exc.errors},
            )
    return {
        "status": "ok",
        "version": new_version,
        "catalog": saved,
        "series_payload": get_catalog_payload(),
    }


@app.post("/api/test-tag")
async def api_test_single_tag(req: TestTagRequest):
    """Starts an in-memory single or multi-tag check job and returns 202 Accepted (or 409 Conflict)."""
    tag_items: list[dict[str, Any]] = []
    if req.tags and len(req.tags) > 0:
        for item in req.tags:
            if item.tag_html and item.tag_html.strip():
                tag_items.append({
                    "tag_html": item.tag_html.strip(),
                    "declared_dimension": item.declared_dimension,
                    "target_model": item.target_model or "Ranger",
                    "target_series": item.target_series or "No Serie",
                    "campaign_type": item.campaign_type or "RAQ",
                })
    elif req.tag_html and req.tag_html.strip():
        tag_items.append({
            "tag_html": req.tag_html.strip(),
            "declared_dimension": req.declared_dimension,
            "target_model": req.target_model or "Ranger",
            "target_series": req.target_series or "No Serie",
            "campaign_type": req.campaign_type or "RAQ",
        })

    if not tag_items:
        raise HTTPException(status_code=400, detail="At least one Tag HTML string is required.")

    total_tags = len(tag_items)
    primary_model = tag_items[0]["target_model"]
    primary_type = tag_items[0]["campaign_type"]

    # Group tags by (target_model, campaign_type) permutation in first-seen order
    grouped_tags: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in tag_items:
        key = (item["target_model"], item["campaign_type"])
        grouped_tags.setdefault(key, []).append(item)

    campaigns_meta: list[dict[str, Any]] = []
    campaign_groups: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    for idx, ((model, ctype), group_tags) in enumerate(grouped_tags.items()):
        camp_id = SYNTHETIC_TAG_AUDIT_CAMPAIGN_ID - idx
        if total_tags == 1:
            camp_name = f"Single Tag Test ({model} | {ctype})"
        else:
            camp_name = f"Multi-Tag Test ({model} | {ctype} | {len(group_tags)} Tag{'s' if len(group_tags) != 1 else ''})"
        series_counts: dict[str, int] = {}
        for t in group_tags:
            s = (t.get("target_series") or "").strip()
            s_norm = "No Series" if (not s or s == "No Serie") else s
            series_counts[s_norm] = series_counts.get(s_norm, 0) + 1

        camp_meta = {
            "campaign_id": camp_id,
            "campaign_name": camp_name,
            "target_model": model,
            "campaign_type": ctype,
            "check_id": 1,
            "total_placements": len(group_tags),
            "series_counts": series_counts,
            "in_memory": True,
        }
        campaigns_meta.append(camp_meta)
        campaign_groups.append((camp_meta, group_tags))

    database.init_db()
    job_id = str(uuid.uuid4())
    acquired, fencing_token, active_job_id = database.acquire_job_lock(
        job_id=job_id,
        job_type="TAG_AUDIT",
        instance_id=INSTANCE_ID,
        total_placements=total_tags,
        metadata={
            "target_model": primary_model,
            "campaign_type": primary_type,
            "campaigns": campaigns_meta,
        },
        lease_seconds=JOB_LEASE_SECONDS,
    )
    if not acquired:
        return JSONResponse(
            status_code=409,
            content={
                "detail": f"A check is currently in progress (Job ID: {(active_job_id or '')[:8]}...). Please wait or cancel it first.",
                "active_job_id": active_job_id,
            },
        )

    cancel_event = asyncio.Event()
    active_cancel_events[job_id] = cancel_event
    job_event_signals.setdefault(job_id, asyncio.Event())
    stop_hb = asyncio.Event()

    async def worker():
        hb_task = asyncio.create_task(_heartbeat_loop(job_id, fencing_token, stop_hb))
        try:
            _emit_job_event(job_id, "start", {
                "campaign_id": campaigns_meta[0]["campaign_id"],
                "campaign_name": campaigns_meta[0]["campaign_name"],
                "target_model": primary_model,
                "campaign_type": primary_type,
                "check_id": 1,
                "total_campaigns": len(campaign_groups),
                "total_placements": total_tags,
                "campaigns": campaigns_meta,
            })

            running_offset = 0
            completed_count = 0
            group_verdicts: list[str] = []

            for group_idx, (camp_meta, group_tags) in enumerate(campaign_groups):
                camp_id = camp_meta["campaign_id"]
                camp_name = camp_meta["campaign_name"]

                if cancel_event.is_set() or database.is_cancel_requested(job_id):
                    cancel_event.set()
                    database.update_job_status(job_id, fencing_token, "CANCELLING")
                    remaining_groups = campaign_groups[group_idx:]
                    remaining_tags = sum(len(gt) for _, gt in remaining_groups)
                    unrun_summary = f"Check was Cancelled. Remaining {remaining_tags} placement tags were not run."
                    database.update_job_status(
                        job_id,
                        fencing_token,
                        "CANCELLED",
                        verdict="CANCELLED",
                        metadata={"unrun_summary": unrun_summary, "campaigns": campaigns_meta},
                    )
                    _emit_job_event(job_id, "cancelled", {
                        "campaign_id": camp_id,
                        "check_id": 1,
                        "verdict": "CANCELLED",
                        "total": total_tags,
                        "completed": completed_count,
                        "unrun_summary": unrun_summary,
                    })
                    return

                _emit_job_event(job_id, "campaign_start", camp_meta)

                async def _run_group():
                    if total_tags == 1:
                        single = await test_single_tag(
                            tag_html=group_tags[0]["tag_html"],
                            declared_dim=group_tags[0]["declared_dimension"],
                            target_model=group_tags[0]["target_model"],
                            target_series=group_tags[0]["target_series"],
                            campaign_type=group_tags[0]["campaign_type"],
                        )
                        return {
                            "verdict": single.get("verdict", "FAIL"),
                            "total": 1,
                            "results": [single],
                            "summary_markdown": single.get("summary_markdown", ""),
                            "report_json": None,
                        }
                    return await test_tag_list(
                        tags=group_tags,
                        campaign_id=camp_id,
                        campaign_name=camp_name,
                        clean_base_preview=(group_idx == 0),
                        tag_offset=running_offset,
                        is_multi_tag=True,
                    )

                tag_task = asyncio.create_task(_run_group())

                async def _cancel_watcher():
                    while not tag_task.done():
                        if cancel_event.is_set() or database.is_cancel_requested(job_id):
                            cancel_event.set()
                            database.update_job_status(job_id, fencing_token, "CANCELLING")
                            tag_task.cancel()
                            return
                        try:
                            await asyncio.wait_for(cancel_event.wait(), timeout=0.25)
                        except asyncio.TimeoutError:
                            pass

                watcher = asyncio.create_task(_cancel_watcher())
                try:
                    batch = await tag_task
                except asyncio.CancelledError:
                    remaining_groups = campaign_groups[group_idx:]
                    remaining_tags = sum(len(gt) for _, gt in remaining_groups)
                    unrun_summary = f"Check was Cancelled. Remaining {remaining_tags} placement tags were not run."
                    database.update_job_status(
                        job_id,
                        fencing_token,
                        "CANCELLED",
                        verdict="CANCELLED",
                        metadata={"unrun_summary": unrun_summary, "campaigns": campaigns_meta},
                    )
                    _emit_job_event(job_id, "cancelled", {
                        "campaign_id": camp_id,
                        "check_id": 1,
                        "verdict": "CANCELLED",
                        "total": total_tags,
                        "completed": completed_count,
                        "unrun_summary": unrun_summary,
                    })
                    return
                finally:
                    watcher.cancel()
                    try:
                        await watcher
                    except BaseException:
                        pass

                running_offset += len(group_tags)

                g_passed = 0
                g_warning = 0
                g_failed = 0
                g_fail_warning = 0
                for res in batch.get("results", []):
                    res["campaign_id"] = camp_id
                    v = res.get("verdict", "FAIL")
                    if v == "PASS":
                        g_passed += 1
                    elif v == "WARNING":
                        g_warning += 1
                    elif v == "FAIL_WARNING":
                        g_fail_warning += 1
                    else:
                        g_failed += 1
                    completed_count += 1
                    database.record_job_placement_result(
                        job_id,
                        fencing_token,
                        int(res.get("placement_id", camp_id)),
                        camp_id,
                        res,
                    )
                    _emit_job_event(job_id, "placement_done", res)

                g_verdict = batch.get("verdict", "FAIL")
                group_verdicts.append(g_verdict)
                camp_summary_md = batch.get("summary_markdown", "")
                camp_report_json = batch.get("report_json")
                camp_meta["summary_markdown"] = camp_summary_md
                camp_meta["report_json"] = camp_report_json

                _emit_job_event(job_id, "campaign_complete", {
                    "campaign_id": camp_id,
                    "check_id": 1,
                    "verdict": g_verdict,
                    "total": len(group_tags),
                    "passed": g_passed,
                    "warning": g_warning,
                    "failed": g_failed,
                    "fail_warning": g_fail_warning,
                    "summary_markdown": camp_summary_md,
                    "report_json": camp_report_json,
                })

            if "FAIL" in group_verdicts:
                overall_verdict = "FAIL"
            elif "FAIL_WARNING" in group_verdicts:
                overall_verdict = "FAIL_WARNING"
            elif "WARNING" in group_verdicts:
                overall_verdict = "WARNING"
            else:
                overall_verdict = "PASS"

            database.update_job_status(
                job_id,
                fencing_token,
                "COMPLETED",
                verdict=overall_verdict,
                metadata={
                    "summary_markdown": campaigns_meta[0].get("summary_markdown", "") if campaigns_meta else "",
                    "campaigns": campaigns_meta,
                },
            )
            _emit_job_event(job_id, "complete", {
                "campaign_id": campaigns_meta[0]["campaign_id"] if campaigns_meta else SYNTHETIC_TAG_AUDIT_CAMPAIGN_ID,
                "check_id": 1,
                "verdict": overall_verdict,
                "total": total_tags,
            })
        except Exception as e:
            database.update_job_status(job_id, fencing_token, "FAILED", verdict="FAILED")
            _emit_job_event(job_id, "error", {"message": str(e)})
        finally:
            stop_hb.set()
            hb_task.cancel()
            try:
                await hb_task
            except BaseException:
                pass
            active_cancel_events.pop(job_id, None)
            sig = job_event_signals.get(job_id)
            if sig is not None:
                sig.set()

    asyncio.create_task(worker())
    return JSONResponse(status_code=202, content={"job_id": job_id, "status": "RUNNING"})


@app.post("/api/upload")
async def api_upload_excel(file: UploadFile = File(...)):
    """Receives an Excel file, saves to staging, and returns worksheet list (with best-effort preview)."""
    if not file.filename.endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Only .xlsx or .xlsm files are supported.")

    temp_file = Path(tempfile.mktemp(suffix=".xlsx", prefix="upload_"))
    try:
        contents = await file.read()
        temp_file.write_bytes(contents)

        try:
            sheet_names = list_excel_worksheets(temp_file)
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid Excel file: unable to open workbook ({e}).",
            )
        if not sheet_names:
            raise HTTPException(status_code=400, detail="Invalid Excel file: all worksheets are empty.")

        # Save to a persistent staging area so audit can run against it
        staging_dir = OUTPUT_DIR / "staging"
        staging_dir.mkdir(parents=True, exist_ok=True)
        staged_path = staging_dir / f"{uuid.uuid4()}_{file.filename}"
        shutil.copy(temp_file, staged_path)

        # Best-effort parse for preview metadata; do NOT block upload on format errors
        # because the user may exclude non-template worksheets via "Edit Check".
        placements = []
        format_valid = True
        try:
            placements = parse_excel_media_plan(temp_file)
        except ExcelFormatError:
            format_valid = False
        except Exception:
            format_valid = False

        if placements:
            campaign_groups: dict[int, list] = {}
            for p in placements:
                campaign_groups.setdefault(p.campaign_id, []).append(p)

            campaigns_summary = []
            for cid, plist in campaign_groups.items():
                c_sheets = sorted(list(set(p.sheet_name for p in plist if p.sheet_name)))
                campaigns_summary.append({
                    "campaign_id": cid,
                    "campaign_name": plist[0].campaign_name,
                    "sheets": c_sheets,
                    "total_placements": len(plist),
                })

            preview = {
                "staged_path": str(staged_path),
                "filename": file.filename,
                "campaign_id": placements[0].campaign_id,
                "campaign_name": placements[0].campaign_name,
                "advertiser_name": placements[0].advertiser_name,
                "total_placements": len(placements),
                "total_campaigns": len(campaign_groups),
                "worksheets": sheet_names,
                "format_valid": format_valid,
                "campaigns": campaigns_summary,
                "pre_check_failures": sum(1 for p in placements if not p.pre_check_passed),
                "placements": [
                    {
                        "placement_id": p.placement_id,
                        "placement_name": p.placement_name,
                        "declared_dimension": p.declared_dimension,
                        "series_canonical": p.series_canonical,
                        "sheet_name": p.sheet_name,
                        "pre_check_passed": p.pre_check_passed,
                        "failures": p.failures,
                    }
                    for p in placements
                ],
            }
        else:
            preview = {
                "staged_path": str(staged_path),
                "filename": file.filename,
                "campaign_id": None,
                "campaign_name": None,
                "advertiser_name": None,
                "total_placements": 0,
                "total_campaigns": 0,
                "worksheets": sheet_names,
                "format_valid": format_valid,
                "campaigns": [],
                "pre_check_failures": 0,
                "placements": [],
            }
        return preview
    finally:
        if temp_file.exists():
            temp_file.unlink()


def _start_audit_job(**audit_input: Any) -> JSONResponse:
    """Runs run_full_audit(**audit_input) in the background; 202 Accepted, or 409 if a job is active."""
    database.init_db()
    job_id = str(uuid.uuid4())
    acquired, fencing_token, active_job_id = database.acquire_job_lock(
        job_id=job_id,
        job_type="EXCEL",
        instance_id=INSTANCE_ID,
        total_placements=0,
        lease_seconds=JOB_LEASE_SECONDS,
    )
    if not acquired:
        return JSONResponse(
            status_code=409,
            content={
                "detail": f"A check is currently in progress (Job ID: {(active_job_id or '')[:8]}...). Please wait or cancel it first.",
                "active_job_id": active_job_id,
            },
        )

    cancel_event = asyncio.Event()
    active_cancel_events[job_id] = cancel_event
    job_event_signals.setdefault(job_id, asyncio.Event())
    stop_hb = asyncio.Event()

    async def worker():
        hb_task = asyncio.create_task(_heartbeat_loop(job_id, fencing_token, stop_hb))

        def on_event(event_name: str, data: dict):
            _emit_job_event(job_id, event_name, data)

        try:
            await run_full_audit(
                on_event=on_event,
                cancel_event=cancel_event,
                job_id=job_id,
                fencing_token=fencing_token,
                **audit_input,
            )
        except Exception as e:
            database.update_job_status(job_id, fencing_token, "FAILED", verdict="FAILED")
            _emit_job_event(job_id, "error", {"message": str(e)})
        finally:
            stop_hb.set()
            hb_task.cancel()
            try:
                await hb_task
            except BaseException:
                pass
            active_cancel_events.pop(job_id, None)
            sig = job_event_signals.get(job_id)
            if sig is not None:
                sig.set()

    asyncio.create_task(worker())
    return JSONResponse(status_code=202, content={"job_id": job_id, "status": "RUNNING"})


@app.post("/api/audit")
async def api_start_audit(
    staged_path: str = Form(...),
    concurrency: int = Form(8),
    selected_sheets: Optional[str] = Form(None),
):
    """Starts a full campaign audit job and returns 202 Accepted (or 409 Conflict)."""
    file_path = Path(staged_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Staged media plan file not found.")

    parsed_selected_sheets: Optional[list[str]] = None
    if selected_sheets is not None:
        try:
            loaded = json.loads(selected_sheets)
        except Exception:
            raise HTTPException(status_code=400, detail="selected_sheets must be a valid JSON array of worksheet names.")
        if (
            not isinstance(loaded, list)
            or len(loaded) == 0
            or not all(isinstance(item, str) and item.strip() for item in loaded)
        ):
            raise HTTPException(status_code=400, detail="selected_sheets must be a non-empty list of worksheet names.")
        parsed_selected_sheets = loaded

    format_errors = validate_excel_format(file_path, selected_sheets=parsed_selected_sheets)
    if format_errors:
        raise HTTPException(
            status_code=400,
            detail="Excel format pre-check failed:\n" + "\n".join(format_errors),
        )

    return _start_audit_job(
        excel_path=file_path,
        concurrency=concurrency,
        selected_sheets=parsed_selected_sheets,
    )


@app.post("/api/campaigns/{campaign_id}/rerun")
async def api_rerun_campaign(campaign_id: int):
    """Audits a campaign again using the tags saved in its latest complete check."""
    for check in database.get_campaign_checks(campaign_id):
        # Cancelled checks only hold the tags that had run
        if check["check_result"] == "CANCELLED":
            continue
        try:
            report = json.loads(Path(check["report_path"]).read_text(encoding="utf-8"))
            placements = placements_from_report(report)
        except (OSError, ValueError, KeyError):
            continue
        if placements:
            return _start_audit_job(placements=placements)
    raise HTTPException(
        status_code=404,
        detail="No complete check with saved tags was found for this campaign. Please import the media plan again.",
    )


@app.post("/api/jobs/{job_id}/cancel")
async def api_cancel_job(job_id: str):
    """Idempotently requests cancellation of an active job."""
    database.init_db()
    job = database.request_job_cancel(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")

    ev = active_cancel_events.get(job_id)
    if ev is not None:
        ev.set()

    return {
        "job_id": job_id,
        "status": job["status"],
        "message": "Cancellation request submitted.",
    }


@app.get("/api/jobs/current")
async def api_get_current_job():
    """Returns the most recent job run state and its persisted placement results."""
    database.init_db()
    database.reconcile_stale_jobs(active_instance_id=INSTANCE_ID)
    job = database.get_latest_job()
    if job is None:
        return {
            "job_id": None,
            "job_type": None,
            "status": None,
            "verdict": None,
            "total_placements": 0,
            "completed_placements": 0,
            "progress_pct": 0,
            "metrics": {
                "passed": 0,
                "warning": 0,
                "failed": 0,
                "fail_warning": 0,
            },
            "results": [],
            "unrun_summary": None,
        }

    total = int(job["total_placements"] or 0)
    completed = int(job["completed_placements"] or 0)
    progress_pct = 0 if total == 0 else (completed * 100) // total

    meta = {}
    if job.get("metadata_json"):
        try:
            meta = json.loads(job["metadata_json"])
        except Exception:
            meta = {}

    campaigns = meta.get("campaigns")
    if isinstance(campaigns, list):
        hydrated_campaigns = []
        for camp in campaigns:
            if not isinstance(camp, dict):
                hydrated_campaigns.append(camp)
                continue
            entry = dict(camp)
            report_path = entry.get("report_path")
            if report_path:
                rp = Path(report_path)
                if rp.is_file():
                    try:
                        report_data = json.loads(rp.read_text(encoding="utf-8"))
                        if isinstance(report_data, dict):
                            if "campaign_name" in report_data:
                                entry["campaign_name"] = report_data["campaign_name"]
                            if "target_model" in report_data:
                                entry["target_model"] = report_data["target_model"]
                            if "campaign_type" in report_data:
                                entry["campaign_type"] = report_data["campaign_type"]
                            summary = report_data.get("summary")
                            if isinstance(summary, dict) and "total_placements" in summary:
                                entry["total_placements"] = summary["total_placements"]
                    except Exception:
                        pass
            hydrated_campaigns.append(entry)
        campaigns = hydrated_campaigns

    results = database.get_job_results(job["job_id"])
    return {
        "job_id": job["job_id"],
        "job_type": job["job_type"],
        "status": job["status"],
        "verdict": job.get("verdict"),
        "total_placements": total,
        "completed_placements": completed,
        "progress_pct": progress_pct,
        "metrics": {
            "passed": int(job["passed_count"] or 0),
            "warning": int(job["warning_count"] or 0),
            "failed": int(job["failed_count"] or 0),
            "fail_warning": int(job["fail_warning_count"] or 0),
        },
        "results": results,
        "unrun_summary": meta.get("unrun_summary"),
        "campaigns": campaigns,
        "target_model": meta.get("target_model"),
        "campaign_type": meta.get("campaign_type"),
        "summary_markdown": meta.get("summary_markdown"),
    }


@app.get("/api/stream/{job_id}")
async def api_stream_audit(
    job_id: str,
    request: Request,
    last_event_id: Optional[int] = Query(None),
):
    """Streams live placement audit events over Server-Sent Events (SSE) with DB replay."""
    database.init_db()
    database.reconcile_stale_jobs(active_instance_id=INSTANCE_ID)
    job = database.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")

    cursor = 0
    if last_event_id is not None:
        cursor = last_event_id
    else:
        hdr = request.headers.get("Last-Event-ID")
        if hdr and hdr.isdigit():
            cursor = int(hdr)

    sig = job_event_signals.setdefault(job_id, asyncio.Event())

    async def event_generator():
        nonlocal cursor
        try:
            while True:
                events = database.get_job_events(job_id, after_event_id=cursor)
                for ev in events:
                    cursor = ev["event_id"]
                    yield f"id: {cursor}\nevent: {ev['event_type']}\ndata: {ev['payload_json']}\n\n"

                curr_job = database.get_job(job_id)
                if curr_job and curr_job["status"] in database.TERMINAL_JOB_STATUSES:
                    # Drain any final events written right before status became terminal
                    final_events = database.get_job_events(job_id, after_event_id=cursor)
                    for ev in final_events:
                        cursor = ev["event_id"]
                        yield f"id: {cursor}\nevent: {ev['event_type']}\ndata: {ev['payload_json']}\n\n"
                    yield "event: eof\ndata: {}\n\n"
                    break

                sig.clear()
                try:
                    await asyncio.wait_for(sig.wait(), timeout=0.35)
                except asyncio.TimeoutError:
                    pass
        finally:
            curr_job = database.get_job(job_id)
            if curr_job and curr_job["status"] in database.TERMINAL_JOB_STATUSES:
                job_event_signals.pop(job_id, None)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _resolve_campaign_json_path(campaign_id: int) -> Path:
    db_rec = database.get_campaign_record(campaign_id)
    if db_rec and db_rec.get("campaign_json_path"):
        p = Path(db_rec["campaign_json_path"])
        if p.exists():
            return p
    new_path = OUTPUT_DIR / str(campaign_id) / f"campaign_{campaign_id}.json"
    if new_path.exists():
        return new_path
    return OUTPUT_DIR / str(campaign_id) / "campaign.json"


@app.get("/api/campaigns")
async def api_list_campaigns():
    """Returns all audited campaigns with their runs and verdicts."""
    db_camps = database.list_campaigns()
    results = []

    for c in db_camps:
        c_id = c["campaign_id"]
        camp_json_path = _resolve_campaign_json_path(c_id)
        camp_data = {}
        if camp_json_path.exists():
            try:
                camp_data = json.loads(camp_json_path.read_text(encoding="utf-8"))
            except Exception:
                pass

        checks = database.get_campaign_checks(c_id)
        results.append({
            "campaign_id": c_id,
            "campaign_name": camp_data.get("campaign_name", f"Campaign {c_id}"),
            "target_model": camp_data.get("target_model", "Unknown"),
            "campaign_type": camp_data.get("campaign_type", "RAQ"),
            "total_checks": len(checks),
            "latest_result": checks[0]["check_result"] if checks else None,
            "checks": checks,
        })

    return results


@app.get("/api/campaigns/{campaign_id}")
async def api_get_campaign(campaign_id: int):
    """Returns campaign hierarchy and placements from campaign_{id}.json."""
    camp_json_path = _resolve_campaign_json_path(campaign_id)
    if not camp_json_path.exists():
        raise HTTPException(status_code=404, detail="Campaign not found.")
    try:
        data = json.loads(camp_json_path.read_text(encoding="utf-8"))
        data["history"] = database.get_campaign_history(campaign_id)
        data["checks_index"] = database.get_campaign_checks(campaign_id)
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/campaigns/{campaign_id}")
async def api_delete_campaign(campaign_id: int):
    """Deletes a campaign from database and removes its folder on disk."""
    active_camp_ids, _, _ = _extract_active_job_context(database.get_active_jobs())
    if campaign_id in active_camp_ids:
        raise HTTPException(
            status_code=409,
            detail="This campaign is currently being audited. Wait for the audit to finish or cancel it first.",
        )
    camp_dir = OUTPUT_DIR / str(campaign_id)
    if camp_dir.exists():
        shutil.rmtree(camp_dir, ignore_errors=True)
    deleted = database.delete_campaign(campaign_id)
    return {"status": "success", "campaign_id": campaign_id, "deleted": deleted}


@app.get("/api/campaigns/{campaign_id}/checks/{check_id}")
async def api_get_check_report(campaign_id: int, check_id: int):
    """Returns report JSON and summary markdown for a specific check run."""
    db_check = database.get_check(campaign_id, check_id)
    report_json_path: Optional[Path] = None
    summary_md_path: Optional[Path] = None

    if db_check:
        rp = Path(db_check["report_path"])
        sp = Path(db_check["summary_path"])
        if rp.exists():
            report_json_path = rp
        if sp.exists():
            summary_md_path = sp

    check_dir = OUTPUT_DIR / str(campaign_id) / "checks" / str(check_id)
    if report_json_path is None:
        candidate = check_dir / f"report_campaign{campaign_id}_check{check_id}.json"
        legacy = check_dir / "report.json"
        report_json_path = candidate if candidate.exists() else legacy
    if summary_md_path is None:
        candidate_md = check_dir / f"summary_campaign{campaign_id}_check{check_id}.md"
        legacy_md = check_dir / "summary.md"
        summary_md_path = candidate_md if candidate_md.exists() else legacy_md

    if not report_json_path.exists():
        raise HTTPException(status_code=404, detail="Check report not found.")

    report_data = json.loads(report_json_path.read_text(encoding="utf-8"))
    for placement in report_data.get("placements", []):
        for creative in placement.get("creatives", []):
            if not creative.get("screenshot_url") and creative.get("screenshot_path"):
                try:
                    rel = Path(creative["screenshot_path"]).relative_to(OUTPUT_DIR)
                    creative["screenshot_url"] = f"/output/{rel.as_posix()}"
                except ValueError:
                    pass
    summary_text = summary_md_path.read_text(encoding="utf-8") if summary_md_path.exists() else ""

    return {
        "report": report_data,
        "summary_markdown": summary_text,
    }


@app.delete("/api/campaigns/{campaign_id}/checks/{check_id}")
async def api_delete_check(campaign_id: int, check_id: int):
    """Deletes an individual check from SQLite and removes its folder on disk."""
    deleted = database.delete_check(campaign_id, check_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Check not found.")

    check_num = deleted.get("check_num") or check_id
    check_dir = OUTPUT_DIR / str(campaign_id) / "checks" / str(check_num)
    if check_dir.exists():
        shutil.rmtree(check_dir, ignore_errors=True)

    # Clean up report_path and summary_path if they exist outside check_dir
    for key in ("report_path", "summary_path"):
        if deleted.get(key):
            try:
                p = Path(deleted[key])
                if p.exists() and check_dir not in p.parents:
                    p.unlink(missing_ok=True)
            except Exception:
                pass

    return {"status": "success", "campaign_id": campaign_id, "check_id": check_id}


def _is_within_output_dir(path: Path) -> bool:
    try:
        resolved = path.resolve()
        root = OUTPUT_DIR.resolve()
        return resolved == root or root in resolved.parents
    except Exception:
        return False


def _remove_check_artifacts(check_row: dict[str, Any]) -> None:
    campaign_id = check_row.get("campaign_id")
    check_num = check_row.get("check_num") or check_row.get("check_id")
    check_dir = OUTPUT_DIR / str(campaign_id) / "checks" / str(check_num)
    if _is_within_output_dir(check_dir) and check_dir.exists():
        shutil.rmtree(check_dir, ignore_errors=True)
    for key in ("report_path", "summary_path"):
        raw = check_row.get(key)
        if raw:
            try:
                p = Path(raw)
                if _is_within_output_dir(p) and p.exists() and p.is_file():
                    p.unlink(missing_ok=True)
            except Exception:
                pass


def _extract_active_job_context(active_jobs: list[dict[str, Any]]) -> tuple[set[int], set[Path], bool]:
    """Returns (campaign_ids, staged_paths, has_active_single_tag)."""
    campaign_ids: set[int] = set()
    staged_paths: set[Path] = set()
    has_single_tag = False
    for job in active_jobs:
        if job.get("job_type") == "TAG_AUDIT":
            has_single_tag = True
        meta_raw = job.get("metadata_json")
        if not meta_raw:
            continue
        try:
            meta = json.loads(meta_raw)
        except Exception:
            continue
        if meta.get("staged_path"):
            try:
                staged_paths.add(Path(meta["staged_path"]).resolve())
            except Exception:
                pass
        for camp in meta.get("campaigns") or []:
            if isinstance(camp, dict) and camp.get("campaign_id") is not None:
                try:
                    campaign_ids.add(int(camp["campaign_id"]))
                except Exception:
                    pass
    return campaign_ids, staged_paths, has_single_tag


def _cleanup_staging_dir(
    older_than: Optional[datetime] = None,
    exclude_paths: Optional[set[Path]] = None,
) -> None:
    staging_dir = OUTPUT_DIR / "staging"
    if not staging_dir.exists() or not _is_within_output_dir(staging_dir):
        return
    excl = exclude_paths or set()
    cutoff_ts = older_than.timestamp() if older_than is not None else None
    for entry in list(staging_dir.iterdir()):
        try:
            if not _is_within_output_dir(entry):
                continue
            if entry.resolve() in excl:
                continue
            if cutoff_ts is not None and entry.stat().st_mtime >= cutoff_ts:
                continue
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
        except Exception:
            pass


def _cleanup_preview_dir(skip: bool = False) -> None:
    if skip:
        return
    preview_dir = OUTPUT_DIR / "preview"
    if preview_dir.exists() and _is_within_output_dir(preview_dir):
        shutil.rmtree(preview_dir, ignore_errors=True)


def _clear_output_dir(
    exclude_campaign_ids: Optional[set[int]] = None,
    exclude_staged_paths: Optional[set[Path]] = None,
    skip_preview: bool = False,
) -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    excl_camps = {str(c) for c in (exclude_campaign_ids or set())}
    removed = 0
    for entry in list(OUTPUT_DIR.iterdir()):
        if not _is_within_output_dir(entry):
            continue
        if entry.name == "staging":
            _cleanup_staging_dir(older_than=None, exclude_paths=exclude_staged_paths)
            removed += 1
            continue
        if entry.name == "preview":
            if not skip_preview:
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
            continue
        if entry.name in excl_camps:
            continue
        try:
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
            removed += 1
        except Exception:
            pass
    return removed


@app.get("/api/storage/cleanup-preview")
async def api_storage_cleanup_preview():
    """Returns preview counts for all three bulk storage cleanup options."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=60)
    older_checks, skipped_invalid = database.get_checks_older_than(cutoff)
    older_check_ids = [int(c["check_id"]) for c in older_checks]
    empty_camps = database.get_empty_campaign_ids_after_deleting_checks(older_check_ids)
    beyond_2 = database.get_checks_beyond_recent_limit(keep_per_campaign=2)
    counts = database.get_storage_counts()
    active_job_ids = database.get_active_job_ids()

    return {
        "cutoff_date": cutoff.isoformat(),
        "older_than_60_days_checks": len(older_checks),
        "older_than_60_days_empty_campaigns": len(empty_camps),
        "skipped_invalid_dates": skipped_invalid,
        "beyond_recent_2_checks": len(beyond_2),
        "total_campaigns": counts["total_campaigns"],
        "total_checks": counts["total_checks"],
        "total_jobs": counts["total_jobs"],
        "active_job_ids": active_job_ids,
    }


@app.post("/api/storage/cleanup")
async def api_storage_cleanup(req: StorageCleanupRequest):
    """Executes one of the three bulk storage cleanup modes."""
    mode = (req.mode or "").strip()
    if mode not in ("older_than_60_days", "keep_recent_2", "delete_all"):
        raise HTTPException(status_code=400, detail=f"Unsupported cleanup mode: {mode}")

    active_jobs = database.get_active_jobs()
    active_job_ids = [j["job_id"] for j in active_jobs]
    active_camp_ids, active_staged_paths, has_active_single_tag = _extract_active_job_context(active_jobs)

    if mode == "older_than_60_days":
        cutoff = datetime.now(timezone.utc) - timedelta(days=60)
        older_checks, skipped_invalid = database.get_checks_older_than(cutoff)
        check_ids = [int(c["check_id"]) for c in older_checks]
        empty_camp_ids = database.get_empty_campaign_ids_after_deleting_checks(check_ids)
        if req.dry_run:
            return {
                "status": "success",
                "mode": mode,
                "dry_run": True,
                "deleted_checks": len(check_ids),
                "deleted_campaigns": len(empty_camp_ids),
                "skipped_invalid_dates": skipped_invalid,
                "cutoff_date": cutoff.isoformat(),
            }
        deleted_checks, deleted_campaign_ids = database.delete_checks_by_ids(
            check_ids, delete_empty_campaigns=True
        )
        for ch in deleted_checks:
            _remove_check_artifacts(ch)
        for cid in deleted_campaign_ids:
            camp_dir = OUTPUT_DIR / str(cid)
            if _is_within_output_dir(camp_dir) and camp_dir.exists():
                shutil.rmtree(camp_dir, ignore_errors=True)
        _cleanup_staging_dir(older_than=cutoff, exclude_paths=active_staged_paths)
        _cleanup_preview_dir(skip=has_active_single_tag)
        deleted_jobs = database.delete_non_active_jobs(older_than=cutoff)
        return {
            "status": "success",
            "mode": mode,
            "dry_run": False,
            "deleted_checks": len(deleted_checks),
            "deleted_campaigns": len(deleted_campaign_ids),
            "deleted_jobs": deleted_jobs,
            "skipped_invalid_dates": skipped_invalid,
        }

    if mode == "keep_recent_2":
        to_delete = database.get_checks_beyond_recent_limit(keep_per_campaign=2)
        check_ids = [int(c["check_id"]) for c in to_delete]
        if req.dry_run:
            return {
                "status": "success",
                "mode": mode,
                "dry_run": True,
                "deleted_checks": len(check_ids),
                "deleted_campaigns": 0,
                "skipped_invalid_dates": 0,
            }
        deleted_checks, _ = database.delete_checks_by_ids(check_ids, delete_empty_campaigns=False)
        for ch in deleted_checks:
            _remove_check_artifacts(ch)
        _cleanup_staging_dir(older_than=None, exclude_paths=active_staged_paths)
        _cleanup_preview_dir(skip=has_active_single_tag)
        deleted_jobs = database.delete_non_active_jobs(older_than=None)
        return {
            "status": "success",
            "mode": mode,
            "dry_run": False,
            "deleted_checks": len(deleted_checks),
            "deleted_campaigns": 0,
            "deleted_jobs": deleted_jobs,
            "skipped_invalid_dates": 0,
        }

    # mode == "delete_all"
    if active_job_ids and not req.exclude_active_job:
        return JSONResponse(
            status_code=409,
            content={
                "detail": "An audit job is currently active. Cancel delete or delete everything except the current active job.",
                "active_job_ids": active_job_ids,
            },
        )

    counts = database.get_storage_counts()
    if req.dry_run:
        return {
            "status": "success",
            "mode": mode,
            "dry_run": True,
            "deleted_checks": counts["total_checks"],
            "deleted_campaigns": counts["total_campaigns"],
            "deleted_jobs": counts["total_jobs"],
            "skipped_invalid_dates": 0,
        }

    excl_jobs = active_job_ids if req.exclude_active_job else None
    excl_camps = sorted(active_camp_ids) if req.exclude_active_job else None
    db_counts = database.delete_all_stored_data(
        exclude_job_ids=excl_jobs,
        exclude_campaign_ids=excl_camps,
        vacuum=True,
    )
    _clear_output_dir(
        exclude_campaign_ids=active_camp_ids if req.exclude_active_job else None,
        exclude_staged_paths=active_staged_paths if req.exclude_active_job else None,
        skip_preview=has_active_single_tag if req.exclude_active_job else False,
    )
    return {
        "status": "success",
        "mode": mode,
        "dry_run": False,
        "deleted_checks": db_counts.get("checks", 0),
        "deleted_campaigns": db_counts.get("campaigns", 0),
        "deleted_jobs": db_counts.get("job_runs", 0),
        "skipped_invalid_dates": 0,
    }


def _mask_api_key(api_key: str) -> str:
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "*" * len(api_key)
    return f"{api_key[:4]}{'•' * min(12, len(api_key) - 8)}{api_key[-4:]}"


@app.get("/api/config/gemini-key")
async def api_get_gemini_key():
    """Returns the current Gemini API key status."""
    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GENAI_API_KEY") or "").strip()
    return {
        "configured": bool(api_key),
        "masked_key": _mask_api_key(api_key),
        "needs_prompt": not bool(api_key),
    }


@app.post("/api/config/gemini-key")
async def api_set_gemini_key(req: GeminiKeyRequest):
    """Saves a Gemini API key to the running environment and persists it to .env."""
    api_key = (req.api_key or "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="Gemini API key cannot be empty.")

    os.environ["GEMINI_API_KEY"] = api_key

    env_path = BASE_DIR / ".env"
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
        updated = False
        new_lines = []
        for line in lines:
            if line.strip().startswith("GEMINI_API_KEY="):
                new_lines.append(f'GEMINI_API_KEY="{api_key}"')
                updated = True
            else:
                new_lines.append(line)
        if not updated:
            new_lines.append(f'GEMINI_API_KEY="{api_key}"')
        env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    else:
        env_path.write_text(f'GEMINI_API_KEY="{api_key}"\n', encoding="utf-8")

    return {"status": "ok", "configured": True}


@app.delete("/api/config/gemini-key")
async def api_delete_gemini_key():
    """Deletes the Gemini API key from the running environment and .env."""
    os.environ.pop("GEMINI_API_KEY", None)
    os.environ.pop("GENAI_API_KEY", None)

    env_path = BASE_DIR / ".env"
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
        new_lines = [
            line for line in lines
            if not line.strip().startswith("GEMINI_API_KEY=")
            and not line.strip().startswith("GENAI_API_KEY=")
        ]
        env_path.write_text(("\n".join(new_lines) + "\n") if new_lines else "", encoding="utf-8")

    return {"status": "ok", "configured": False}


@app.get("/api/placements/tag")
async def api_get_placement_tag(folder: str):
    """Returns the raw JS tag for a placement from report_*.json (with tag.html fallback)."""
    raw = (folder or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Missing folder parameter")
    target_dir = (BASE_DIR / raw).resolve()
    if not _is_within_output_dir(target_dir):
        raise HTTPException(status_code=403, detail="Folder path is outside output directory")

    # Primary source: report_*.json in parent check directory
    parent_dir = target_dir.parent
    if _is_within_output_dir(parent_dir) and parent_dir.is_dir():
        for report_file in sorted(parent_dir.glob("report_*.json")):
            try:
                data = json.loads(report_file.read_text(encoding="utf-8"))
                for placement in data.get("placements", []):
                    pid_match = str(placement.get("placement_id", "")) == target_dir.name
                    tag_path_raw = placement.get("tag_path") or ""
                    path_match = bool(tag_path_raw) and Path(tag_path_raw).parent.resolve() == target_dir
                    if pid_match or path_match:
                        tag_html = (placement.get("tag_html") or "").strip()
                        if tag_html:
                            return {"tag": tag_html}
            except Exception:
                continue

    # Fallback source: tag.html inside target_dir
    tag_file = target_dir / "tag.html"
    if tag_file.is_file():
        html = tag_file.read_text(encoding="utf-8")
        match = re.search(r"<body[^>]*>(.*?)</body>", html, re.IGNORECASE | re.DOTALL)
        tag = (match.group(1) if match else html).strip()
        if tag:
            return {"tag": tag}

    raise HTTPException(status_code=404, detail="JS tag not found for this placement")
