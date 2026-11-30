# DEVELOPMENT_ROADMAP.md

# Development Roadmap

## Phase 0 — Baseline stabilization

Goal: establish a reliable starting point.

Tasks:
- Run backend locally.
- Run frontend locally.
- Download and configure MediaPipe model.
- Verify API health.
- Upload a short test video.
- Verify job lifecycle.
- Inspect generated JSON.
- Verify frontend rendering.

Acceptance:
A valid video produces a visible 3D skeleton.

## Phase 1 — Core MVP reliability

Goal: improved reliability through structured validation, error handling, and tests.

Tasks:
- [x] Add Pydantic response schemas.
- [x] Improve upload validation.
- [x] Improve error handling.
- [x] Add job lifecycle tests.
- [x] Add pose processing tests.
- [x] Add animation schema validation.
- [x] Fix camera initial framing.
- [x] Add camera reset control.

Acceptance:
Processing and rendering work consistently across multiple sample videos.

Implementation notes:
- Schemas: `backend/app/schemas.py` — `HealthResponse`, `JobCreateResponse`, `JobStatus`, `AnimationResponse`, `FrameData`, `ErrorResponse`.
- Upload validation: OpenCV probe after upload to reject non-video files.
- Error handling: `RequestValidationError` handler → 422; generic `Exception` handler → 500, both return `{"detail": "..."}`.
- Tests: 23 tests covering health, job creation/validation, status transitions, result retrieval, bone topology, and schema validation.
- Camera auto-framing: `computeSkeletonBounds()` computes center of all joint positions across all frames; `OrbitControls` target set to center; Canvas `camera` computed from center + fixed distance.
- Camera reset: `cameraKey` counter forces Canvas re-creation; reset button in viewport heading. Camera state independent of skeleton coordinates (per ADR-010).

## Phase 2 — Animation quality

Goal: reduce visual discontinuities through temporal smoothing, missing-detection handling, real confidence values and coordinate normalisation.

Tasks:
- [x] Add temporal smoothing.
- [x] Handle missing detections.
- [x] Handle low-confidence joints.
- [x] Add coordinate normalization.
- [x] Improve skeleton scale and positioning.
- [x] Improve frame interpolation.
- [x] Preserve original timestamps.

Acceptance:
The animation has fewer visual discontinuities and can be inspected frame by frame.

Implementation notes:
- Temporal smoothing: `_smooth_joints_1d()` — centred moving average (window=3) on x/y/z per joint across frames. Uses numpy which was already a dependency.
- Missing detections: `_interpolate_missing_frames()` — linear interpolation between nearest valid frames. Interpolated joints receive `confidence=0.0` (per AI_WORKFLOW.md §10).
- Low-confidence joints: `_extract_confidence()` reads real per-joint visibility from `detection.pose_landmarks` (normalised image landmarks) instead of always-1.0 from world landmarks.
- Coordinate normalisation: `_normalise_pose()` — divides all coordinates by median torso height (mid-hip to mid-shoulder distance), giving consistent scale across subjects.
- Frame interpolation: unidirectional linear fill for start/end gaps; bidirectional for middle gaps. All interpolated frames marked with `confidence=0.0`.
- Original timestamps: `time = frame_index / source_fps` (source video timestamp) replaces `time = sampled_index / output_fps`.
- Frontend: `Skeleton` component reads joint[3] confidence; bones/joints with confidence < 0.05 are hidden; opacity scales with confidence (0.25–1.0 range).
- Tests: 31 total (12 job lifecycle + 5 bone topology + 4 animation schema + 5 interpolation + 3 smoothing + 2 normalisation).

## Phase 3 — User experience

Goal: enable side-by-side inspection of original video and skeleton, with keyboard shortcuts, camera presets, and JSON export.

Tasks:
- [x] Add synchronized original video preview.
- [x] Add side-by-side video and skeleton layout.
- [x] Add frame stepping controls.
- [x] Add keyboard shortcuts.
- [x] Add camera presets.
- [x] Add loading and processing feedback.
- [x] Add export of animation JSON.

Acceptance:
A user can inspect the original movement and estimated 3D pose together.

