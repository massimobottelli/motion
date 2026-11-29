# AUDIT_REPORT.md

# Technical Audit — Motion Reconstruction MVP

Date: 2026-11-29
Scope: full repository audit against `AGENTS.md`, `docs/PROJECT_SPEC.md`, `docs/ARCHITECTURE.md`, `docs/API_CONTRACT.md`, `docs/DATA_MODEL.md`, `docs/TESTING_STRATEGY.md`, `docs/DEVELOPMENT_ROADMAP.md`.

Method: static inspection of all source files. No runtime verification (no server run, no video processed) was performed during this audit; anything not executed is marked as **not verified**.

---

## 1. Repository state

```text
/
├── AGENTS.md, README.md, AUDIT_REPORT.md
├── docs/                      # 8 design documents
├── backend/
│   ├── requirements.txt
│   └── app/
│       ├── __init__.py
│       ├── main.py            # FastAPI app + endpoints + in-memory job registry
│       └── processor.py       # video decode + MediaPipe + serialization (monolith)
└── frontend/
    ├── package.json, tsconfig.json, vite.config.ts, index.html
    └── src/
        ├── App.tsx            # upload + polling + viewer + timeline (single file)
        ├── types.ts, main.tsx, style.css
```

Notable absences:

- No tests of any kind (no pytest, no Vitest, no test configuration).
- No `.gitignore` visible in the file listing (risk: `backend/data/`, `.venv`, `node_modules`, `.DS_Store` committed).
- No linting/formatting configuration.
- No CI.
- `backend/app/` does not follow the target structure from `ARCHITECTURE.md` (no `api/`, `core/`, `services/`, `schemas/`, `workers/`). The docs explicitly allow a simpler initial structure, so this is acceptable *if* tracked as debt.

---

## 2. Feature status: implemented vs. specified

Legend: ✅ implemented (code exists and is plausible; runtime not verified) · 🟡 partial · ❌ specified but missing.

### FR-01 Video upload
- ✅ Extension whitelist (mp4/mov/webm/m4v), 500 MB streaming size limit enforced while writing.
- ✅ Filenames not trusted: upload stored as `{job_id}{suffix}`.
- ❌ **Actual media content validation** (PROJECT_SPEC: "validate file extensions **and actual media content**"). A renamed text file passes the extension check, creates a job, and only fails later inside `process_video` with a generic error.
- 🟡 No client-side pre-validation of type/size; the browser uploads the whole file before the server rejects it.

### FR-02 Video processing
- ✅ Decode via OpenCV, source FPS + frame count read, frames streamed (no full-video memory load), single person (`num_poses=1`).
- 🟡 **Timestamps**: serialized `time` values are *reconstructed* from `sampled_index / output_fps`, where `output_fps = source_fps / sample_every`. This is internally consistent, but if the container reports a wrong/0/variable FPS (common with WebM VFR or some MOV files), all timestamps drift from the real video timeline. `CAP_PROP_FPS = 0` silently falls back to `target_fps = 30`, silently changing the time base.
- 🟡 Visibility is preserved as the 4th element of each joint (good), but no aggregate detection-state field per frame exists beyond `joints: null`.

### FR-03 Pose estimation
- ✅ MediaPipe Pose Landmarker, VIDEO running mode, 33 landmarks, world landmarks, visibility captured.
- 🟡 Model is re-instantiated for every job (no reuse); acceptable for MVP, wasteful under multiple jobs.

### FR-04 3D reconstruction
- ✅ Uses `pose_world_landmarks` (metric-ish, hip-centered) — correct per ADR-002/ADR-003.
- ✅ README documents monocular estimate limitations.
- 🔴 **Coordinate conversion is questionable and undocumented at code level** (see §6).

### FR-05 Skeleton rendering
- ✅ Joint spheres, bone cylinders, background, grid + axesHelper (coordinate reference), OrbitControls.
- ❌ Confidence is never used for rendering (DATA_MODEL §8: reduced opacity / hidden for low confidence). The 4th joint component is parsed into `number[][]` but ignored.
- 🔴 New Three.js geometries/materials are created through JSX on every frame render (~68 meshes × 30 fps); see §8.

