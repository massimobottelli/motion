# DATA_MODEL.md

# 3D Animation Data Model

## 1. Purpose

Define the canonical representation of a human skeletal animation.

The backend generates this structure.

The frontend consumes it without having to understand the internal pose estimation model.

## 2. Animation structure

Conceptual schema:

```json
{
  "schemaVersion": "1.0",
  "fps": 30,
  "sourceFps": 30,
  "frameCount": 300,
  "duration": 9.97,
  "coordinateSystem": "x-right,y-up,z-depth",
  "jointNames": [],
  "bones": [],
  "frames": []
}
```

## 3. Joint definitions

The initial model uses 33 MediaPipe landmarks.

Each joint is identified by:
- Stable index.
- Stable name.
- X coordinate.
- Y coordinate.
- Z coordinate.
- Visibility/confidence where available.

Example:

```json
{
  "name": "left_knee",
  "position": [0.12, 0.45, 0.03],
  "confidence": 0.98
}
```

The production format may use compact numeric arrays instead of objects.

## 4. Bone definitions

Bones connect two joint indices.

Example:

```json
{
  "bones": [
    [11, 13],
    [13, 15],
    [23, 25],
    [25, 27]
  ]
}
```

The topology must remain consistent across frames.

## 5. Frame definitions

Every frame contains:

- Timestamp.
- Joint coordinates.
- Confidence values.
- Detection state.

Example:

```json
{
  "time": 0.0333,
  "joints": [
    [0.1, 1.2, 0.0, 0.98],
    [0.2, 1.1, 0.1, 0.95]
  ]
}
```

A missing pose must be represented explicitly.

Do not silently substitute zero coordinates for undetected joints.

## 6. Coordinate conventions

Viewer coordinates:

- X positive: right.
- Y positive: up.
- Z positive: toward viewer.

The backend must normalize all pose data before serialization.

## 7. Temporal conventions

- Frame timestamps are measured in seconds.
- Timestamps must be monotonically increasing.
- FPS describes the output sampling rate.
- Original source FPS must be preserved separately.
- Frame index starts at zero.

The frontend should use timestamps for playback scheduling and frame indices for exact manual navigation.

## 8. Confidence handling

Confidence must remain accessible to the frontend.

Potential rendering behavior:
- High confidence: normal joint rendering.
- Medium confidence: reduced opacity.
- Low confidence: warning or hidden joint.
- Missing detection: explicit gap or documented interpolation.

Never fabricate a high-confidence observation.

## 9. Future extensions

Potential future fields:

- Camera metadata.
- Body scale.
- Root translation.
- Global orientation.
- Joint angles.
- Per-joint uncertainty.
- Original video timestamps.
- Model version.
- Processing configuration.

These fields must not be assumed to exist in version 1.0.