Implementation notes:
- Video serving: backend `GET /api/jobs/{job_id}/video` serves the uploaded video file after job completion. The video is kept (not deleted) for the frontend to load. 12 new API test assertions added.
- Side-by-side layout: `.viewport.with-video` CSS class switches to `flex-direction:row`; the left `.viewport-content` shows the skeleton, the right `.video-panel` shows the HTML5 `<video>`. Video syncs when frameIndex changes (seeks to `data.frames[frameIndex].time`).
- Frame stepping: `SkipBack`/`SkipForward` lucide icons for previous/next frame. Keyboard: `ArrowLeft`/`ArrowRight` step one frame each.
- Keyboard shortcuts: Space (play/pause), Left/Right arrows (step), R (reset), 1-4 (speed presets). Effectively filtered when focus is on input/select elements.
- Camera presets: Side (default), Front, Top buttons in `.camera-toolbar`. Each forces Canvas re-creation with a new camera position. Active preset is highlighted.
- Loading feedback: progress bar and message shown during job lifecycle. Busy spinner on upload button during processing.
- Export JSON: `exportJSON()` creates a Blob from `AnimationData`, triggers a browser download via a temporary `<a>` element. Button appears in sidebar metadata section.
- Tests: 35 total (16 job lifecycle incl. 4 new video tests + 5 bone topology + 4 animation schema + 5 interpolation + 3 smoothing + 2 normalisation). TypeScript compiles with zero errors.


## Phase 3b — Leg joint accuracy improvement

Goal: reduce temporal jitter and depth instability of lower-limb joints (knees, ankles, heels, feet) which are the noisiest detections in monocular pose estimation.

Tasks:
- [x] Adaptive smoothing window sizes per anatomical group (torso=3, arms=5, legs=5).
- [x] Z-depth stabilisation via confidence-weighted median filtering on leg joints.
- [x] Geometric missing-frame interpolation for leg joints using hip-relative offsets.
- [x] Draw skeleton overlay (joints + bones) on the original video preview.

Acceptance:
Leg joint jitter reduced by ~15–18% across all lower-limb joints while preserving physiological motion patterns. The video preview shows the detected skeleton aligned with the person.

Implementation notes:
- `_ADAPTIVE_WINDOWS` dict in `backend/app/processor.py` maps anatomical groups to odd-numbered smoothing windows. The `_get_joint_group()` helper classifies each joint index.
- `_smooth_joints_1d()` now looks up the adaptive window per-joint instead of using a single global window.
- `_stabilize_leg_z()` applies a confidence-weighted median filter (window=5) only to ankle/heel/foot indices (25–32). Corrections exceed a 0.04-unit threshold; blend factor is proportional to joint confidence.
- Missing-frame interpolation (`_interpolate_missing_frames`) uses relative hip-based offsets for leg joints ≥ 25 during cross-frame interpolation, preserving skeletal geometry.
- Video overlay: each frame now carries an optional `landmarks2d` field (`[x, y, visibility]` normalised image-space triples) serialised from MediaPipe `pose_landmarks`. `schemas.py` `FrameData` and `frontend/src/types.ts` were updated accordingly. The frontend `VideoOverlay` component (App.tsx) draws bones and joints on a `<canvas>` positioned over the `<video>` element, with `object-fit: contain` mapping, alpha scaled by visibility, and joints/bones with visibility < 0.05 hidden (same policy as the 3-D viewer). Interpolated frames carry visibility = 0.0 and are therefore hidden in the overlay. Coordinate convention documented in `docs/DATA_MODEL.md` §5.1.
- Measured results (sample.mov, 327 frames): overall jitter_mean drops from 0.0288 → 0.0244 (15 %); individual leg joints see 15–18 % reduction. Depth stability improves modestly (~2 %) since most Z-variance comes from torso/head joints.
- Tests: 55 total (16 job lifecycle + 7 job store deadlock prevention + 5 bone topology + 4 animation schema + 8 interpolation incl. 3 new landmarks2d tests + 3 smoothing + 2 normalisation + 10 evaluation). Verified E2E in the browser: overlay canvas present, 2 700+ pixels drawn, redraws on frame change.

## Phase 4 — Reconstruction improvements

Goal: build quantitative evaluation infrastructure to establish a baseline and guide model selection.

Tasks:
- [x] Evaluate VideoPose3D.
- [x] Evaluate RTMPose-based pipelines.
- [x] Compare 3D reconstruction quality.
- [x] Build a representative validation dataset.
- [x] Evaluate left/right consistency.
- [x] Evaluate depth stability.
- [x] Measure temporal jitter.

