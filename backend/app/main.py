from __future__ import annotations

import json
import os
import uuid
import shutil
from pathlib import Path
from typing import Any

import cv2
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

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

# In-memory job registry is sufficient for a local MVP; replace with a DB/queue for deployment.
jobs: dict[str, dict[str, Any]] = {}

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
    return HealthResponse(status="ok", model_available=MODEL_PATH.exists())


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
                    raise HTTPException(
                        413, "Video troppo grande: limite 500 MB."
                    )
                out.write(chunk)
    finally:
        await file.close()

    # Quick validity check: try to open with OpenCV.
    probe = cv2.VideoCapture(str(upload_path))
    if not probe.isOpened():
        upload_path.unlink(missing_ok=True)
        raise HTTPException(400, "Il file non contiene un video valido.")
    probe.release()

    jobs[job_id] = {
        "job_id": job_id,
        "status": "queued",
        "progress": 0,
        "message": "In coda",
    }
    background_tasks.add_task(run_job, job_id, upload_path)
    return JobCreateResponse(job_id=job_id, status="queued")


def run_job(job_id: str, upload_path: Path):
    jobs[job_id].update(status="processing", message="Analisi del video")
    try:
        result_path = RESULT_DIR / f"{job_id}.json"

        def report(progress: int, message: str):
            jobs[job_id].update(progress=progress, message=message)

        process_video(
            video_path=upload_path,
            model_path=MODEL_PATH,
            output_path=result_path,
            progress_callback=report,
        )
        jobs[job_id].update(
            status="completed",
            progress=100,
            message="Elaborazione completata",
            video_path=str(upload_path),  # keep the video for serving
        )
    except Exception as exc:
        jobs[job_id].update(status="failed", message=str(exc))
        upload_path.unlink(missing_ok=True)


@app.get("/api/jobs/{job_id}/video")
def get_video(job_id: str):
    """Serve the uploaded video for a completed job."""
    job = jobs.get(job_id)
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
    job = jobs.get(job_id)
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
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job non trovato")
    if job["status"] != "completed":
        raise HTTPException(409, "Elaborazione non completata")
    result_path = RESULT_DIR / f"{job_id}.json"
    if not result_path.exists():
        raise HTTPException(404, "Risultato non disponibile")
    return JSONResponse(
        content=json.loads(result_path.read_text())
    )
