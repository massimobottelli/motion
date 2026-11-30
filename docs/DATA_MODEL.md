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
- Optional 2-D overlay landmarks (`landmarks2d`, see §5.1).

Example:

```json
{
  "time": 0.0333,
  "joints": [
    [0.1, 1.2, 0.0, 0.98],
    [0.2, 1.1, 0.1, 0.95]
  ],
  "landmarks2d": [
    [0.35, 0.28, 0.98],
    [0.36, 0.30, 0.95]
  ]
}
```

A missing pose must be represented explicitly.

Do not silently substitute zero coordinates for undetected joints.

### 5.1 `landmarks2d` — image-space overlay coordinates

`landmarks2d` carries MediaPipe *normalised* image landmarks used to draw
the skeleton overlay on the original video preview:

- Format per joint: `[x, y, visibility]`.
- `x`: horizontal, normalised to the video width, `[0, 1]`.
- `y`: vertical, normalised to the video height, `[0, 1]`.
- Origin: top-left corner of the video frame.
- `visibility`: the same MediaPipe visibility value used for the
  corresponding 3-D joint confidence.

Coordinate convention (differs from the viewer convention — documented
explicitly per AGENTS.md):

| Field       | Viewer (`joints`)          | Overlay (`landmarks2d`) |
|-------------|----------------------------|-------------------------|
| Origin      | Subject hip (metric)       | Video frame top-left    |
| Y direction | Up                         | Down                    |
| Units       | Normalised by torso height  | Normalised image size   |
| Confidence  | Index 3                    | Index 2 (visibility)    |

Rules:

- `landmarks2d` is optional and backward compatible; older payloads
  simply omit it.
- Frames without a detection have `landmarks2d: null`.
- Interpolated `landmarks2d` carry `visibility = 0.0` and are hidden by
  the frontend overlay (same policy as 3-D joints).

## 6. Coordinate conventions

Viewer coordinates:

- X positive: right.
- Y positive: up.
- Z positive: toward viewer.

The backend must normalize all pose data before serialization.

The `landmarks2d` overlay field uses a separate image-space convention
(see §5.1). The two conventions must never be conflated.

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

