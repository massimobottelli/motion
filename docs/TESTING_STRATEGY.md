# TESTING_STRATEGY.md

# Testing Strategy

## 1. Objectives

Verify:
- Correct video processing.
- Correct landmark extraction.
- Correct coordinate transformations.
- Correct animation serialization.
- Correct frontend playback.
- Correct camera behavior.

## 2. Backend tests

Use pytest.

### Video service

Test:
- Valid MP4.
- Invalid media.
- Unsupported extension.
- Corrupt video.
- Empty video.
- FPS metadata.
- Frame count.

### Pose service

Test:
- Model initialization.
- Person detected.
- No person detected.
- Missing landmarks.
- Confidence values.
- Multiple-person input with single-person selection policy.

### Reconstruction service

Test:
- Coordinate conversion.
- Finite numeric values.
- Missing detections.
- Timestamp ordering.
- Temporal smoothing.
- Stable skeleton topology.

### Animation service

Test:
- Valid JSON generation.
- Correct frame count.
- Correct joint count.
- Correct bone indices.
- Correct schema version.
- Invalid data rejection.

### API

Test:
- Upload success.
- Unsupported format.
- Oversized upload.
- Unknown job.
- Processing status.
- Failed job.
- Completed result.

## 3. Frontend tests

Use Vitest and React Testing Library.

Test:
- Upload interaction.
- Job polling.
- Processing state.
- Error state.
- Animation loading.
- Timeline navigation.
- Playback start and stop.
- Playback speed.
- Frame boundary behavior.

## 4. 3D viewer validation

Manual or browser automation tests:

- Skeleton is visible.
- Joint positions match animation data.
- Bones connect correct joints.
- Camera rotation works.
- Zoom works.
- Pan works.
- Reset camera works.
- Timeline changes pose.
- Camera interaction does not modify pose coordinates.

## 5. End-to-end test

Scenario:

1. Start backend.
2. Start frontend.
3. Upload a known side-view running video.
4. Wait for processing.
5. Retrieve animation.
6. Confirm non-empty frames.
7. Start playback.
8. Seek to a specific frame.
9. Rotate camera.
10. Confirm skeleton remains visible.

## 6. Quality metrics

Track:

- Percentage of frames with detected pose.
- Percentage of valid landmarks.
- Landmark confidence distribution.
- Temporal jitter.
- Processing time per second of video.
- Memory usage.
- API error rate.

Do not equate successful rendering with accurate 3D reconstruction.

## 7. Test data

Maintain a small local dataset:

- Side-view walking.
- Side-view running.
- Side-view jumping.
- Partial occlusion.
- Low-light video.
- No-person video.

Use videos with appropriate usage rights and avoid committing personal videos to the repository.