### FR-06 Timeline
- ✅ Play, pause, restart (button), manual seek (range slider), playback speed (0.25–2×).
- 🟡 No dedicated frame-step buttons/keyboard; slider is the only frame navigation (arguably satisfies "navigate to individual frames", weakly).
- 🟡 Playback uses `setInterval` at `1000/(fps*speed)` and advances exactly 1 frame per tick: timer drift/throttling makes playback non-deterministic w.r.t. real time (frames silently play slow). `frames[].time` is displayed but not used for scheduling, contrary to DATA_MODEL §7.

### FR-07 Camera controls
- ✅ Rotate, zoom, pan via OrbitControls; camera state is separate from animation data (ADR-010 respected).
- ❌ **Camera reset is missing** (also a Phase-1 roadmap item: "Add camera reset control").

### FR-08 Processing status
- ✅ Queued/processing/progress/failed surfaced in the sidebar; completion triggers result fetch.
- 🟡 Polling has no `response.ok` check on the status endpoint; a transient network error **permanently kills polling** and shows a raw error, even though the job may still be running server-side.

### API contract (API_CONTRACT.md)
- ✅ `GET /api/health`, `POST /api/jobs`, `GET /api/jobs/{id}`, `GET /api/jobs/{id}/result` exist with the documented semantics; errors use FastAPI `{"detail": …}`.
- ❌ **`schemaVersion` is missing** from the serialized animation (DATA_MODEL §2 requires `"schemaVersion": "1.0"`), and it is absent from the frontend type too — the contract is silently narrower than documented on both sides.
- ❌ No Pydantic response schemas anywhere; endpoints return raw dicts (API_CONTRACT §6: "Validate responses using explicit backend schemas"). Job status/progress/response shapes are unvalidated.
- 🟡 `GET /api/jobs/{id}/result` loads the entire JSON with `__import__("json").loads(result_path.read_text())` — a filesystem-path-free response (good), but the whole file is parsed into memory and re-serialized per request; also an inline `__import__` hack.
- 🟡 `409` for "result before completion" is reasonable but undocumented in the contract.
## 3. Prioritized issue list

Priority scale: **Critical** = breaks correctness/contract or data integrity · **High** = spec violation or realistic failure mode · **Medium** = quality/perf/robustness · **Low** = hygiene.

### Critical

| ID | Area | Issue |
|----|------|-------|
| C1 | 3D coordinates | **Z-axis sign of world landmarks is likely inverted relative to the documented convention.** MediaPipe pose *world* landmarks use x-right, y-down, z **toward the camera**. `processor.py` writes `[x, -y, -z]` and labels the result `"x-right,y-up,z-depth"` where DATA_MODEL/ADR-009 define z as *positive toward the viewer*. Negating z maps "toward camera" to "away from viewer", so the serialized convention appears to be **z away from viewer** — either the label or the negation is wrong. Additionally, MediaPipe world landmark handedness produces a mirrored skeleton for typical footage; nobody has verified facing direction. Not verified at runtime — must be validated with a known recording before any fix. |
| C2 | API contract | **`schemaVersion` missing** from backend payload and frontend type. Any future incompatible format change has no version anchor; the contract documented in DATA_MODEL is not what is produced. |
| C3 | Testing | **Zero tests** despite `TESTING_STRATEGY.md` defining the required matrix (video, pose, reconstruction, animation, API, frontend). Per AGENTS §9 ("relevant tests pass") the project currently cannot satisfy its own definition of done, and coordinate/serialization regressions are undetectable. |
| C4 | Frame/timestamps | **Silent time-base fabrication when `CAP_PROP_FPS` is 0 or wrong**: `source_fps = cap.get(FPS) or 30`. For variable-frame-rate WebM (explicitly a supported format in FR-01) the average FPS is used, so all serialized `time` values can be systematically wrong, breaking the documented "preserve frame timestamps" requirement and any future video-skeleton sync. |

### High

