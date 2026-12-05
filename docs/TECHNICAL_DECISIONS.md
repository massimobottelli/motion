# TECHNICAL_DECISIONS.md

# Architecture Decision Records

## ADR-001 — Client-server architecture

Decision: use React frontend and Python backend.

Reason:
- Python has a mature computer vision ecosystem.
- React and Three.js provide a flexible interactive 3D environment.
- Processing can evolve independently of visualization.

## ADR-002 — MediaPipe Pose Landmarker

Decision: use MediaPipe Pose Landmarker for the initial MVP.

Reason:
- 33 body landmarks.
- 3D world landmark output.
- Video processing support.
- Accessible implementation.

Limitation:
MediaPipe world landmarks are estimated relative to the detected person. They must not be treated as a calibrated reconstruction of absolute world coordinates.

## ADR-003 — Monocular reconstruction

Decision: start with a single camera.

Reason:
- Simplifies recording requirements.
- Reduces infrastructure requirements.
- Allows rapid MVP development.

Limitation:
Depth estimation is ambiguous from a single RGB camera.

Future alternatives:
- VideoPose3D.
- RTMPose + 3D lifting model.
- Motion-specific temporal models.
- Multi-camera reconstruction.

## ADR-004 — Skeleton representation

Decision: represent the body as a graph.

Nodes represent anatomical landmarks.

Edges represent skeletal connections.

The initial implementation uses the MediaPipe 33-landmark topology.

## ADR-005 — Three.js

Decision: use Three.js through React Three Fiber.

Reason:
- WebGL-based rendering.
- Interactive camera controls.
- Flexible geometry.
- Good React integration.

## ADR-006 — JSON animation format

Decision: serialize the animation as structured JSON in the initial MVP.

Reason:
- Easy debugging.
- Easy integration.
- Simple API contract.

Future optimization:
- Binary arrays.
- Float32Array.
- Compression.
- Streaming or chunked loading.

## ADR-007 — Local storage

Decision: use local filesystem storage initially.

Reason:
- No infrastructure dependencies.
- Simple development.
- Easy debugging.

This is not a production-ready storage architecture.

## ADR-008 — Background processing

Decision: use FastAPI background tasks initially.

Reason:
- Simple implementation.
- Sufficient for local MVP development.

Future:
- Celery or Dramatiq.
- Redis.
- Independent worker processes.

## ADR-009 — Coordinate system

Canonical viewer coordinate system:

- X: horizontal, positive right.
- Y: vertical, positive up.
- Z: depth, positive toward the viewer.

All backend outputs must be converted into this convention before serialization.

Document any source-model coordinate conversion explicitly.

## ADR-010 — Separation of camera and animation

Decision: animation coordinates must remain independent of camera controls.

Camera transformations are visualization-only.

The user must be able to inspect the same pose from different viewpoints
without modifying the source animation.


## ADR-011 — Reentrant lock for JobStore

Decision: ``JobStore`` uses ``threading.RLock`` (reentrant) instead of ``threading.Lock``.

Reason:
- The public ``create()`` method calls ``self.get(job_id)`` internally to return
  the inserted row. With a non-reentrant ``Lock`` this caused a self-deadlock on
  every first upload request, which blocked the HTTP threadpool permanently.
- A private ``_get_row()`` helper is used under lock so that if ``get()`` or any
  other public method is ever re-used inside locked sections, it will not deadlock.
- ``RLock`` is a safety net; the preferred discipline is to avoid calling public
  methods from within a locked section.

Limitation:
- ``RLock`` only prevents self-deadlocks on the same thread. If two threads
  acquire the lock in different order they can still dead-lock. Since the server
  uses a single worker process this is acceptable for the MVP.

Impact:
- Restores reliable job creation under concurrent load.
- New test suite ``test_job_store.py`` validates deadlock freedom via 10 parallel
  creates and create→get chain tests.


## ADR-012 — FastAPI lifespan for lifecycle management

Decision: move all module-level side-effects (job-store reset, cleanup-thread
startup, ``atexit`` registration) into a ``@asynccontextmanager lifespan``.

Reason:
- Module-level imports run at import time, *before* ``uvicorn --reload`` has created
  the listening socket. Side-effects there could trigger before the server is ready
  to accept requests.
- On shutdown, orphan worker processes left by ``kill -9`` or reloader crashes would
  keep file locks and hold the TCP port bound indefinitely (because the reloader
  parent inherits the socket fd).
- A lifespan ensures clean startup/shutdown sequencing: cleanup thread starts after
  the app is fully initialised, and joins cleanly on shutdown with ``threading.Event``
  signal.

Test mode: setting ``MOTION_TEST=1`` before importing ``app.main`` disables the
cleanup thread and skips ``job_store.close()`` during ``TestClient`` lifespans.


## ADR-013 — Adaptive smoothing for lower-limb joints *(superseded by ADR-015)*

Decision: use different temporal smoothing windows per anatomical group — torso=3, arms=5, legs=5.

