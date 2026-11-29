# Motion Reconstruction MVP

MVP web app: upload a side-view human movement video, estimate 33 MediaPipe pose landmarks on the server, and inspect an interactive 3D skeleton in the browser.

## Requirements

- **Python** ≥ 3.11
- **Node.js** ≥ 20
- **FFmpeg** (recommended) — `brew install ffmpeg`
- A **MediaPipe Pose Landmarker** model file (downloaded automatically by `setup.sh`)

---

## Quick start (first time)

```bash
bash setup.sh
```

This single command:

1. Checks Python, Node.js, FFmpeg are available.
2. Creates a Python virtual environment (`backend/.venv`).
3. Installs Python dependencies (FastAPI, MediaPipe, OpenCV, …).
4. Downloads the MediaPipe pose model (`backend/models/pose_landmarker_lite.task`).
5. Installs frontend dependencies (`npm install`).
6. Runs a smoke test (App import + TypeScript compilation).

---

## Start development servers

```bash
bash dev.sh              # start both servers in background
bash dev.sh --status     # show PID and last log lines
bash dev.sh --stop       # stop both servers
bash dev.sh --restart    # restart both
```

- **Frontend** → http://localhost:5173
- **Backend API** → http://localhost:8000
- **Swagger docs** → http://localhost:8000/docs

Optionally, start them manually in two terminals:

```bash
# Terminal 1 — Backend
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

```bash
# Terminal 2 — Frontend
cd frontend
npm run dev
```

---

## API

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/health` | Health check (`status`, `model_available`) |
| `POST` | `/api/jobs` | Upload video (multipart `file`); returns `{ job_id, status }` |
| `GET` | `/api/jobs/{job_id}` | Job status and progress |
| `GET` | `/api/jobs/{job_id}/result` | Completed animation JSON (available when status is `"completed"`) |

Supported formats: **MP4, MOV, WebM, M4V** · Max size: 500 MB.

---

## Project structure

```text
motion/
├── setup.sh              # Environment installer (run once)
├── dev.sh                # Dev launcher (start/stop/restart/status)
├── .gitignore
├── README.md
├── AUDIT_REPORT.md       # Full technical audit & intervention plan
├── backend/
│   ├── requirements.txt
│   └── app/              # FastAPI application
│       ├── main.py       # Endpoints + job registry
│       └── processor.py  # Video decode + MediaPipe + serialisation
├── frontend/
│   ├── package.json
│   └── src/              # React / Three.js application
│       ├── App.tsx       # Upload + viewer + timeline (single file)
│       ├── types.ts      # TypeScript types matching the API contract
│       └── main.tsx
├── sample/               # Test videos (not committed)
└── docs/                 # Design documents
    ├── PROJECT_SPEC.md
    ├── ARCHITECTURE.md
    ├── API_CONTRACT.md
    ├── DATA_MODEL.md
    ├── DEVELOPMENT_ROADMAP.md
    ├── TECHNICAL_DECISIONS.md
    ├── TESTING_STRATEGY.md
    └── AI_WORKFLOW.md
```

---

## Current MVP limitations

- **Monocular 3D pose estimation**, not metric motion capture. Depth is inferred and can be ambiguous.
- **Side-view footage** is the target use case. Keep the entire person visible, use a fixed camera, good lighting, and avoid motion blur.
- The MVP estimates pose landmarks and displays a **stick skeleton**. It does not reconstruct a photorealistic body mesh.
- Jobs and uploaded files are stored **locally**; there is no authentication, retention policy, or production queue yet.
- For long videos, use a lower processing FPS or add a durable job queue and object storage.

---

## Next engineering steps

1. Add persistent job metadata and cleanup.
2. Add temporal filtering and confidence-aware interpolation.
3. Calibrate scale and direction using known camera geometry if metric measurements are needed.
4. Add comparison view with source video and skeleton synchronized.
5. Add tests, upload limits, authentication, and isolated worker processes before deployment.
