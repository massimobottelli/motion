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

Tasks:
- Add temporal smoothing.
- Handle missing detections.
- Handle low-confidence joints.
- Add coordinate normalization.
- Improve skeleton scale and positioning.
- Improve frame interpolation.
- Preserve original timestamps.

Acceptance:
The animation has fewer visual discontinuities and can be inspected frame by frame.

## Phase 3 — User experience

Tasks:
- Add synchronized original video preview.
- Add side-by-side video and skeleton layout.
- Add frame stepping controls.
- Add keyboard shortcuts.
- Add camera presets.
- Add loading and processing feedback.
- Add export of animation JSON.

Acceptance:
A user can inspect the original movement and estimated 3D pose together.

## Phase 4 — Reconstruction improvements

Tasks:
- Evaluate VideoPose3D.
- Evaluate RTMPose-based pipelines.
- Compare 3D reconstruction quality.
- Build a representative validation dataset.
- Evaluate left/right consistency.
- Evaluate depth stability.
- Measure temporal jitter.

Acceptance:
The chosen model is justified by measured performance on the target video dataset.

## Phase 5 — Production readiness

Tasks:
- Introduce persistent job storage.
- Introduce Redis-backed task queue.
- Introduce independent workers.
- Add object storage.
- Add authentication.
- Add upload quotas.
- Add cleanup policies.
- Add observability.
- Add security review.

Acceptance:
The application supports multiple users and long-running processing safely.

## Priority rule

Always prioritize:

1. Correctness.
2. Reproducibility.
3. Stability.
4. Usability.
5. Performance.
6. Advanced features.

Do not implement later-phase features merely because they are technically interesting.