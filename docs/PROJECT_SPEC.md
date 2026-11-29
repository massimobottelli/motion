# PROJECT_SPEC.md

# Product Specification — Motion Reconstruction

## 1. Product vision

Motion Reconstruction is a web application that converts a video of a human movement into an interactive 3D skeletal animation.

The initial target is a person running, recorded from a lateral camera perspective.

The product is designed to make human movement inspectable frame by frame.

## 2. Target user workflow

1. User opens the application.
2. User uploads a video.
3. Application validates the video.
4. Backend creates a processing job.
5. Backend analyzes the video.
6. Backend estimates 3D body landmarks.
7. Backend generates animation data.
8. Frontend loads the animation.
9. User inspects the skeleton in 3D.

## 3. MVP functional requirements

### FR-01 — Video upload

Supported formats:
- MP4
- MOV
- WebM
- M4V

Initial maximum file size: 500 MB.

The system must validate file extensions and actual media content.

### FR-02 — Video processing

The backend must:
- Decode the uploaded video.
- Read source FPS and frame count.
- Extract frames.
- Preserve timestamps.
- Process one person.
- Run pose estimation.
- Store the resulting animation.

### FR-03 — Pose estimation

The initial implementation uses MediaPipe Pose Landmarker.

Expected output:
- 33 body landmarks.
- 3D landmark coordinates.
- Visibility/confidence information where available.
- One pose per processed frame.

### FR-04 — 3D reconstruction

The system must generate a temporally ordered sequence of 3D poses.

The initial implementation uses MediaPipe world landmarks.

The system must document that monocular 3D reconstruction is an estimate and does not provide guaranteed absolute spatial measurements.

### FR-05 — Skeleton rendering

The frontend must display:
- Joint markers.
- Bone connections.
- A neutral background.
- A 3D coordinate reference.
- An interactive camera.

### FR-06 — Timeline

The user must be able to:
- Play.
- Pause.
- Restart.
- Move the timeline manually.
- Select playback speed.
- Navigate to individual frames.

### FR-07 — Camera controls

The user must be able to:
- Rotate the camera.
- Zoom in and out.
- Pan the scene.
- Reset the camera.

Camera interaction must not modify the animation.

### FR-08 — Processing status

The frontend must display:
- Queued status.
- Processing status.
- Progress.
- Completion.
- Failure and error messages.

## 4. Non-functional requirements

- Responsive interface.
- Predictable API contracts.
- Modular architecture.
- Deterministic timeline navigation.
- Reasonable memory consumption.
- Clear error handling.
- Reproducible local development environment.

## 5. Input video recommendations

Recommended recording conditions:

- Entire body visible.
- Lateral camera position.
- Fixed camera.
- Good lighting.
- Minimal motion blur.
- No major occlusions.
- Single person in frame.
- Consistent camera position.

These are recommendations, not guaranteed prerequisites for successful detection.

## 6. Explicit exclusions

The MVP does not guarantee:

- Anatomically exact 3D reconstruction.
- Absolute world coordinates.
- Accurate ground reaction forces.
- Joint angles validated for clinical use.
- Photorealistic body reconstruction.
- Accurate hidden-limb reconstruction.

## 7. Acceptance criteria

The MVP is accepted when:

1. A valid video can be uploaded.
2. A processing job is created.
3. Pose landmarks are generated.
4. An animation JSON is produced.
5. The frontend displays the skeleton.
6. Timeline navigation changes the displayed pose.
7. Camera rotation works independently.
8. Processing failures are communicated clearly.