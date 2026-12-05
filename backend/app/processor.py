"""Video decoding, pose estimation, and animation serialisation.

Post-processing pipeline, tuned for cyclic motion such as running:

1. Missing-frame interpolation — plain linear interpolation between the
   nearest valid frames, with explicit ``confidence = 0.0`` markers so
   the frontend can distinguish estimates from genuine observations.
2. Stride-frequency estimation — dominant gait-cycle frequency (0.5–4 Hz)
   detected from the vertical ankle trajectories via an FFT peak search.
3. Cyclic-motion smoothing — single-frame detection spikes are removed
   (Hampel-style mask: only samples beyond 4 local MADs are corrected);
   each joint trajectory is modelled as a small Fourier
   series locked to the detected stride frequency (plus a linear trend),
   and only the slow, winsorised residual of that model is kept on top.
   Regular circular running motion survives intact and perfectly smooth;
   noise that is not locked to the gait cycle does not (ADR-015).
4. Coordinate normalisation — scale divided by the median torso height.

Also preserved: per-joint confidence from MediaPipe normalised landmarks
and source-accurate timestamps.

Overlay additions — video preview skeleton:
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

# Ankle indices — their vertical trajectory drives stride estimation.
_LEFT_ANKLE, _RIGHT_ANKLE = 27, 28

# Stride-frequency search band (running strides ≈ 0.5–4 Hz).
_STRIDE_MIN_HZ = 0.5
_STRIDE_MAX_HZ = 4.0

# Cyclic-motion smoothing configuration (ADR-015):
# - despiking: a median filter (window 5) removes single-frame spikes;
# - harmonic model: least-squares fit of _HARMONICS_KEPT harmonics of the
#   detected stride frequency plus a linear trend — the natural
#   parametric model for regular, circular running motion;
# - residual: what the model cannot explain (stride-to-stride
#   irregularities) is winsorised at _WINSORIZE_MAD robust MADs and
#   low-passed at _RESIDUAL_CUTOFF_FACTOR × stride frequency, so only the
#   slow modulation of the cycle is kept on top of the model;
# - clips without a dominant stride frequency fall back to a plain
#   zero-phase low-pass at _DEFAULT_CUTOFF_HZ;
# - cutoffs never exceed 80 % of the sampling Nyquist frequency.
_HARMONICS_KEPT = 3
_RESIDUAL_CUTOFF_FACTOR = 1.0
_WINSORIZE_MAD = 2.5
_DESPIKE_WINDOW = 5
_DEFAULT_CUTOFF_HZ = 6.0
_NYQUIST_HEADROOM = 0.8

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

    Plain linear interpolation between the nearest valid neighbouring
    frames.  Interpolated samples carry ``confidence = 0.0`` so the
    frontend can distinguish them from genuine observations
    (AI_WORKFLOW.md §10).  ``landmarks2d`` is interpolated the same way
    so the video overlay stays in sync with the 3D skeleton.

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
            alpha = (i - prev) / (nxt - prev)
            frames[i]["joints"] = _lerp_pose(
                frames[prev]["joints"], frames[nxt]["joints"], alpha
            )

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


def _lowpass_zero_phase(x: np.ndarray, fps: float, cutoff: float) -> np.ndarray:
    """Zero-phase low-pass filter along a 1-D series.

    Pipeline: linear detrend → reflection padding → smooth Butterworth
    frequency gain ``1 / (1 + (f / cutoff) ** 8)`` → inverse FFT → trim
    and re-add the trend.  Because the frequency gain is real and even,
    the filtered signal has no phase delay: a periodic (cyclic) motion is
    smoothed without being shifted in time or reshaped (ADR-015).
    """
    n = x.shape[0]
    t = np.arange(n, dtype=float)

    # Linear detrend: removes start/end offsets so the padded series does
    # not wrap around a jump at the boundary.
    tm = t.mean()
    xm = x.mean()
    denom = float(((t - tm) ** 2).sum())
    slope = float(((t - tm) * (x - xm)).sum()) / denom if denom > 0 else 0.0
    trend = xm + slope * (t - tm)
    y = x - trend

    # Reflection padding (≥ one cutoff period) limits edge ringing.
    pad = min(n - 1, max(4, int(round(fps / cutoff))))
    y = np.pad(y, pad, mode="reflect")

    spectrum = np.fft.rfft(y)
    freqs = np.fft.rfftfreq(y.shape[0], d=1.0 / fps)
    gain = 1.0 / (1.0 + (freqs / cutoff) ** 8)
    y = np.fft.irfft(spectrum * gain, n=y.shape[0])[pad:pad + n]

    return y + trend


def _median_filter(x: np.ndarray, window: int = _DESPIKE_WINDOW) -> np.ndarray:
    """Sliding-window median.

    Removes single-frame detection spikes without introducing the
    threshold-step artefacts of partial outlier blending.
    """
    n = x.shape[0]
    half = window // 2
    out = x.copy()
    for i in range(n):
        out[i] = np.median(x[max(0, i - half):i + half + 1])
    return out


def _despike(x: np.ndarray, window: int = _DESPIKE_WINDOW, k: float = 4.0) -> np.ndarray:
    """Hampel-style spike rejection.

    Only samples deviating more than ``k`` robust MADs from the local
    median are replaced by that median; every other sample passes
    through unchanged.  Unlike a plain median filter this leaves
    high-frequency *signal* content intact, so it is safe to use on the
    input of the harmonic fit.
    """
    n = x.shape[0]
    half = window // 2
    out = x.copy()
    for i in range(n):
        chunk = x[max(0, i - half):i + half + 1]
        med = np.median(chunk)
        mad = np.median(np.abs(chunk - med)) * 1.4826
        if mad > 0 and abs(x[i] - med) > k * mad:
            out[i] = med
    return out


def _stride_reference(frames: list[dict]) -> np.ndarray | None:
    """Mean vertical ankle trajectory used as the periodicity reference.

    Averaging the two ankles makes the signal invariant to MediaPipe
    left/right label swaps (common in side-view footage), and the median
    filter removes single-frame spikes that would otherwise swamp the
    spectrum.  Gaps are filled linearly so the series is uniform.
    """
    n = len(frames)
    ys = np.full((2, n), np.nan)
    for t, frame in enumerate(frames):
        joints = frame.get("joints")
        if joints is None:
            continue
        for k, idx in enumerate((_LEFT_ANKLE, _RIGHT_ANKLE)):
            if idx < len(joints) and len(joints[idx]) >= 3:
                ys[k, t] = joints[idx][1]
    counts = (~np.isnan(ys)).sum(axis=0)
    if not (counts > 0).any():
        return None
    y = np.full(n, np.nan)
    observed = counts > 0
    y[observed] = np.nansum(ys, axis=0)[observed] / counts[observed]

    valid = ~np.isnan(y)
    if valid.sum() < 16:
        return None
    if valid.sum() < n:
        t_idx = np.arange(n)
        y = np.interp(t_idx, t_idx[valid], y[valid])
    return _median_filter(y)


def _estimate_stride_frequency(frames: list[dict], fps: float) -> float | None:
    """Estimate the dominant stride (gait-cycle) frequency in Hz.

    FFT peak search on the ankle reference signal in the 0.5-4 Hz band.
    Returns ``None`` when no dominant periodicity is found (too few
    cycles, non-cyclic motion, or missing ankle data); the caller then
    falls back to the default low-pass cutoff.
    """
    n = len(frames)
    if fps <= 0 or n < 16:
        return None
    y = _stride_reference(frames)
    if y is None:
        return None

    spectrum = np.abs(np.fft.rfft(y - y.mean()))
    freqs = np.fft.rfftfreq(n, d=1.0 / fps)
    band = (freqs >= _STRIDE_MIN_HZ) & (freqs <= _STRIDE_MAX_HZ)
    if not band.any():
        return None
    band_amp = spectrum[band]
    peak_amp = float(band_amp.max())
    # Require a clearly dominant peak (running is strongly periodic);
    # flat spectra indicate non-cyclic motion or pure noise.
    if peak_amp <= 0.0 or peak_amp < 4.0 * float(band_amp.mean()):
        return None

    peak_hz = float(freqs[band][int(np.argmax(band_amp))])
    # Require at least two full cycles in the clip for a reliable estimate.
    if (n / fps) * peak_hz < 2.0:
        return None
    return peak_hz


def _harmonic_design(f: float, t: np.ndarray, harmonics: int) -> np.ndarray:
    """Design matrix of the cyclic-motion model (ADR-015).

    Columns: a constant, a linear trend, and ``harmonics`` cos/sin
    pairs at integer multiples of the stride frequency — the natural
    parametric model for regular, circular motion such as running legs.
    """
    cols = [np.ones_like(t), t]
    for k in range(1, harmonics + 1):
        cols.append(np.cos(2 * np.pi * k * f * t))
        cols.append(np.sin(2 * np.pi * k * f * t))
    return np.column_stack(cols)


def _refine_stride_frequency(
    frames: list[dict], fps: float, stride_hz: float
) -> float:
    """Refine the stride estimate by minimising the harmonic-fit residual.

    The FFT bin resolution (``fps / n``) is coarse; a frequency error of
    half a bin would progressively de-phase the harmonic model over a
    few seconds.  A cheap 1-D scan around the initial estimate
    (±15 %, 61 steps) pins the frequency to well below the bin width.
    """
    y = _stride_reference(frames)
    if y is None:
        return stride_hz
    t = np.arange(y.shape[0]) / fps
    best_f, best_score = stride_hz, np.inf
    for f in np.linspace(stride_hz * 0.85, stride_hz * 1.15, 61):
        design = _harmonic_design(float(f), t, _HARMONICS_KEPT)
        coef = np.linalg.lstsq(design, y, rcond=None)[0]
        score = float(np.median(np.abs(y - design @ coef)))
        if score < best_score:
            best_f, best_score = float(f), score
    return best_f


def _smooth_cyclic(
    frames: list[dict], fps: float, stride_hz: float | None
) -> list[dict]:
    """Smooth all joint trajectories with a cyclic-motion model (ADR-015).

    When a stride frequency is available (regular, repetitive movement
    such as running), each trajectory is decomposed as:

    1. a harmonic model — ``_HARMONICS_KEPT`` harmonics of the stride
       frequency plus a linear trend, fitted by least squares on despiked
       data so that single-frame spikes cannot skew the coefficients.
       This is the natural parametric form of a regular circular gait and
       passes through unchanged (and perfectly smooth);
    2. a residual — everything the model cannot explain, measured on
       the raw series so that real spikes show up as outliers and are
       clipped by the winsoriser.  Only the slow part of the residual
       (stride-to-stride irregularities) is kept, via a zero-phase
       low-pass at ``_RESIDUAL_CUTOFF_FACTOR`` × stride frequency.

    Noise that is not locked to the gait cycle — single-frame spikes,
    monocular jitter, in-band detection noise — cancels out of (1)
    and is removed from (2).

    Without a detected stride frequency the function falls back to a
    plain zero-phase low-pass at ``_DEFAULT_CUTOFF_HZ``.

    Frames with ``joints is None`` are left untouched.  Confidence
    values are never modified.
    """
    n = len(frames)
    if n < 8 or fps <= 0:
        return frames

    design = None
    if stride_hz is not None and stride_hz > 0:
        f0 = _refine_stride_frequency(frames, fps, stride_hz)
        cutoff = _RESIDUAL_CUTOFF_FACTOR * f0
        t = np.arange(n) / fps
        design = _harmonic_design(f0, t, _HARMONICS_KEPT)
    else:
        cutoff = _DEFAULT_CUTOFF_HZ
    cutoff = float(min(cutoff, _NYQUIST_HEADROOM * fps / 2.0))
    if cutoff <= 0:
        return frames

    num_joints = 0
    for frame in frames:
        joints = frame.get("joints")
        if joints:
            num_joints = max(num_joints, len(joints))
    if num_joints == 0:
        return frames

    # Collect per-joint coordinate series (NaN where a joint is missing).
    pos = np.full((num_joints, n, 3), np.nan)
    for t_i, frame in enumerate(frames):
        joints = frame.get("joints")
        if joints is None:
            continue
        for j_idx, joint in enumerate(joints):
            if j_idx < num_joints and len(joint) >= 3:
                pos[j_idx, t_i, :] = joint[:3]

    t_idx = np.arange(n)
    for j_idx in range(num_joints):
        for c in range(3):
            x = pos[j_idx, :, c]
            valid = ~np.isnan(x)
            if valid.sum() < 8:
                continue  # too few observations to filter meaningfully
            if valid.sum() < n:
                x = np.interp(t_idx, t_idx[valid], x[valid])
            if design is not None:
                coef = np.linalg.lstsq(design, _despike(x), rcond=None)[0]
                base = design @ coef
                resid = x - base
                mad = np.median(np.abs(resid - np.median(resid))) * 1.4826
                limit = _WINSORIZE_MAD * mad
                resid = np.clip(resid, -limit, limit)
                sd = base + _lowpass_zero_phase(resid, fps, cutoff)
            else:
                sd = _lowpass_zero_phase(x, fps, cutoff)
            pos[j_idx, :, c] = sd

    # Write results back; frames without joints are skipped and their
    # ``joints`` value stays ``None``.
    for t_i, frame in enumerate(frames):
        joints = frame.get("joints")
        if joints is None:
            continue
        for j_idx, joint in enumerate(joints):
            if j_idx < num_joints and len(joint) >= 3:
                v = pos[j_idx, t_i]
                if not np.isnan(v).any():
                    joint[0] = float(v[0])
                    joint[1] = float(v[1])
                    joint[2] = float(v[2])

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
    # 1. Fill missing frames (linear interpolation, confidence=0 markers).
    # 2. Estimate the gait-cycle frequency from the ankle trajectories.
    # 3. Cyclic-motion smoothing: stride-locked harmonic model + winsorised
    #    low-passed residual, plain low-pass fallback without a stride (ADR-015).
    # 4. Normalise the coordinate scale by the median torso height.
    frames = _interpolate_missing_frames(frames)
    stride_hz = _estimate_stride_frequency(frames, output_fps)
    frames = _smooth_cyclic(frames, output_fps, stride_hz)
    frames = _normalise_pose(frames)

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
