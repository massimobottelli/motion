from __future__ import annotations

import json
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
                    if detection.pose_world_landmarks:
                        pose = detection.pose_world_landmarks[0]
                        # MediaPipe world landmarks are expressed in meters around the
                        # hip midpoint. Convert to viewer coordinates (x, up, depth).
                        joints = []
                        for landmark in pose:
                            joints.append([
                                float(landmark.x),
                                float(-landmark.y),
                                float(-landmark.z),
                                float(getattr(landmark, "visibility", 1.0)),
                            ])

                    frames.append({
                        "time": sampled_index / output_fps,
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
