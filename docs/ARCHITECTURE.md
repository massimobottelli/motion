# ARCHITECTURE.md

# System Architecture

## 1. Overview

The application follows a client-server architecture.

The frontend handles user interaction and 3D visualization.

The backend handles video decoding, pose estimation, 3D pose processing and animation serialization.

## 2. High-level architecture

```text
                 USER
                  |
                  v
          REACT APPLICATION
                  |
          REST API / JSON
                  |
                  v
             FASTAPI
                  |
          JOB MANAGEMENT
                  |
                  v
           VIDEO PROCESSOR
                  |
          OPENCV / FFMPEG
                  |
                  v
        MEDIAPIPE POSE LANDMARKER
                  |
                  v
          3D POSE PROCESSING
                  |
                  v
          ANIMATION JSON
                  |
                  v
         THREE.JS VIEWER
```

## 3. Frontend architecture

Suggested structure:

```text
frontend/src/
├── components/
│   ├── Upload/
│   ├── Viewer/
│   ├── Timeline/
│   └── PlaybackControls/
│
├── features/
│   ├── video-upload/
│   ├── animation/
│   └── processing-jobs/
│
├── hooks/
│   ├── useAnimation.ts
│   ├── usePlayback.ts
│   └── useProcessingJob.ts
│
├── services/
│   └── api.ts
│
├── types/
│   └── animation.ts
│
├── App.tsx
└── main.tsx
```

### Frontend responsibilities

Upload:
- Select video.
- Validate file.
- Send multipart request.

Job management:
- Create processing job.
- Poll job status.
- Retrieve completed result.

Animation:
- Store animation data.
- Manage current frame.
- Manage playback state.
- Manage playback speed.

3D viewer:
- Render joints.
- Render bones.
- Manage camera.
- Display current pose.

Timeline:
- Convert frame index to time.
- Support manual seeking.
- Synchronize playback.

## 4. Backend architecture

Suggested structure:

```text
backend/app/
├── api/
│   ├── jobs.py
│   └── health.py
│
├── core/
│   ├── config.py
│   └── constants.py
│
├── services/
│   ├── video_service.py
│   ├── pose_service.py
│   ├── reconstruction_service.py
│   └── animation_service.py
│
├── schemas/
│   ├── jobs.py
│   └── animation.py
│
├── workers/
│   └── processing_worker.py
│
├── main.py
└── __init__.py
```

This is the target organization. The existing MVP may use a simpler structure initially; refactor incrementally.

### Backend responsibilities

Video service:
- Validate media.
- Read metadata.
- Extract frames.
- Preserve timestamps.

Pose service:
- Initialize MediaPipe.
- Run pose detection.
- Return landmark coordinates.
- Preserve confidence information.

Reconstruction service:
- Normalize coordinate conventions.
- Apply temporal filtering.
- Handle missing detections.
- Prepare 3D poses.

Animation service:
- Build animation data.
- Validate frame structure.
- Serialize JSON.

Worker:
- Execute long-running processing jobs.
- Update job status.
- Capture processing errors.

## 5. Processing pipeline

```text
UPLOAD
  |
  v
VALIDATE VIDEO
  |
  v
READ METADATA
  |
  v
EXTRACT FRAMES
  |
  v
POSE ESTIMATION
  |
  v
LANDMARK VALIDATION
  |
  v
3D COORDINATE TRANSFORMATION
  |
  v
TEMPORAL SMOOTHING
  |
  v
ANIMATION SERIALIZATION
  |
  v
RESULT READY
```

## 6. Storage

Initial implementation:
- Local filesystem.
- Temporary video storage.
- JSON animation results.
- In-memory job registry.

Future implementation:
- PostgreSQL for job metadata.
- Redis for task queues.
- S3-compatible object storage.
- Dedicated processing workers.

## 7. Processing lifecycle

A job follows these states:

```text
QUEUED
  |
  v
PROCESSING
  |
  +------> COMPLETED
  |
  +------> FAILED
```

Progress must be monotonic and between 0 and 100.

## 8. Important architecture constraints

- The frontend must never execute video inference.
- The backend must not depend on frontend rendering logic.
- The animation schema is the contract between backend and frontend.
- Camera state is independent of animation state.
- Processing must not be repeated when the user seeks the timeline.
- Large videos must not be loaded entirely into memory unnecessarily.