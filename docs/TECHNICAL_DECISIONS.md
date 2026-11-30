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

The user must be able to inspect the same pose from different viewpoints without modifying the source animation.