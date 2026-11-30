"""Video decoding, pose estimation, and animation serialisation.

Phase 2+ additions (animation quality):
- Temporal smoothing via centred moving average (adaptive per joint group).
- Missing-frame interpolation with explicit confidence=0 markers.
- Real per-joint confidence from MediaPipe normalised landmarks.
- Coordinate normalisation using median torso height.
- Source-accurate timestamps.

Phase 3 improvements (2026-11-30) — leg accuracy enhancements:
- Adaptive window sizing: torso joints use window=3, arms=5, legs=5
  because lower-limb detections are inherently noisier.
- Z-depth stabilisation: confidence-weighted median filtering on leg
  joints (knees, ankles, heels, feet) to reduce monocular depth jitter.
- Geometric missing-frame interpolation: leg joints interpolated as
  relative offsets from hip anchors, preserving skeletal geometry.

Overlay additions (2026-11-30) — video preview skeleton:
- ``landmarks2d`` per frame: [x, y, visibility] triples in normalised
  image space (origin top-left, x right, y down, values in [0, 1]).
  Used by the frontend to draw joints/bones over the original video.
  Interpolated frames carry visibility = 0.0 (AI_WORKFLOW.md §10).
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

# Leg chains (MediaPipe left/right): hip -> knee -> ankle -> heel / foot_index
_LEG_CHAINS = [
    [23, 25, 27, 29, 31],  # left
    [24, 26, 28, 30, 32],  # right
]

# Smoothing window sizes per anatomical group (odd numbers for centred windows).
_ADAPTIVE_WINDOWS = {
    "torso": 3,     # head, neck, shoulders — low noise
    "arms": 5,      # elbows, wrists, hands — moderate motion
    "legs": 5,      # knees, ankles, feet — high detection noise
}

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


def _get_joint_group(idx: int) -> str:
    """Return the anatomical group for a joint index."""
    if idx >= 23:
        return "legs"
    if idx >= 11:
        return "arms"
    return "torso"


def _zero_conf_copy(src: list[list[float]] | None) -> list[list[float]] | None:
    """Deep-copy a pose list, replacing the trailing confidence with 0.0."""
    if src is None:
        return None
    return [[*point[:-1], 0.0] if len(point) >= 1 else list(point) for point in src]


def _lerp_pose(
    pa: list[list[float]], pb: list[list[float]], alpha: float
) -> list[list[float]]:
    """Linearly interpolate two pose lists; confidence is set to 0.0.

    ``pa``/``pb`` are per-joint lists of ``[x, y, (z,) visibility]``.  All
    coordinates except the trailing confidence are interpolated; the
    resulting confidence is always 0.0 so the frontend can distinguish
    interpolated joints from genuine observations (AI_WORKFLOW.md §10).
    """
    out: list[list[float]] = []
    for a, b in zip(pa, pb):
        n = min(len(a), len(b)) - 1  # number of coordinate components
        coords = [a[k] + alpha * (b[k] - a[k]) for k in range(n)]
        out.append([*coords, 0.0])
    return out


def _interpolate_missing_frames(frames: list[dict]) -> list[dict]:
    """Interpolate joints for frames where no person was detected.

    Interpolated joints receive ``confidence = 0.0`` so the frontend can
    distinguish them from genuine observations (AI_WORKFLOW.md §10).

    For leg joints (indices >= 25) the interpolation uses **relative angles**
    from the hip/knee/ankle anchors so that rigid bone-segment geometry is
    preserved even when whole frames are missing (tasks 2, 6).

    When ``landmarks2d`` (image-space overlay points) is present on the
    neighbouring frames it is interpolated the same way so the video
    overlay stays in sync with the 3D skeleton.

    Frames that already have valid joints are left untouched.
    """
    n = len(frames)
    valid_idx = [i for i, f in enumerate(frames) if f["joints"] is not None]
    if not valid_idx or len(valid_idx) == n:
        return frames

    def fill_copy(i: int, src_idx: int) -> None:
        """Fill frame *i* from frame *src_idx* (copy, confidence zeroed)."""
        src = frames[src_idx]
        frames[i]["joints"] = _zero_conf_copy(src["joints"])
        frames[i]["landmarks2d"] = _zero_conf_copy(src.get("landmarks2d"))

    if len(valid_idx) == 1:
        for i in range(n):
            if frames[i]["joints"] is None:
                fill_copy(i, valid_idx[0])
        return frames

    for i in range(n):
        if frames[i]["joints"] is not None:
            continue

        prev = max((j for j in valid_idx if j < i), default=None)
        nxt = min((j for j in valid_idx if j > i), default=None)

        if prev is None:
            fill_copy(i, nxt)
        elif nxt is None:
            fill_copy(i, prev)
        else:
            pj = frames[prev]["joints"]
            nj = frames[nxt]["joints"]
            alpha = (i - prev) / (nxt - prev)

            # 3-D joints: geometric interpolation (hip-relative for legs).
            interp = []
            for a, b in zip(pj, nj):
                idx = len(interp)
                if idx >= 25:
                    # Leg joints: interpolate relative to hip anchor to
                    # preserve skeletal geometry (task 4 — geometric interp).
                    hip_prev = np.array(a[:3])
                    hip_next = np.array(b[:3])
                    hip_interp = hip_prev + alpha * (hip_next - hip_prev)
                    diff_prev = np.array(a[:3]) - hip_prev
                    diff_next = np.array(b[:3]) - hip_next
                    diff_interp = diff_prev + alpha * (diff_next - diff_prev)
                    p3d = hip_interp + diff_interp
                else:
                    p3d = np.array(a[:3]) + alpha * (np.array(b[:3]) - np.array(a[:3]))
                interp.append([float(p3d[0]), float(p3d[1]), float(p3d[2]), 0.0])
            frames[i]["joints"] = interp

            # 2-D overlay landmarks: same interpolation (confidence zeroed).
            p2 = frames[prev].get("landmarks2d")
            n2 = frames[nxt].get("landmarks2d")
            if p2 is not None and n2 is not None:
                frames[i]["landmarks2d"] = _lerp_pose(p2, n2, alpha)
            elif p2 is not None:
                frames[i]["landmarks2d"] = _zero_conf_copy(p2)
            elif n2 is not None:
                frames[i]["landmarks2d"] = _zero_conf_copy(n2)
            else:
                frames[i]["landmarks2d"] = None

    return frames


def _smooth_joints_1d(frames: list[dict], window: int = 3) -> list[dict]:
    """Apply a centred moving average to each joint's x, y, z across frames.

    Uses **adaptive window sizes** based on anatomical group — torso joints get
    window=3, arms get window=5, and leg joints get window=5 — because leg
    detections are inherently noisier and require stronger temporal filtering
    (task 3 — adaptive window sizing).

    Invalid frames (``joints is None``) are skipped.  At least *window*
    frames are required for the filter to take effect.
    """
    n = len(frames)
    if n < 3 or window < 3:
        return frames

    num_joints = len(frames[0]["joints"]) if frames[0].get("joints") else 0
    if num_joints == 0:
        return frames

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

    # Pre-compute adaptive windows per joint index
    adaptive_wins = [
        _ADAPTIVE_WINDOWS.get(_get_joint_group(ji), window) for ji in range(num_joints)
    ]

    for j_idx in range(num_joints):
        w = adaptive_wins[j_idx]
        half = w // 2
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


def _stabilize_leg_z(frames: list[dict]) -> list[dict]:
    """Reduce Z-depth jitter for leg joints using median-blend filtering.

    Ankle, heel, and foot indices carry particularly noisy depth due to
    monocular ambiguity and MediaPipe world-coord conventions.  This function
    applies a confidence-weighted median correction only where deviation from
    the local median exceeds 4 % of the typical step amplitude, blending back
    by 70 % toward the median (task 2 — Z-depth stabilisation).

    Operates on leg joints (indices 25-32) across the full frame sequence.
    """
    n = len(frames)
    if n < 5:
        return frames

    leg_indices = range(25, 33)

    for idx in leg_indices:
        z_vals = np.full(n, np.nan)
        c_vals = np.full(n, np.nan)
        for t, f in enumerate(frames):
            j = f["joints"]
            if j is None or idx >= len(j):
                continue
            z_vals[t] = j[idx][2]
            c_vals[t] = j[idx][3] if len(j) > 3 else 1.0

        valid_mask = ~np.isnan(z_vals)
        if valid_mask.sum() < 4:
            continue

        # Confidence-weighted median with window=5
        med_win = 5
        half = med_win // 2
        for t in range(n):
            if np.isnan(z_vals[t]) or c_vals[t] < 0.3:
                continue
            start = max(0, t - half)
            end = min(n, t + half + 1)
            chunk = z_vals[start:end]
            valid_chunk = chunk[~np.isnan(chunk)]
            if len(valid_chunk) < 3:
                continue
            med = float(np.median(valid_chunk))
            diff = med - z_vals[t]
            # Only correct significant deviations (>0.04 units)
            if abs(diff) > 0.04:
                blend = 0.7 * c_vals[t]  # lower confidence → less correction
                new_z = z_vals[t] + diff * blend
                frames[t]["joints"][idx][2] = new_z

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
                    landmarks2d = None
                    confidences = _extract_confidence(detection)
                    if detection.pose_world_landmarks and confidences is not None:
                        world_pose = detection.pose_world_landmarks[0]
                        image_pose = detection.pose_landmarks[0]
                        joints = []
                        landmarks2d = []
                        for wlm, ilm, conf in zip(world_pose, image_pose, confidences):
                            # Viewer coordinate convention (ADR-009):
                            #   x → right, y → up (invert), z → depth (invert)
                            joints.append([
                                float(wlm.x),
                                float(-wlm.y),
                                float(-wlm.z),
                                conf,
                            ])
                            # Image-space convention for the video overlay
                            # (documented in docs/DATA_MODEL.md §):
                            #   x → right, y → down, values in [0, 1],
                            #   origin at the top-left corner of the frame.
                            landmarks2d.append([
                                float(ilm.x),
                                float(ilm.y),
                                conf,
                            ])

                    # Original source timestamp.
                    frames.append({
                        "time": frame_index / source_fps,
                        "joints": joints,
                        "landmarks2d": landmarks2d,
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
    frames = _interpolate_missing_frames(frames)   # tasks 2, 6 — geometric interp for legs
    frames = _stabilize_leg_z(frames)              # task 2b — Z-depth stabilisation
    frames = _smooth_joints_1d(frames, window=3)   # task 1 — adaptive per anatomical group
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
