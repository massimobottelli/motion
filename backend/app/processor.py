"""Video decoding, pose estimation, and animation serialisation.

Phase 2 additions (animation quality):
- Temporal smoothing via centred moving average.
- Missing-frame interpolation with explicit confidence=0 markers.
- Real per-joint confidence from MediaPipe normalised landmarks.
- Coordinate normalisation using median torso height.
- Source-accurate timestamps.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Callable

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

# MediaPipe Pose landmark indices (33-point topology).
BONES = [
    [0, 1], [1, 2], [2, 3], [3, 7], [0, 4], [4, 5], [5, 6], [6, 8],
    [9, 10], [11, 12], [11, 13], [13, 15], [15, 17], [15, 19], [15, 21],
    [17, 19], [12, 14], [14, 16], [16, 18], [16, 20], [16, 22], [18, 20],
    [11, 23], [12, 24], [23, 24], [23, 25], [25, 27], [27, 29], [29, 31],
    [27, 31], [24, 26], [26, 28], [28, 30], [30, 32], [28, 32]
]

JOINT_NAMES = [
    "nose", "left_eye_inner", "left_eye", "left_eye_outer", "right_eye_inner",
    "right_eye", "right_eye_outer", "left_ear", "right_ear", "mouth_left",
    "mouth_right", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_pinky", "right_pinky", "left_index",
    "right_index", "left_thumb", "right_thumb", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle", "left_heel",
    "right_heel", "left_foot_index", "right_foot_index"
]

# Joint indices used during normalisation.
_LEFT_SHOULDER, _RIGHT_SHOULDER = 11, 12
_LEFT_HIP, _RIGHT_HIP = 23, 24

# ── Post-processing helpers ─────────────────────────────────────────────────


def _extract_confidence(
    detection: vision.PoseLandmarkerResult,
) -> list[float] | None:
    """Extract per-joint visibility from the *normalised* landmarks.

    MediaPipe world landmarks (``pose_world_landmarks``) do not carry per-joint
    visibility; the normalised image landmarks (``pose_landmarks``) do.  We
    pair them 1:1 so each 3D coordinate gets a real confidence value.
    """
    if not detection.pose_landmarks or not detection.pose_world_landmarks:
        return None
    return [float(landmark.visibility) for landmark in detection.pose_landmarks[0]]


def _interpolate_missing_frames(frames: list[dict]) -> list[dict]:
    """Linearly interpolate joints for frames where no person was detected.

    Interpolated joints receive ``confidence = 0.0`` so the frontend can
    distinguish them from genuine observations (AI_WORKFLOW.md §10).
    Frames that already have valid joints are left untouched.
    """
    n = len(frames)
    valid_idx = [i for i, f in enumerate(frames) if f["joints"] is not None]
    if not valid_idx or len(valid_idx) == n:
        return frames

    if len(valid_idx) == 1:
        ref = frames[valid_idx[0]]["joints"]
        for i in range(n):
            if frames[i]["joints"] is None:
                frames[i]["joints"] = [list(j) for j in ref]
                for joint in frames[i]["joints"]:
                    joint[3] = 0.0
        return frames

    for i in range(n):
        if frames[i]["joints"] is not None:
            continue

        prev = max((j for j in valid_idx if j < i), default=None)
        nxt = min((j for j in valid_idx if j > i), default=None)

        if prev is None:
            ref = frames[nxt]["joints"]
            frames[i]["joints"] = [list(j) for j in ref]
            for joint in frames[i]["joints"]:
                joint[3] = 0.0
        elif nxt is None:
            ref = frames[prev]["joints"]
            frames[i]["joints"] = [list(j) for j in ref]
            for joint in frames[i]["joints"]:
                joint[3] = 0.0
        else:
            pj = frames[prev]["joints"]
            nj = frames[nxt]["joints"]
            alpha = (i - prev) / (nxt - prev)
            interp = []
            for a, b in zip(pj, nj):
                interp.append([
                    a[0] + alpha * (b[0] - a[0]),
                    a[1] + alpha * (b[1] - a[1]),
                    a[2] + alpha * (b[2] - a[2]),
                    0.0,
                ])
            frames[i]["joints"] = interp

    return frames


def _smooth_joints_1d(frames: list[dict], window: int = 3) -> list[dict]:
    """Apply a centred moving average to each joint's x, y, z across frames.

    Invalid frames (``joints is None``) are skipped.  At least *window*
    frames are required for the filter to take effect.
    """
    n = len(frames)
    if n < window or window < 3:
        return frames

    num_joints = len(frames[0]["joints"]) if frames[0].get("joints") else 0
    if num_joints == 0:
        return frames

    half = window // 2
    xs = np.full((num_joints, n), np.nan)
    ys = np.full((num_joints, n), np.nan)
    zs = np.full((num_joints, n), np.nan)

    for t, frame in enumerate(frames):
        if frame["joints"] is None:
            continue
        for j_idx, j in enumerate(frame["joints"]):
            if j_idx < num_joints:
                xs[j_idx, t] = j[0]
                ys[j_idx, t] = j[1]
                zs[j_idx, t] = j[2]

    for j_idx in range(num_joints):
        for t in range(n):
            if np.isnan(xs[j_idx, t]):
                continue
            start = max(0, t - half)
            end = min(n, t + half + 1)
            valid = [i for i in range(start, end) if not np.isnan(xs[j_idx, i])]
            if len(valid) < 2:
                continue
            frames[t]["joints"][j_idx][0] = float(np.nanmean(xs[j_idx, start:end]))
            frames[t]["joints"][j_idx][1] = float(np.nanmean(ys[j_idx, start:end]))
            frames[t]["joints"][j_idx][2] = float(np.nanmean(zs[j_idx, start:end]))

    return frames


def _normalise_pose(frames: list[dict]) -> list[dict]:
    """Normalise coordinate scale using the median torso height.

    The torso height is defined as the 3D distance between the mid-hip and
    mid-shoulder points.  All joint coordinates are divided by this value so
    that skeletons from different subjects or camera distances appear at a
    consistent size in the 3D viewport (ADR-009).
    """
    torso_heights = []
    for frame in frames:
        joints = frame.get("joints")
        if joints is None:
            continue
        lh, rh = joints[_LEFT_HIP], joints[_RIGHT_HIP]
        if lh is None or rh is None:
            continue
        hip_mid = [(lh[0] + rh[0]) / 2, (lh[1] + rh[1]) / 2, (lh[2] + rh[2]) / 2]
        ls, rs = joints[_LEFT_SHOULDER], joints[_RIGHT_SHOULDER]
        if ls is None or rs is None:
            continue
        shoulder_mid = [
            (ls[0] + rs[0]) / 2,
            (ls[1] + rs[1]) / 2,
            (ls[2] + rs[2]) / 2,
        ]
        d = math.dist(hip_mid, shoulder_mid)
        if d > 0.001:
            torso_heights.append(d)

    if not torso_heights:
        return frames

    scale = sorted(torso_heights)[len(torso_heights) // 2]

    for frame in frames:
        if frame["joints"] is None:
            continue
        for joint in frame["joints"]:
            if len(joint) >= 3:
                joint[0] /= scale
                joint[1] /= scale
                joint[2] /= scale

    return frames

def process_video(
    video_path: Path,
    model_path: Path,
    output_path: Path,
    progress_callback: Callable[[int, str], None],
    target_fps: float = 30.0,
):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError("Impossibile aprire il video.")

    source_fps = cap.get(cv2.CAP_PROP_FPS) or target_fps
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = frame_count / source_fps if source_fps > 0 else 0
    sample_every = max(1, round(source_fps / target_fps))
    output_fps = source_fps / sample_every

    options = vision.PoseLandmarkerOptions(
        base_options=python.BaseOptions(model_asset_path=str(model_path)),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.5,
        min_pose_presence_confidence=0.5,
        min_tracking_confidence=0.5,
        output_segmentation_masks=False,
    )

    frames = []
    frame_index = 0
    sampled_index = 0

    try:
        with vision.PoseLandmarker.create_from_options(options) as landmarker:
            while True:
                ok, bgr = cap.read()
                if not ok:
                    break

                if frame_index % sample_every == 0:
                    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    timestamp_ms = int((sampled_index / output_fps) * 1000)
                    detection = landmarker.detect_for_video(mp_image, timestamp_ms)

                    joints = None
                    confidences = _extract_confidence(detection)
                    if detection.pose_world_landmarks and confidences is not None:
                        world_pose = detection.pose_world_landmarks[0]
                        joints = []
                        for wlm, conf in zip(world_pose, confidences):
                            # Viewer coordinate convention (ADR-009):
                            #   x → right, y → up (invert), z → depth (invert)
                            joints.append([
                                float(wlm.x),
                                float(-wlm.y),
                                float(-wlm.z),
                                conf,
                            ])

                    # Original source timestamp.
                    frames.append({
                        "time": frame_index / source_fps,
                        "joints": joints,
                    })
                    sampled_index += 1

                frame_index += 1
                if frame_count and frame_index % max(1, frame_count // 20) == 0:
                    progress = min(95, int(frame_index / frame_count * 95))
                    progress_callback(progress, f"Analisi frame {frame_index}/{frame_count}")
    finally:
        cap.release()

    if not frames:
        raise RuntimeError("Nessuna posa rilevata nel video. Verifica che la persona sia visibile.")

    # ── Post-processing pipeline ──────────────────────────────────────────
    frames = _interpolate_missing_frames(frames)   # tasks 2, 6
    frames = _smooth_joints_1d(frames, window=3)   # task 1
    frames = _normalise_pose(frames)                # tasks 4, 5

    payload = {
        "fps": float(output_fps),
        "sourceFps": float(source_fps),
        "frameCount": len(frames),
        "duration": frames[-1]["time"] if frames else duration,
        "jointNames": JOINT_NAMES,
        "bones": BONES,
        "coordinateSystem": "x-right,y-up,z-depth",
        "frames": frames,
    }
    output_path.write_text(json.dumps(payload, separators=(",", ":")))
    progress_callback(100, "Risultato pronto")