| ID | Area | Issue |
|----|------|-------|
| H1 | Frontend robustness | Polling effect (App.tsx ~L66-90) never checks `response.ok` on the status call; any transient failure (server restart with in-memory registry → 404, network blip) aborts polling forever and surfaces a raw message. With `uvicorn --reload` during development this is *guaranteed* to happen on every code change. |
| H2 | Architecture | Backend is a 2-file monolith: `processor.py` mixes video service, pose service, reconstruction, and animation serialization; `main.py` mixes routing, registry, storage, and worker. No Pydantic schemas. Blocks every Phase-1 task (schema validation, tests, error handling). Docs allow a simple start, but this is now the main refactor bottleneck. |
| H3 | Spec gap | **No camera reset control** (FR-07, Phase-1 roadmap). |
| H4 | Spec gap | Upload does not validate actual media content (FR-01); failure appears only as a job error after upload completed. |
| H5 | Frontend/render | Confidence values are serialized but never consumed: no opacity mapping, no low-confidence handling, no indication of missing vs. detected joints (AI_WORKFLOW §10 requires these categories to be distinguishable; DATA_MODEL §8 defines the rendering behavior). |
| H6 | Frontend UX/robustness | Playback loop: `setInterval` + 1-frame increment is not frame-accurate, ignores `frames[].time`, loops to frame 0 and pauses at the end (undocumented behavior), and restart-on-end is conflated with the Restart button semantics. |
| H7 | Ops | No cleanup policy for `backend/data/results/` (grows unbounded); uploaded file is deleted (good) but results never are. Combined with the in-memory registry, orphaned result files accumulate after every restart. |

---
### Medium

| ID | Area | Issue |
|----|------|-------|
| M1 | Performance | `Skeleton` re-renders ~68 meshes (33 joints + 35 bones) with JSX-declared `sphereGeometry`/`cylinderGeometry`/`meshStandardMaterial` on every animation frame. Violates AGENTS §6 ("Avoid creating unnecessary Three.js objects every render"). Should use instanced/merged geometry or imperative ref updates driven by `useFrame`. |
| M2 | Performance/ops | MediaPipe model loaded per job; multiple concurrent jobs each load a model and run in threadpool threads with no concurrency limit → unbounded memory/CPU on several simultaneous uploads. |
| M3 | Correctness (minor) | `duration = frames[-1].time` understates duration by one frame interval; frontend displays it as total duration. Cosmetic but wrong by definition. |
| M4 | Rendering | `setFromUnitVectors` bone orientation is fine for antiparallel vectors (Three handles it), but bones whose length < 0.0001 are dropped — with noisy landmarks, bones can flicker in/out frame to frame. |
| M5 | Frontend config | `API = 'http://localhost:8000'` hardcoded; no env var, breaks any non-default deployment. |
| M6 | Errors | `message: str(exc)` is stored and shown verbatim to the user; exceptions can embed server filesystem paths (AGENTS §7: do not expose server paths). |
| M7 | API | `get_result` reads and `json.loads` the whole file per request; should stream (`FileResponse`) or cache. Also the inline `__import__("json")` is a smell. |
| M8 | Data model | No per-frame detection-state field; `joints: null` is the only signal, and the frontend simply renders nothing (skeleton pops in/out with no continuity hint). Phase-2 territory, but the *schema* for it should be decided now to avoid a contract break later. |
| M9 | Repo hygiene | No `.gitignore` protection observed for `backend/data/`, `backend/models/*.task`, `.venv`, `node_modules`, `.DS_Store` (a `.DS_Store` is already present in the tree). |
| M10 | Job registry | `jobs` dict untyped (`dict[str, Any]`), no state-transition guard (e.g., nothing prevents a completed job from being overwritten), lost on restart by design (documented, acceptable, but polling behavior after restart is poor — see H1). |

### Low

| ID | Area | Issue |
|----|------|-------|
| L1 | Docs/stack | FFmpeg is listed in the stack (AGENTS §3) and "recommended" in README but never used; OpenCV bundles its own codecs. Either use it (robust metadata reading) or remove it from the required stack. |
| L2 | Frontend | `noUnusedLocals/noUnusedParameters` disabled despite TS strict mode being a stated requirement. |
| L3 | Frontend | In React 18 StrictMode dev, the polling effect re-arms on status transitions (dependency array includes `job?.status`), resetting the 1 s cadence at each transition — harmless but noisy. |
| L4 | API | `progress`/`message` on job responses are undocumented field names in API_CONTRACT (it shows them in the example but never specifies them as schema). |
| L5 | Logging | No logging at all in the backend; processing failures are only visible through the job message. |
| L6 | CORS | `allow_credentials=True` unnecessary for this tokenless MVP. |

