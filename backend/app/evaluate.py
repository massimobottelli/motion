"""Reconstruction quality evaluation.

Provides quantitative metrics for the current MediaPipe-based pipeline:
- Temporal jitter: frame-to-frame coordinate displacement (lower is smoother).
- Depth stability: variance of the z-coordinate across frames (lower is more stable).
- Left/right symmetry: 3D distance between mirrored body-side joint pairs.
- Detection rate: percentage of frames with a valid (non-null) pose.
"""

from __future__ import annotations

import math
from typing import Any

SYMMETRIC_PAIRS = [
    (1, 4, 'eye_inner'), (2, 5, 'eye'), (3, 6, 'eye_outer'),
    (7, 8, 'ear'), (9, 10, 'mouth'), (11, 12, 'shoulder'),
    (13, 14, 'elbow'), (15, 16, 'wrist'), (17, 18, 'pinky'),
    (19, 20, 'index'), (21, 22, 'thumb'), (23, 24, 'hip'),
    (25, 26, 'knee'), (27, 28, 'ankle'), (29, 30, 'heel'),
    (31, 32, 'foot_index'),
]
def measure_temporal_jitter(frames: list[dict]) -> dict[str, Any]:
    """Average per-joint frame-to-frame position displacement."""
    displacements: dict[int, list[float]] = {}
    prev_joints = None
    for frame in frames:
        joints = frame.get("joints")
        if joints is None:
            prev_joints = None; continue
        if prev_joints is not None:
            for idx, (a, b) in enumerate(zip(prev_joints, joints)):
                if len(a) < 3 or len(b) < 3: continue
                d = math.dist(a[:3], b[:3])
                displacements.setdefault(idx, []).append(d)
        prev_joints = joints
    if not displacements:
        return {"mean": float("nan"), "max": float("nan"), "per_joint": {}}
    all_vals = [v for vals in displacements.values() for v in vals]
    return {"mean": sum(all_vals) / len(all_vals), "max": max(all_vals),
            "per_joint": {str(idx): {"mean": sum(v) / len(v), "max": max(v)}
                          for idx, v in displacements.items()}}


def measure_depth_stability(frames: list[dict]) -> dict[str, Any]:
    """Std dev of z-coordinate per joint (excl. interpolated, confidence=0)."""
    z_samples: dict[int, list[float]] = {}
    for frame in frames:
        joints = frame.get("joints")
        if joints is None: continue
        for idx, j in enumerate(joints):
            if len(j) >= 4 and j[3] > 0:
                z_samples.setdefault(idx, []).append(j[2])
    if not z_samples:
        return {"mean_std": float("nan"), "per_joint": {}}
    stds, per_joint = [], {}
    for idx, vals in z_samples.items():
        if len(vals) < 2: continue
        mu = sum(vals) / len(vals)
        var = sum((v - mu) ** 2 for v in vals) / (len(vals) - 1)
        std = math.sqrt(var); stds.append(std)
        per_joint[str(idx)] = {"std": std, "samples": len(vals)}
    return {"mean_std": sum(stds) / len(stds) if stds else float("nan"),
            "per_joint": per_joint}


def measure_symmetry(frames: list[dict]) -> dict[str, Any]:
    """Average 3D distance between left/right symmetric joint pairs."""
    scores: dict[str, list[float]] = {}
    for frame in frames:
        joints = frame.get("joints")
        if joints is None: continue
        for li, ri, name in SYMMETRIC_PAIRS:
            lj = joints[li] if li < len(joints) else None
            rj = joints[ri] if ri < len(joints) else None
            if lj is None or rj is None or len(lj) < 4 or len(rj) < 4: continue
            if lj[3] > 0 and rj[3] > 0:
                scores.setdefault(name, []).append(math.dist(lj[:3], rj[:3]))
    if not scores: return {"mean": float("nan"), "per_pair": {}}
    all_vals = [v for vals in scores.values() for v in vals]
    return {"mean": sum(all_vals) / len(all_vals) if all_vals else float("nan"),
            "per_pair": {k: sum(v) / len(v) for k, v in scores.items()}}


def measure_detection_rate(frames: list[dict]) -> dict[str, Any]:
    """Fraction of frames with valid pose and joints with confidence > 0."""
    n = len(frames)
    if n == 0: return {"pose_rate": float("nan"), "observation_rate": float("nan")}
    detected = sum(1 for f in frames if f.get("joints") is not None)
    total, observed = 0, 0
    for f in frames:
        joints = f.get("joints")
        if joints is None: continue
        for j in joints:
            total += 1
            if len(j) >= 4 and j[3] > 0: observed += 1
    obs_rate = observed / total if total > 0 else float("nan")
    return {"pose_rate": detected / n, "observation_rate": obs_rate}


def evaluate(payload: dict) -> dict[str, Any]:
    """Run all quality metrics on an animation payload."""
    frames = payload.get("frames", [])
    jitter = measure_temporal_jitter(frames)
    depth = measure_depth_stability(frames)
    symmetry = measure_symmetry(frames)
    detections = measure_detection_rate(frames)
    return {
        "metadata": {"frame_count": payload.get("frameCount", len(frames)),
                     "fps": payload.get("fps")},
        "temporal_jitter": jitter, "depth_stability": depth,
        "symmetry": symmetry, "detection_rate": detections,
        "summary": {"jitter_mean": jitter.get("mean"),
                    "depth_stability_mean_std": depth.get("mean_std"),
                    "symmetry_mean": symmetry.get("mean"),
                    "detection_rate": detections.get("pose_rate"),
                    "observation_rate": detections.get("observation_rate")},
    }
