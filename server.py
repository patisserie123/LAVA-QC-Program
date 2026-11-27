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
  - POST /api/chat: Optional Gemini-powered AI chat side-panel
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
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import audit_service
from audit_service import OUTPUT_DIR, run_full_audit, test_single_tag
import database
from parser import parse_excel_media_plan
from runner import BrowserManager

load_dotenv()

BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(exist_ok=True)

# In-memory SSE jobs store
# job_id -> asyncio.Queue
active_jobs: dict[str, asyncio.Queue] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize SQLite database
    database.init_db()
    # Warm up browser
    try:
        await BrowserManager.get_browser()
    except Exception as e:
        print(f"Warning: Browser pre-launch delayed: {e}")
    yield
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


class ChatRequest(BaseModel):
    message: str
    campaign_id: Optional[int] = None
    check_id: Optional[int] = None


@app.get("/", response_class=HTMLResponse)
async def serve_index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return HTMLResponse("<h1>Advertising Banner QC Engine is Running.</h1><p>Visit /static/index.html</p>")


@app.post("/api/test-tag")
async def api_test_single_tag(req: TestTagRequest):
    """Evaluates a single ad tag string in-memory without saving full audit files."""
    if not req.tag_html or not req.tag_html.strip():
        raise HTTPException(status_code=400, detail="Tag HTML string is required.")
    try:
        result = await test_single_tag(
            tag_html=req.tag_html,
            declared_dim=req.declared_dimension,
            target_model=req.target_model,
            campaign_type=req.campaign_type,
            ocr_backend=req.ocr_backend,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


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
    """Starts a full campaign audit job and returns a job_id for SSE streaming."""
    file_path = Path(staged_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Staged media plan file not found.")

    job_id = str(uuid.uuid4())
    queue: asyncio.Queue = asyncio.Queue()
    active_jobs[job_id] = queue

    # Run audit in background task
    async def worker():
        def on_event(event_name: str, data: dict):
            queue.put_nowait({"event": event_name, "data": data})

        try:
            await run_full_audit(
                excel_path=file_path,
                concurrency=concurrency,
                on_event=on_event,
                ocr_backend=ocr_backend,
            )
        except Exception as e:
            queue.put_nowait({"event": "error", "data": {"message": str(e)}})
        finally:
            queue.put_nowait({"event": "eof", "data": {}})

    asyncio.create_task(worker())
    return {"job_id": job_id}


@app.get("/api/stream/{job_id}")
async def api_stream_audit(job_id: str):
    """Streams live placement audit events over Server-Sent Events (SSE)."""
    if job_id not in active_jobs:
        raise HTTPException(status_code=404, detail="Job not found.")

    queue = active_jobs[job_id]

    async def event_generator():
        try:
            while True:
                item = await queue.get()
                event = item["event"]
                data = item["data"]
                if event == "eof":
                    yield f"event: eof\ndata: {{}}\n\n"
                    break
                yield f"event: {event}\ndata: {json.dumps(data)}\n\n"
        finally:
            active_jobs.pop(job_id, None)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/campaigns")
async def api_list_campaigns():
    """Returns all audited campaigns with their runs and verdicts."""
    db_camps = database.list_campaigns()
    results = []

    for c in db_camps:
        c_id = c["campaign_id"]
        camp_json_path = OUTPUT_DIR / str(c_id) / "campaign.json"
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
    """Returns campaign hierarchy and placements from campaign.json."""
    camp_json_path = OUTPUT_DIR / str(campaign_id) / "campaign.json"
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
    """Returns report.json and summary.md for a specific check run."""
    check_dir = OUTPUT_DIR / str(campaign_id) / "checks" / str(check_id)
    report_json_path = check_dir / "report.json"
    summary_md_path = check_dir / "summary.md"

    if not report_json_path.exists():
        raise HTTPException(status_code=404, detail="Check report not found.")

    report_data = json.loads(report_json_path.read_text(encoding="utf-8"))
    summary_text = summary_md_path.read_text(encoding="utf-8") if summary_md_path.exists() else ""

    return {
        "report": report_data,
        "summary_markdown": summary_text,
    }


@app.post("/api/chat")
async def api_ai_chat(req: ChatRequest):
    """
    Optional Gemini AI Chat Side-Panel endpoint.
    Answers natural language questions about campaign audit data.
    """
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {
            "reply": "⚠️ Gemini API key is not configured in `.env`. Core QC functions remain 100% operational. "
                     "To activate natural language chat, provide a `GEMINI_API_KEY` in `.env`.",
            "configured": False,
        }

    # Gather campaign context
    context_text = ""
    if req.campaign_id:
        camp_json = OUTPUT_DIR / str(req.campaign_id) / "campaign.json"
        if camp_json.exists():
            context_text += f"\nCampaign Data:\n{camp_json.read_text(encoding='utf-8')[:8000]}"
        if req.check_id:
            rep_path = OUTPUT_DIR / str(req.campaign_id) / "checks" / str(req.check_id) / "report.json"
            if rep_path.exists():
                context_text += f"\nCheck Report Data:\n{rep_path.read_text(encoding='utf-8')[:8000]}"

    prompt = (
        "You are the expert Ad Operations QC Assistant for Lava Digital Group.\n"
        "You answer questions regarding digital advertising campaign quality control audits.\n"
        "Here is the campaign audit data context:\n"
        f"{context_text}\n\n"
        f"User question: {req.message}"
    )

    try:
        from google import genai
        client = genai.Client(api_key=api_key)
        model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
        )
        return {"reply": response.text, "configured": True}
    except Exception as e:
        return {"reply": f"Error calling Gemini: {str(e)}", "configured": True}
