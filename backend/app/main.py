from __future__ import annotations

import os
import uuid
import shutil
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .processor import process_video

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


@app.get("/api/health")
def health():
    return {"status": "ok", "model_available": MODEL_PATH.exists()}


@app.post("/api/jobs")
async def create_job(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Formato non supportato. Usa MP4, MOV, WebM o M4V.")
    if not MODEL_PATH.exists():
        raise HTTPException(503, "Modello MediaPipe mancante. Segui le istruzioni nel README.")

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

    jobs[job_id] = {"job_id": job_id, "status": "queued", "progress": 0, "message": "In coda"}
    background_tasks.add_task(run_job, job_id, upload_path)
    return {"job_id": job_id, "status": "queued"}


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
        jobs[job_id].update(status="completed", progress=100, message="Elaborazione completata")
    except Exception as exc:
        jobs[job_id].update(status="failed", message=str(exc))
    finally:
        upload_path.unlink(missing_ok=True)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job non trovato")
    return job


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
    return JSONResponse(content=__import__("json").loads(result_path.read_text()))
