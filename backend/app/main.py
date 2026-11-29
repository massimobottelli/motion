from __future__ import annotations

import json
import logging
import os
import uuid
import shutil
import atexit
import time as time_module
from pathlib import Path
from typing import Any

import cv2
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .job_store import JobStore
from .processor import process_video
from .schemas import (
    AnimationResponse,
    ErrorResponse,
    HealthResponse,
    JobCreateResponse,
    JobStatus,
)

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
RESULT_DIR = DATA_DIR / "results"
MODEL_PATH = BASE_DIR / "models" / "pose_landmarker_lite.task"

for directory in (UPLOAD_DIR, RESULT_DIR):
    directory.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Motion Reconstruction API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Job store (SQLite) ─────────────────────────────────────────────────────
job_store = JobStore(DATA_DIR / "jobs.db")
# Backwards-compatible alias for tests; new code should use job_store directly.
jobs = job_store
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("motion")

# Timer-based cleanup of old jobs (runs once at startup and then daily).
_CLEANUP_THREAD = None

def _start_cleanup_loop(store: JobStore, interval_hours: int = 24):
    from threading import Thread

    def _loop():
        while True:
            try:
                removed = store.cleanup_old_jobs(max_age_hours=interval_hours * 2)
                if removed:
                    logger.info("Puliti %d job scaduti", removed)
            except Exception:
                logger.exception("Errore nella pulizia jobs")
            time_module.sleep(interval_hours * 3600)

    t = Thread(target=_loop, daemon=True)
    t.start()
    return t

# Start cleanup (will run once immediately on startup).
atexit.register(job_store.close)
_start_cleanup_loop(job_store)


ALLOWED_EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v"}
MAX_UPLOAD_BYTES = 500 * 1024 * 1024

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v"}
MAX_UPLOAD_BYTES = 500 * 1024 * 1024

# ── Exception handlers ─────────────────────────────────────────────────────


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    """Return consistent 422 error detail for invalid request payloads."""
    return JSONResponse(
        status_code=422,
        content=ErrorResponse(detail=str(exc)).model_dump(),
    )


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    """Catch-all that returns a deterministic 500 without leaking stack traces."""
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(detail="Errore interno del server.").model_dump(),
    )


# ── Endpoints ───────────────────────────────────────────────────────────────


@app.get("/api/health", response_model=HealthResponse)
def health():
    stats = job_store.stats()
    return HealthResponse(
        status="ok",
        model_available=MODEL_PATH.exists(),
        jobs_queued=stats.get("queued", 0),
        jobs_processing=stats.get("processing", 0),
        jobs_completed=stats.get("completed", 0),
        jobs_failed=stats.get("failed", 0),
    )


@app.post("/api/jobs", response_model=JobCreateResponse)
async def create_job(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            400, "Formato non supportato. Usa MP4, MOV, WebM o M4V."
        )
    if not MODEL_PATH.exists():
        raise HTTPException(
            503, "Modello MediaPipe mancante. Segui le istruzioni nel README."
        )

    job_id = str(uuid.uuid4())
    upload_path = UPLOAD_DIR / f"{job_id}{suffix}"
    size = 0
    try:
        with upload_path.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    out.close()
                    upload_path.unlink(missing_ok=True)
                    raise HTTPException(413, "Video troppo grande: limite 500 MB.")
                out.write(chunk)
    finally:
        await file.close()
    probe = cv2.VideoCapture(str(upload_path))
    if not probe.isOpened():
        upload_path.unlink(missing_ok=True)
        raise HTTPException(400, "Il file non contiene un video valido.")
    probe.release()
    job_store.create(job_id)
    background_tasks.add_task(run_job, job_id, upload_path)
    return JobCreateResponse(job_id=job_id, status="queued")


def run_job(job_id: str, upload_path: Path):
    job_store.update(job_id, status="processing", message="Analisi del video")
    try:
        result_path = RESULT_DIR / f"{job_id}.json"

        def report(progress: int, message: str):
            job_store.update(job_id, progress=progress, message=message)

        process_video(
            video_path=upload_path,
            model_path=MODEL_PATH,
            output_path=result_path,
            progress_callback=report,
        )
        job_store.update(
            job_id,
            status="completed",
            progress=100,
            message="Elaborazione completata",
            video_path=str(upload_path),
        )
    except Exception as exc:
        job_store.update(job_id, status="failed", message=str(exc))
        upload_path.unlink(missing_ok=True)


@app.get("/api/jobs/{job_id}/video")
def get_video(job_id: str):
    """Serve the uploaded video for a completed job."""
    job = job_store.get(job_id)
    if not job:
        raise HTTPException(404, "Job non trovato")
    if job["status"] != "completed":
        raise HTTPException(409, "Elaborazione non completata")
    video_path = job.get("video_path")
    if not video_path or not Path(video_path).exists():
        raise HTTPException(404, "Video non disponibile")
    from fastapi.responses import FileResponse
    return FileResponse(video_path, media_type="video/mp4")


@app.get("/api/jobs/{job_id}", response_model=JobStatus)
def get_job(job_id: str):
    job = job_store.get(job_id)
    if not job:
        raise HTTPException(404, "Job non trovato")
    return JobStatus(
        job_id=job["job_id"],
        status=job["status"],
        progress=job.get("progress", 0),
        message=job.get("message", ""),
    )


@app.get("/api/jobs/{job_id}/result")
def get_result(job_id: str):
    job = job_store.get(job_id)
    if not job:
        raise HTTPException(404, "Job non trovato")
    if job["status"] != "completed":
        raise HTTPException(409, "Elaborazione non completata")
    result_path = RESULT_DIR / f"{job_id}.json"
    if not result_path.exists():
        raise HTTPException(404, "Risultato non disponibile")
    return JSONResponse(content=json.loads(result_path.read_text()))