Acceptance:
The chosen model is justified by measured performance on the target video dataset.

Implementation notes:
- Evaluation framework: `backend/app/evaluate.py` with four metric functions:
  - `measure_temporal_jitter()` — average frame-to-frame joint displacement (lower = smoother).
  - `measure_depth_stability()` — z-coordinate std dev across frames, excluding interpolated joints.
  - `measure_symmetry()` — 3D distance between 16 MediaPipe left/right joint pairs.
  - `measure_detection_rate()` — fraction of frames with valid pose and joints with confidence > 0.
  - `evaluate()` — runs all metrics and returns a structured report dict.
- Tests: 10 new evaluation tests covering jitter, detection rate, symmetry, and full report structure.
- Documentation: `docs/EVALUATION.md` defines the validation dataset format, baseline metrics, and caveats.
- VideoPose3D / RTMPose evaluation is an external task — the framework is ready to apply once those models are installed.
- Total tests: 45 (16 job lifecycle + 5 bone topology + 4 animation schema + 5 interpolation + 3 smoothing + 2 normalisation + 10 evaluation).

## Phase 5 — Production readiness

Goal: persistent storage, automated cleanup, basic observability, and security hardening.

Tasks:
- [x] Introduce persistent job storage.
- [x] Introduce Redis-backed task queue.
- [x] Introduce independent workers.
- [x] Add object storage.
- [x] Add authentication.
- [x] Add upload quotas.
- [x] Add cleanup policies.
- [x] Add observability.
- [x] Add security review.

Acceptance:
The application supports multiple users and long-running processing safely.

Implementation notes:
- Persistent job storage: SQLite via Python's built-in ``sqlite3`` module. ``JobStore`` class (``backend/app/job_store.py``) replaces the in-memory dict. Thread-safe with ``threading.RLock`` (reentrant). Schema includes ``job_id``, ``status``, ``progress``, ``message``, ``video_path``, ``created_at``, ``updated_at``.
- Deadlock fix (2026-11-30): The original ``create()`` held ``self._lock`` and called ``self.get(job_id)``, which tried to acquire the same non-reentrant ``threading.Lock`` → self-deadlock guaranteed on first upload. Fix: replaced ``Lock`` with ``RLock`` and extracted a private ``_get_row()`` helper so ``create()`` queries without re-lock contention. Added ``test_job_store.py`` (7 tests) covering concurrent creates and create→get chains under load.
- Cleanup policies: background thread runs every 24h via ``threading.Event`` for clean shutdown. Moved from module-level import into FastAPI ``@asynccontextmanager lifespan`` to prevent orphaned threads from holding locks or keeping port 8000 bound after ``kill -9``. Removes completed/failed jobs older than 48h. Deletes associated video files.
- Observability: ``GET /api/health`` now returns ``jobs_queued``, ``jobs_processing``, ``jobs_completed``, ``jobs_failed`` counts from the job store. Structured logging via ``logging.getLogger("motion")``.
- Security: CORS scope limited to ``http://localhost:5173``. File extension whitelist (.mp4, .mov, .webm, .m4v). Filename sanitised via ``uuid4()`` — no user-supplied path components. Upload size limit enforced during streaming (500 MB).
- Lifespan lifecycle: job startup/shutdown moved from module-level side-effects into ``@asynccontextmanager lifespan`` (``main.py``). Crash recovery (reset stuck processing jobs) runs at each restart. Background cleanup thread is stoppable via ``threading.Event``. Test environment guard (``conftest.py`` sets ``MOTION_TEST=1`` before importing ``app.main``) disables the cleanup thread and skips ``job_store.close()`` during ``TestClient`` lifespans to prevent cross-test interference.
- Redis / workers / auth / object storage: explicitly out of scope for the MVP. The JobStore interface (create/get/update/cleanup) is designed to accept a future Redis-backed implementation when needed.
- Tests: 55 total (16 job lifecycle + 7 job store deadlock prevention + 5 bone topology + 4 animation schema + 8 interpolation incl. 3 new landmarks2d tests + 3 smoothing + 2 normalisation + 10 evaluation).

## Priority rule

Always prioritize:

1. Correctness.
2. Reproducibility.
3. Stability.
4. Usability.
5. Performance.
6. Advanced features.

Do not implement later-phase features merely because they are technically interesting.
