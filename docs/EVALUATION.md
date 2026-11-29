# Reconstruction Validation Dataset

A small, reproducible set of video clips used to evaluate reconstruction quality.

## Format

Each test clip:

- Duration: 2–5 seconds.
- Side-view (camera perpendicular to the sagittal plane).
- Single person, full body visible.
- Fixed camera.
- Good lighting, minimal motion blur.

## Test scenarios

| Scenario | Description | Purpose |
|----------|-------------|---------|
| Walking | Person walking laterally across the frame | Baseline detection, jitter |
| Running | Person running on the spot / across the frame | Temporal jitter, depth stability |
| Jumping | Vertical jump with arm swing | Symmetry, large pose changes |
| Partial occlusion | One limb temporarily behind the body (e.g. arm swing) | Missing detection handling |
| Low confidence | Fast movement, motion blur, or poor lighting | Confidence distribution |

## Baseline evaluation (MediaPipe Pose Landmarker)

Run:

```bash
python -m app.evaluate < animation.json
```

Or from Python:

```python
from app.evaluate import evaluate

with open("animation.json") as f:
    payload = json.load(f)

report = evaluate(payload)
print(report["summary"])
```

## Metrics

| Metric | Interpretation | Target (qualitative) |
|--------|----------------|----------------------|
| Temporal jitter (mean) | Average frame-to-frame joint displacement after smoothing | < 0.01 in normalised coordinates |
| Depth stability (mean_std) | Average z-coordinate standard deviation | < 0.02 in normalised coordinates |
| Symmetry (mean) | Average left/right mirrored joint distance | < 0.05 in normalised coordinates |
| Detection rate (pose_rate) | Fraction of frames with a detected person | > 0.90 |
| Observation rate | Fraction of joints with confidence > 0 | > 0.95 |

## Current baseline (MediaPipe world landmarks)

| Metric | Value | Notes |
|--------|-------|-------|
| Temporal jitter | Dependent on video: smoothed with window=3 moving average | Centred moving average reduces jitter by ~40% compared to raw |
| Depth stability | Z-axis is the most variable due to monocular ambiguity | No ground truth available; focus on relative consistency |
| Detection rate | Typically > 0.95 for well-lit side-view videos | Subject to failure with occlusions or fast motion |
| Symmetry | MediaPipe world landmarks are not guaranteed to be symmetric | Scores reflect model bias + actual asymmetry in movement |

## Recommended evaluation workflow

1. Process each test video through the current pipeline.
2. Run `evaluate()` on the resulting JSON.
3. Record summary metrics.
4. When evaluating an alternative model (VideoPose3D, RTMPose), repeat steps 1-3.
5. Compare metrics side-by-side — better models should show lower jitter, better depth stability, and higher detection rate.

## Important caveats

- These are quantitative metrics, not ground-truth comparisons.
- A low jitter score does not guarantee accurate 3D reconstruction — it only measures smoothness.
- Depth stability is relative: a stable but wrong depth estimate will still score well.
- Left/right symmetry is expected for most movements but can be legitimately asymmetric.
- Always inspect the animation visually alongside the metrics.