Reason:
- Baseline measurement showed leg joints (indices 25–32) have 2–5× higher
  temporal jitter than torso/head joints (0.06–0.07 vs 0.015 mean displacement/frame).
- A uniform window of 3 under-smooths the noisy leg signals; a uniform window of 5
  would over-smooth the stable torso.
- The group classification uses `_get_joint_group()` which maps each index to
  "torso" (<11), "arms" (11–22), or "legs" (≥23).

Impact:
- Overall jitter_mean reduced from 0.0288 → 0.0244 (15 %).
- Leg joint jitter reduced uniformly by ~15–18 % across all indices 25–32.
- Physiological motion is preserved because the wider window (half=2 frames at 30 fps
  ≈ 67 ms) is well within the timescale of normal limb movement.


## ADR-014 — Z-depth stabilisation for leg joints *(superseded by ADR-015)*

Decision: apply confidence-weighted median filtering only to leg Z coordinates.

Reason:
- Monocular ambiguity makes depth estimation noisier for distal joints (feet, ankles)
  that are farther from the camera's optical axis in side-view recordings.
- Median filtering removes spike outliers while preserving smooth physiological
  flexion-extension motion. A simple moving average would blur true motion.
- The blend factor (proportional to joint visibility confidence) prevents corrections
  on genuinely uncertain detections from being smoothed into false positions.

Limitation:
- Only affects the z-coordinate; X/Y smoothing is handled by adaptive moving average.
- Threshold of 0.04 units was empirically chosen — larger values may over-correct.


## ADR-015 — Stride-locked harmonic modelling of cyclic motion

Decision: replace the stacked post-processing heuristics of ADR-013/ADR-014
(adaptive moving-average windows, Z-depth median-blend stabilisation,
hip-relative geometric interpolation) with a stride-locked cyclic-motion model:
each joint trajectory is decomposed into a harmonic model fitted to the
detected gait-cycle frequency, plus a winsorised, low-passed residual.

Reason:
- The stacked filters fought each other: the median-blend acted only above a
  hard 0.04 threshold, producing visible step artefacts (jerky feet), and the
  moving average attenuated the extremes of the cyclic trajectory, flattening
  the circular shape of the leg motion.
- A plain low-pass filter cannot separate running motion from detection noise:
  on the sample clip, in-band noise (1–2.75 Hz) overlaps the gait harmonics.
  Raising the cutoff to preserve the waveform admits the noise; lowering it
  flattens the cycle amplitude. A single zero-phase low-pass at 3× the stride
  frequency still left ≈ 4 velocity inversions/s (raw: 12.3/s).
- The robust separation is by phase, not by frequency: a Fourier model locked to
  the stride frequency (K=3 harmonics + linear trend, least-squares fit) is the
  natural parametric form of regular circular leg motion. Non-gait noise —
  single-frame spikes, monocular jitter — is uncorrelated with the cycle and
  cancels out of the fit. The unexplained residual is winsorised at 2.5 robust
  MADs (this also kills single-frame spikes in the low-pass residual when
  MAD≈0) and only its slow component (≤ 1.0× the stride frequency) is kept.
  Empirically on the front-facing run-in-place sample: 2.8 inversions/s,
  max frame-to-frame Δ 1.21→0.08, ankle-y acceleration std −82 %, while the
  cycle amplitude is preserved (std −6 %).
- The stride frequency is estimated from the vertical ankle trajectory (the
  mean of both ankles — invariant to MediaPipe left/right label swaps —
  despiked with a Hampel-style mask before the FFT). The FFT peak search runs
  in 0.5–4 Hz and requires a clearly dominant peak and at least two full cycles.
  Because the FFT bin resolution is coarse, the estimate is refined by a 1-D
  residual-minimising scan (±15 %, 61 steps). When no dominant periodicity is
  found, the pipeline falls back to a plain zero-phase low-pass at 6 Hz.
- All filtering is zero-phase (real, even frequency gain in the Fourier domain),
  so the cyclic motion is not shifted in time; linear detrending and reflection
  padding limit edge artefacts.

Simplification:
- Removed: `_smooth_joints_1d`, `_stabilize_leg_z`, `_get_joint_group`,
  `_ADAPTIVE_WINDOWS`, `_LEG_CHAINS` (unused) and the hip-relative
  interpolation branch (algebraically identical to plain linear interpolation).
- Added: `_median_filter`/`_despike` (Hampel-style spike rejection),
  `_stride_reference`, `_estimate_stride_frequency`, `_refine_stride_frequency`,
  `_harmonic_design`, `_smooth_cyclic`.

Limitation:
- The model improves the temporal consistency of cyclic motion only; it does not
  resolve the monocular depth ambiguity (ADR-003) and makes no claim of
  biomechanical accuracy.
- Non-cyclic or too-short clips use the fixed 6 Hz fallback; clips with strong
  cadence drift over many seconds degrade the fixed-frequency harmonic fit
  (acceptable for the MVP clip lengths).
- Harmonic content beyond K=3 (very stiff impacts) is conservatively flattened.

Supersedes: ADR-013, ADR-014.