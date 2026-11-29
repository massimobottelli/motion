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

The user must be able to inspect the same pose from different viewpoints without modifying the source animation.