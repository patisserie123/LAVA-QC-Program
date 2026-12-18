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
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any, Optional
import uuid

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import audit_service
from audit_service import OUTPUT_DIR, run_full_audit, test_single_tag
from config import (
    JOB_HEARTBEAT_INTERVAL_SECONDS,
    JOB_LEASE_SECONDS,
    SYNTHETIC_SINGLE_TAG_CAMPAIGN_ID,
)
import database
from parser import parse_excel_media_plan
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


class TestTagRequest(BaseModel):
    tag_html: str
    declared_dimension: Optional[str] = None
    target_model: str = "Ranger"
    campaign_type: str = "RAQ"
    ocr_backend: str = "auto"


class GeminiKeyRequest(BaseModel):
    api_key: str
    device_id: Optional[str] = None


class DeviceAckRequest(BaseModel):
    device_id: str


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


@app.post("/api/test-tag")
async def api_test_single_tag(req: TestTagRequest):
    """Starts an in-memory single tag check job and returns 202 Accepted (or 409 Conflict)."""
    if not req.tag_html or not req.tag_html.strip():
        raise HTTPException(status_code=400, detail="Tag HTML string is required.")

    database.init_db()
    job_id = str(uuid.uuid4())
    campaigns_meta = [{
        "campaign_id": SYNTHETIC_SINGLE_TAG_CAMPAIGN_ID,
        "campaign_name": "Single Tag Test",
        "target_model": req.target_model,
        "campaign_type": req.campaign_type,
        "check_id": 1,
        "total_placements": 1,
    }]
    acquired, fencing_token, active_job_id = database.acquire_job_lock(
        job_id=job_id,
        job_type="SINGLE_TAG",
        instance_id=INSTANCE_ID,
        total_placements=1,
        metadata={
            "target_model": req.target_model,
            "campaign_type": req.campaign_type,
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
                "campaign_id": SYNTHETIC_SINGLE_TAG_CAMPAIGN_ID,
                "campaign_name": "Single Tag Test",
                "target_model": req.target_model,
                "campaign_type": req.campaign_type,
                "check_id": 1,
                "total_campaigns": 1,
                "total_placements": 1,
                "campaigns": campaigns_meta,
            })
            _emit_job_event(job_id, "campaign_start", campaigns_meta[0])

            tag_task = asyncio.create_task(
                test_single_tag(
                    tag_html=req.tag_html,
                    declared_dim=req.declared_dimension,
                    target_model=req.target_model,
                    campaign_type=req.campaign_type,
                    ocr_backend=req.ocr_backend,
                )
            )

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
                result = await tag_task
            except asyncio.CancelledError:
                unrun_summary = f"Check was Cancelled. Remaining 1 placement tags in campaign {SYNTHETIC_SINGLE_TAG_CAMPAIGN_ID} were not run."
                database.update_job_status(
                    job_id,
                    fencing_token,
                    "CANCELLED",
                    verdict="CANCELLED",
                    metadata={"unrun_summary": unrun_summary},
                )
                _emit_job_event(job_id, "cancelled", {
                    "campaign_id": SYNTHETIC_SINGLE_TAG_CAMPAIGN_ID,
                    "check_id": 1,
                    "verdict": "CANCELLED",
                    "total": 1,
                    "completed": 0,
                    "unrun_summary": unrun_summary,
                })
                return
            finally:
                watcher.cancel()
                try:
                    await watcher
                except BaseException:
                    pass

            result["campaign_id"] = SYNTHETIC_SINGLE_TAG_CAMPAIGN_ID
            database.record_job_placement_result(
                job_id,
                fencing_token,
                int(result.get("placement_id", SYNTHETIC_SINGLE_TAG_CAMPAIGN_ID)),
                SYNTHETIC_SINGLE_TAG_CAMPAIGN_ID,
                result,
            )
            verdict = result.get("verdict", "FAIL")
            database.update_job_status(
                job_id,
                fencing_token,
                "COMPLETED",
                verdict=verdict,
                metadata={
                    "summary_markdown": result.get("summary_markdown", ""),
                },
            )
            _emit_job_event(job_id, "placement_done", result)
            _emit_job_event(job_id, "campaign_complete", {
                "campaign_id": SYNTHETIC_SINGLE_TAG_CAMPAIGN_ID,
                "check_id": 1,
                "verdict": verdict,
                "total": 1,
            })
            _emit_job_event(job_id, "complete", {
                "campaign_id": SYNTHETIC_SINGLE_TAG_CAMPAIGN_ID,
                "check_id": 1,
                "verdict": verdict,
                "total": 1,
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
    """Receives an Excel file, saves temporarily, and returns parsed placement preview."""
    if not file.filename.endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Only .xlsx or .xlsm files are supported.")

    temp_file = Path(tempfile.mktemp(suffix=".xlsx", prefix="upload_"))
    try:
        contents = await file.read()
        temp_file.write_bytes(contents)

        placements = parse_excel_media_plan(temp_file)
        if not placements:
            raise HTTPException(status_code=400, detail="No placements detected in uploaded sheet.")

        # Save to a persistent staging area so audit can run against it
        staging_dir = OUTPUT_DIR / "staging"
        staging_dir.mkdir(parents=True, exist_ok=True)
        staged_path = staging_dir / f"{uuid.uuid4()}_{file.filename}"
        shutil.copy(temp_file, staged_path)

        # Multi-campaign & multi-worksheet detection
        campaign_groups: dict[int, list] = {}
        sheet_names = sorted(list(set(p.sheet_name for p in placements if p.sheet_name)))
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
        return preview
    finally:
        if temp_file.exists():
            temp_file.unlink()


@app.post("/api/audit")
async def api_start_audit(
    staged_path: str = Form(...),
    concurrency: int = Form(8),
    ocr_backend: str = Form("auto"),
):
    """Starts a full campaign audit job and returns 202 Accepted (or 409 Conflict)."""
    file_path = Path(staged_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Staged media plan file not found.")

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
                excel_path=file_path,
                concurrency=concurrency,
                on_event=on_event,
                ocr_backend=ocr_backend,
                cancel_event=cancel_event,
                job_id=job_id,
                fencing_token=fencing_token,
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
        "campaigns": meta.get("campaigns"),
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


def _mask_api_key(api_key: str) -> str:
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "*" * len(api_key)
    return f"{api_key[:4]}{'•' * min(12, len(api_key) - 8)}{api_key[-4:]}"


@app.get("/api/config/gemini-key")
async def api_get_gemini_key(device_id: Optional[str] = None):
    """Returns the current Gemini API key status and whether the device needs first-open prompting."""
    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GENAI_API_KEY") or "").strip()
    cleaned_device = (device_id or "").strip()
    is_new_device = bool(cleaned_device) and not database.is_known_device(cleaned_device)
    return {
        "configured": bool(api_key),
        "api_key": api_key,
        "masked_key": _mask_api_key(api_key),
        "is_new_device": is_new_device,
        "needs_prompt": is_new_device or not bool(api_key),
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

    if req.device_id and req.device_id.strip():
        database.register_device(req.device_id.strip())

    return {"status": "ok", "configured": True}


@app.post("/api/config/device-ack")
async def api_ack_device(req: DeviceAckRequest):
    """Marks a device_id as having completed the first-open Gemini API key prompt."""
    device_id = (req.device_id or "").strip()
    if not device_id:
        raise HTTPException(status_code=400, detail="device_id cannot be empty.")
    database.register_device(device_id)
    return {"status": "ok", "device_id": device_id}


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
