"""Carousel Forge API — FastAPI gateway.

Generate Instagram/TikTok carousel images from a topic.
Uses Browser VNC (ChatGPT, Agent Browser) for image gen + R2 for storage.
"""
import sys
import json
import os
from pathlib import Path

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from config import API_PORT, CORS_ORIGINS
from schemas import (
    CreateJobRequest, JobResponse, JobListResponse, HealthResponse, SlideInfo,
)
from auth import verify_api_key
from request_logger import RequestLoggingMiddleware
from config_generator import generate_carousel_config

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import execute, query, query_one
from storage import get_public_url

app = FastAPI(
    title="Carousel Forge API",
    version="1.0.0",
    description="Generate Instagram/TikTok carousel images from a topic. Returns R2 URLs.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.add_middleware(RequestLoggingMiddleware)


@app.get("/playground", response_class=HTMLResponse)
async def playground():
    html_path = Path(__file__).resolve().parent / "playground.html"
    html = html_path.read_text()
    # Inject API key server-side — no user input needed
    from config import API_KEY
    html = html.replace("__API_KEY__", API_KEY)
    return html


@app.get("/health", response_model=HealthResponse)
async def health():
    try:
        rows = query("SELECT status, count(*) as cnt FROM jobs GROUP BY status")
        queue = {r["status"]: r["cnt"] for r in rows}
        depth = queue.get("pending", 0) + queue.get("running", 0)

        # Browser VNC health (replaces Friday Remote, Aug 18 2026)
        browser_ok = False
        if os.environ.get("BROWSER_IMAGE_ENABLED", "false").lower() == "true":
            try:
                _shared = Path(__file__).resolve().parent.parent.parent / "shared"
                sys.path.insert(0, str(_shared))
                import browser_image as _bi
                browser_ok = _bi.check_health()
            except Exception:
                pass

        # ── FRIDAY REMOTE disabled Aug 18 2026 — browser VNC replaces it ──
        # (uncomment + set BROWSER_IMAGE_ENABLED=false + pm2 restart to roll back)
        # friday_ok = False
        # friday_ext = 0
        # try:
        #     import urllib.request
        #     fr_req = urllib.request.Request(f"{FRIDAY_REMOTE_URL}/health")
        #     fr_req.add_header("User-Agent", "CarouselForge/1.0")
        #     resp = urllib.request.urlopen(fr_req, timeout=5)
        #     data = json.loads(resp.read())
        #     friday_ext = data.get("extensions", 0)
        #     friday_ok = friday_ext > 0
        # except Exception:
        #     pass
        # ── end friday remote ──

        return HealthResponse(
            status="ok",
            queue_depth=depth,
            browser_ok=browser_ok,
        )
    except Exception:
        return HealthResponse(status="degraded", queue_depth=0, browser_ok=False)


@app.post("/jobs", response_model=JobResponse)
async def create_job(req: CreateJobRequest, _: str = Depends(verify_api_key)):
    """Create a carousel job. Returns instantly — config generation runs in the worker."""
    if req.provider not in ("gemini", "chatgpt"):
        raise HTTPException(status_code=422, detail="Provider must be 'gemini' or 'chatgpt'")

    if req.template not in ("ai_illustrated", "hybrid_cover"):
        raise HTTPException(status_code=422, detail="Template must be 'ai_illustrated' or 'hybrid_cover'")

    # Insert job as "config_pending" — worker will run the viral LLM pipeline
    # If content_context provided, store it in config for the worker to use
    initial_config = {"include_promo": req.include_promo}
    if req.content_context:
        initial_config["content_context"] = req.content_context.model_dump(exclude_none=True)

    row = execute(
        """INSERT INTO jobs (topic, provider, template, slide_count, slides, config, status, webhook_url)
           VALUES (%s, %s, %s, %s, %s, %s, 'config_pending', %s)
           RETURNING *""",
        (
            req.topic,
            req.provider,
            req.template,
            req.slide_count,
            json.dumps([]),
            json.dumps(initial_config),
            req.webhook_url,
        ),
    )
    return _job_to_response(row)


@app.get("/jobs/{job_id}", response_model=JobResponse)
async def get_job(job_id: int, _: str = Depends(verify_api_key)):
    row = query_one("SELECT * FROM jobs WHERE id = %s", (job_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_to_response(row)


@app.get("/jobs", response_model=JobListResponse)
async def list_jobs(
    status: str = None,
    limit: int = 20,
    _: str = Depends(verify_api_key),
):
    if limit > 100:
        limit = 100
    if status:
        rows = query(
            "SELECT * FROM jobs WHERE status = %s ORDER BY id DESC LIMIT %s",
            (status, limit),
        )
    else:
        rows = query("SELECT * FROM jobs ORDER BY id DESC LIMIT %s", (limit,))
    return JobListResponse(
        jobs=[_job_to_response(r) for r in rows],
        total=len(rows),
    )


@app.post("/jobs/{job_id}/retry", response_model=JobResponse)
async def retry_job(job_id: int, _: str = Depends(verify_api_key)):
    row = query_one("SELECT * FROM jobs WHERE id = %s", (job_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Job not found")
    if row["status"] not in ("failed", "blocked"):
        raise HTTPException(status_code=400, detail="Can only retry failed/blocked jobs")

    # Reset failed slides to pending
    slides = row.get("slides", [])
    if isinstance(slides, str):
        slides = json.loads(slides)
    for s in slides:
        if s.get("status") in ("failed",):
            s["status"] = "pending"
            s["error"] = None
            s["r2_key"] = None
            s["image_url"] = None

    row = execute(
        """UPDATE jobs SET status = 'pending', error = NULL, slides = %s,
           attempt = 0 WHERE id = %s RETURNING *""",
        (json.dumps(slides, ensure_ascii=False), job_id),
    )
    return _job_to_response(row)


@app.get("/logs")
async def list_logs(
    status_code: int = None,
    path_filter: str = None,
    limit: int = 50,
    offset: int = 0,
    _: str = Depends(verify_api_key),
):
    """Query API request logs. Filter by status_code or path."""
    if limit > 500:
        limit = 500
    sql = "SELECT * FROM api_logs"
    params = []
    conditions = []
    if status_code:
        conditions.append("status_code = %s")
        params.append(status_code)
    if path_filter:
        conditions.append("path LIKE %s")
        params.append(f"%{path_filter}%")
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY timestamp DESC LIMIT %s OFFSET %s"
    params.extend([limit, offset])
    rows = query(sql, tuple(params))
    return {"logs": rows, "count": len(rows)}


def _job_to_response(row: dict) -> JobResponse:
    slides = row.get("slides", [])
    if isinstance(slides, str):
        slides = json.loads(slides)

    # Build image URLs from R2 keys
    for s in slides:
        if s.get("r2_key") and not s.get("image_url"):
            try:
                s["image_url"] = get_public_url(s["r2_key"])
            except Exception:
                pass

    slides_done = sum(1 for s in slides if s.get("status") == "done")

    return JobResponse(
        job_id=row["id"],
        status=row["status"],
        topic=row["topic"],
        provider=row.get("provider", "gemini"),
        caption=row.get("caption"),
        visual_style=row.get("visual_style"),
        color_palette=row.get("color_palette", []),
        slide_count=row.get("slide_count", 0),
        slides_done=slides_done,
        slides=[SlideInfo(**s) for s in slides],
        error=row.get("error"),
        created_at=row.get("created_at"),
        completed_at=row.get("completed_at"),
    )