---
## 4. Cross-cutting summaries

### 4.1 Frontend ↔ backend compatibility

- Types are manually duplicated (`frontend/src/types.ts` vs. Python dicts) with no generation/validation. Currently consistent **except** for the missing `schemaVersion` on both sides (C2).
- `Frame.joints` is `number[][] | null` on the frontend; backend emits `null` for undetected frames — compatible.
- Job polling assumes fields `job_id/status/progress/message` exist; a non-2xx body (e.g., FastAPI error `{"detail": ...}`) is parsed as a `Job`, producing `undefined` progress — no runtime type guard.
- `status` is typed as bare `string`, not a union of the four documented states.

### 4.2 3D reconstruction & coordinates

- Pipeline (world landmarks → `[x, -y, -z]` → "x-right,y-up,z-depth") is **unverified** and most likely mislabeled on the z axis (C1). There is no test, no fixture, and no documentation in code of the source-model axes, violating AI_WORKFLOW §5 ("Document model-specific assumptions") and ADR-009 ("Document any source-model coordinate conversion explicitly").
- No left/right or facing-direction validation exists.
- World landmarks are hip-centered, so the skeleton floats around the origin while the Grid lies at y=0 — the figure appears to "swim" relative to the ground plane. No ground anchoring exists (acceptable for MVP, should be a known limitation).

### 4.3 Frames & timestamps

- Timestamps are synthesized from a possibly-wrong FPS rather than measured per frame (C4). OpenCV can retrieve per-frame PTS via `CAP_PROP_POS_MSEC` (imperfect but far better than assuming constant FPS); FFmpeg/ffprobe would be the robust option (ties into L1).
- `frame_count` from `CAP_PROP_FRAME_COUNT` is metadata-only and unreliable for some containers; it is used only for progress, so impact is low.
- `sample_every = round(source_fps / target_fps)` silently decimates e.g. 60 fps → 30 fps; the effective output FPS is reported correctly (`fps` field), which is good.

### 4.4 Performance

- Per-frame React reconciliation of the whole skeleton (M1) is the main frontend hot spot.
- Backend: per-frame full-resolution inference is inherent; sampling already mitigates it. Model reload per job (M2) and unbounded concurrency (M2) are the main backend risks.
- Result JSON: single `json.dumps` of all frames in memory — fine for MVP-scale videos, borderline for 500 MB-input long clips.

### 4.5 Missing tests (mapped to TESTING_STRATEGY.md)

- Backend: **all** of it — video service (valid/invalid/corrupt/empty/fps/frame count), pose service (init/detected/none/missing/confidence), reconstruction (coordinate conversion, finite values, missing detections, timestamp ordering, topology stability), animation service (JSON shape, counts, bone indices, schema version), API (upload success/unsupported/oversized/unknown job/status/failed/completed).
- Frontend: **all** of it — Vitest + React Testing Library are not even installed.
- 3D viewer checks and the end-to-end scenario: not automated, and no manual verification is recorded anywhere.
- Minimum viable starting point: pure-function tests for the coordinate transform, timestamp math, payload shape, and API error paths — these require only small refactors to make the logic importable (see plan, Step 2).
## 5. What is *not* verified

- Nothing was executed: no backend run, no frontend build (`npm run build`), no video processed, no browser check. All ✅ marks mean "code exists and looks correct", not "verified working".
- The MediaPipe version actually installed (requirements pin `>=0.10.14,<none>`) — API surface (`pose_world_landmarks`, VIDEO mode) matches 0.10.x but must be confirmed in the venv.
- Whether `pose_landmarker_lite.task` exists locally (`/api/health` reports it).

---

## 6. Incremental intervention plan (priority order)

Guiding rules: one coherent change per step; no rewrites; every step keeps the app runnable; tests accompany each step; contracts never change silently.

### Phase A — Stop the bleeding (correctness & contract)

