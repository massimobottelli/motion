# AGENTS.md

# AI Coding Instructions — Motion Reconstruction

## 1. Project context

This project is a web application for monocular 3D human motion reconstruction.

The application accepts a side-view video of a human performing a movement, estimates human pose landmarks, reconstructs a 3D skeletal animation and displays it in an interactive browser-based viewer.

The initial target use case is running analysis.

## 2. Main objective

Build a reliable MVP with the following workflow:

1. Upload a human movement video.
2. Process the video on the backend.
3. Detect human body landmarks.
4. Generate a temporally consistent 3D pose sequence.
5. Serialize the animation.
6. Render a 3D skeleton in the browser.
7. Allow manual timeline navigation.
8. Allow camera rotation, zoom and pan.

## 3. Technology stack

### Frontend
- React
- TypeScript
- Vite
- Three.js
- React Three Fiber
- Drei

### Backend
- Python 3.11
- FastAPI
- MediaPipe Pose Landmarker
- OpenCV
- NumPy
- FFmpeg

## 4. General coding rules

- Use TypeScript strict mode.
- Use Python type hints.
- Keep functions small and focused.
- Separate business logic from API endpoints.
- Avoid unnecessary dependencies.
- Do not introduce architectural complexity without a concrete requirement.
- Never silently change API contracts.
- Never silently change coordinate conventions.
- Never remove existing functionality without documenting the reason.
- Prefer deterministic processing.
- Handle missing or low-confidence landmarks explicitly.
- Keep frontend and backend types synchronized.

## 5. Computer vision rules

- The target input is a single-camera side-view video.
- The initial pose topology contains 33 MediaPipe landmarks.
- Use one detected person in the initial MVP.
- Preserve frame timestamps.
- Preserve landmark visibility/confidence information.
- Never treat estimated monocular depth as ground-truth metric depth.
- Do not claim biomechanical accuracy without validation.
- Document coordinate transformations explicitly.

## 6. 3D rendering rules

- Use Three.js through React Three Fiber.
- Represent joints as 3D points.
- Represent bones as connections between joints.
- Keep animation state separate from camera state.
- Timeline navigation must be deterministic.
- Camera rotation must not modify skeletal coordinates.
- Use interpolation when appropriate.
- Avoid creating unnecessary Three.js objects every render.

## 7. API rules

- Backend endpoints must use consistent response schemas.
- Return meaningful HTTP errors.
- Validate uploaded file types and sizes.
- Do not expose server filesystem paths.
- Do not trust filenames supplied by users.
- Long-running processing must be represented by jobs.
- Processing errors must be visible to the frontend.

## 8. Development workflow

Before implementing a task:

1. Read this file.
2. Read relevant documentation under `docs/`.
3. Inspect the existing implementation.
4. Identify affected modules.
5. Explain the proposed implementation.
6. Implement the smallest coherent change.
7. Run relevant tests.
8. Report modified files and test results.
9. Update documentation if behavior or contracts changed.

## 9. Definition of done

A task is complete only when:

- The implementation matches the requested behavior.
- Relevant tests pass.
- Existing functionality remains intact.
- Error conditions are handled.
- Documentation is updated where necessary.
- No unsupported accuracy claims are introduced.

## 10. Scope protection

Do not implement the following unless explicitly requested:

- Photorealistic 3D avatars.
- Multi-camera reconstruction.
- Full biomechanical analysis.
- Real-time webcam processing.
- User authentication.
- Cloud infrastructure.
- Multi-user collaboration.

Prioritize a working and testable MVP over premature optimization.