1. **A1 — Verify the coordinate convention (C1) before touching code.** Process a known recording (e.g., person walking left-to-right in front of a fixed camera), dump one frame's world landmarks, and determine actual axis orientation and handedness. Then either fix the negation or fix the `coordinateSystem` label, and document the conversion in `processor.py` + DATA_MODEL. *No code change until measurement is done.*

2. **A2 — Add `schemaVersion: "1.0"`** to the backend payload and to `frontend/src/types.ts` (C2). Purely additive, backward compatible.

3. **A3 — Make timestamps honest (C4).** Read per-frame `CAP_PROP_POS_MSEC` when available; validate/flag when `CAP_PROP_FPS` is 0 or implausible instead of silently substituting 30; serialize the actual measured time base. If FPS is unreliable for a format (WebM VFR), surface a warning in the job message rather than fabricating times.

4. **A4 — First test harness (C3, partial).** Extract pure functions (coordinate transform, timestamp computation, payload assembly) so they are importable without running MediaPipe; add pytest for those + API tests with FastAPI `TestClient` (upload validation, unknown job, 409 before completion, health). No new runtime dependencies beyond `pytest`/`httpx` (test-only).

### Phase B — Robustness (spec compliance)

5. **B1 — Harden polling (H1).** Check `response.ok`, distinguish "job not found" (offer reset) from transient errors, add bounded retries with backoff instead of permanently stopping.

6. **B2 — Media content validation (H4).** After upload, probe the file (OpenCV open + first-frame read) *before* marking the job queued, or synchronously reject with 400. Keeps FR-01 honest.

7. **B3 — Pydantic response schemas (H2, partial).** `JobStatusResponse`, `JobCreatedResponse`, `AnimationResponse` with explicit fields; typed job registry (`dataclass`/`pydantic` model) with legal state transitions. No field renames.

8. **B4 — Camera reset (H3).** Expose OrbitControls ref + reset button (drei supports this cleanly). Small, isolated.

9. **B5 — Result & upload hygiene (H7, M6, M7).** `FileResponse` for results, sanitize user-visible error messages (no paths), add results cleanup policy (e.g., delete-on-restart or age-based) and a `.gitignore` covering `data/`, `models/`, `.venv`, `node_modules`, `.DS_Store` (M9).

### Phase C — Architecture alignment (enables Phase-1/2 roadmap)

10. **C1 — Split `processor.py` into the documented services** (`video_service`, `pose_service`, `reconstruction_service`, `animation_service`) and move endpoints into `api/`, config into `core/config.py`. Behavior-preserving refactor; tests from A4 guard it.

11. **C2 — Concurrency & model lifecycle (M2).** Cache the landmarker (thread-safe reuse or a small worker pool), cap concurrent jobs (semaphore), reject with 503 when saturated.

### Phase D — Rendering & playback quality (Phase-2 roadmap)

12. **D1 — Confidence-aware rendering (H5).** Map joint visibility to opacity/hidden per DATA_MODEL §8; keep null-frame gaps explicit.

13. **D2 — Perf: stop recreating geometry (M1).** Refactor `Skeleton` to update positions via refs/`useFrame` (or instanced meshes + a single `LineSegments` for bones). Verify visually that nothing else changes.

14. **D3 — Time-based playback (H6).** Drive playback from `requestAnimationFrame` + `frames[].time` (with speed as a time multiplier); document end-of-playback behavior; optional frame-step buttons/keyboard.

15. **D4 — Duration fix (M3) and `API` base URL via env (M5).**

### Explicitly out of scope (per AGENTS §10 / roadmap)

Multi-camera, biomechanical analysis, webcam, auth, cloud, avatars, Redis/Postgres/S3 (Phase 5), VideoPose3D/RTMPose evaluation (Phase 4) — none of these until Phases A–D are done.

---

## 7. Suggested first PR

Smallest coherent, high-value change: **A2 + A4-partial** (add `schemaVersion` to payload and type; add pytest harness covering coordinate transform + payload shape + API error paths). It anchors the contract and creates the safety net every later step depends on — with the explicit caveat that A1 (coordinate verification) gates any change to the transform itself.

---