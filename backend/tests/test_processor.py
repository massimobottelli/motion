"""Processor unit tests.

Tests cover:
- BONES / JOINT_NAMES consistency (indices within bounds).
- Animation payload structure validation.
- Schema validation of the animation response.
- Post-processing pipeline: interpolation, smoothing, normalisation.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from app.processor import (
    BONES,
    JOINT_NAMES,
    _estimate_stride_frequency,
    _interpolate_missing_frames,
    _normalise_pose,
    _smooth_cyclic,
)
from app.schemas import AnimationResponse


class TestBonesTopology:
    """Verify that the static bone/joint definitions are self-consistent."""

    NUM_JOINTS = 33

    def test_has_expected_number_of_joints(self):
        assert len(JOINT_NAMES) == self.NUM_JOINTS

    def test_all_bone_indices_are_within_bounds(self):
        for a, b in BONES:
            assert 0 <= a < self.NUM_JOINTS, f"Bone index {a} out of range"
            assert 0 <= b < self.NUM_JOINTS, f"Bone index {b} out of range"

    def test_no_duplicate_bones(self):
        unique = {tuple(sorted(pair)) for pair in BONES}
        assert len(unique) == len(BONES), "Duplicate bone definitions found"

    def test_joint_names_are_unique(self):
        assert len(JOINT_NAMES) == len(set(JOINT_NAMES)), "Duplicate joint names"

    def test_joint_names_are_non_empty(self):
        for name in JOINT_NAMES:
            assert name and isinstance(name, str), f"Invalid joint name: {name!r}"


class TestAnimationSchema:
    """Verify the animation payload validates against its Pydantic schema."""

    def test_valid_minimal_payload(self, valid_animation_payload):
        anim = AnimationResponse(**valid_animation_payload)
        assert anim.frameCount == valid_animation_payload["frameCount"]
        assert anim.fps == valid_animation_payload["fps"]

    def test_payload_roundtrip(self, valid_animation_payload):
        """Serialize to JSON, deserialize back, and re-validate."""
        anim = AnimationResponse(**valid_animation_payload)
        raw = anim.model_dump_json()
        restored = AnimationResponse(**json.loads(raw))
        assert restored.frameCount == anim.frameCount
        assert restored.frames[0].time == 0.0

    def test_invalid_fps_raises(self, valid_animation_payload):
        payload = copy.deepcopy(valid_animation_payload)
        payload["fps"] = -1
        with pytest.raises(Exception):
            AnimationResponse(**payload)

    def test_frame_joints_may_be_null(self, valid_animation_payload):
        payload = copy.deepcopy(valid_animation_payload)
        payload["frames"][0]["joints"] = None
        anim = AnimationResponse(**payload)
        assert anim.frames[0].joints is None


class TestInterpolation:
    """Test _interpolate_missing_frames()."""

    def make_frames(self, length: int, null_indices: list[int]) -> list[dict]:
        """Build a frame list; frames at *null_indices* have joints=None."""
        frames = []
        for i in range(length):
            if i in null_indices:
                frames.append({"time": float(i), "joints": None})
            else:
                frames.append({
                    "time": float(i),
                    "joints": [
                        [float(i), float(i), float(i), 1.0],
                        [float(i + 1), float(i + 1), float(i + 1), 0.9],
                    ],
                })
        return frames

    def test_no_missing_frames(self):
        frames = self.make_frames(5, [])
        result = _interpolate_missing_frames(frames)
        assert len(result) == 5
        assert result[0]["joints"] is not None

    def test_fills_middle_gap(self):
        frames = self.make_frames(5, [2])
        result = _interpolate_missing_frames(frames)
        assert result[2]["joints"] is not None
        j1 = result[1]["joints"]
        j3 = result[3]["joints"]
        j2 = result[2]["joints"]
        for a, b, c in zip(j1, j2, j3):
            # b (frame 2) is interpolated at alpha=0.5 between a (frame 1) and c (frame 3)
            expected_x = a[0] + 0.5 * (c[0] - a[0])
            assert abs(b[0] - expected_x) < 0.001
            assert b[3] == 0.0  # interpolated confidence = 0

    def test_fills_start_gap(self):
        frames = self.make_frames(5, [0, 1])
        result = _interpolate_missing_frames(frames)
        assert result[0]["joints"] is not None
        assert result[0]["joints"][0][3] == 0.0

    def test_fills_end_gap(self):
        frames = self.make_frames(5, [3, 4])
        result = _interpolate_missing_frames(frames)
        assert result[4]["joints"] is not None
        assert result[4]["joints"][0][3] == 0.0

    def test_all_missing_returns_unchanged(self):
        frames = self.make_frames(3, [0, 1, 2])

    def test_interpolates_landmarks2d_middle_gap(self):
        """landmarks2d must be interpolated like joints, conf zeroed."""
        frames = [
            {"time": 0.0, "joints": [[0.0, 0.0, 0.0, 0.9]], "landmarks2d": [[0.1, 0.1, 0.9]]},
            {"time": 1.0, "joints": None, "landmarks2d": None},
            {"time": 2.0, "joints": [[2.0, 2.0, 2.0, 0.9]], "landmarks2d": [[0.3, 0.3, 0.9]]},
        ]
        result = _interpolate_missing_frames(frames)
        lm = result[1]["landmarks2d"]
        assert lm is not None
        assert lm[0][0] == pytest.approx(0.2)  # midpoint x
        assert lm[0][1] == pytest.approx(0.2)  # midpoint y
        assert lm[0][2] == 0.0                 # interpolated visibility = 0

    def test_interpolates_landmarks2d_start_gap(self):
        """Start gap copies the first valid frame, conf zeroed."""
        frames = [
            {"time": 0.0, "joints": None, "landmarks2d": None},
            {"time": 1.0, "joints": [[1.0, 1.0, 1.0, 0.9]], "landmarks2d": [[0.4, 0.4, 0.9]]},
        ]
        result = _interpolate_missing_frames(frames)
        lm = result[0]["landmarks2d"]
        assert lm is not None
        assert lm[0][0] == pytest.approx(0.4)
        assert lm[0][2] == 0.0

    def test_frames_without_landmarks2d_still_interpolate(self):
        """Backwards compatibility: frames without landmarks2d interpolate joints."""
        frames = [
            {"time": 0.0, "joints": [[0.0, 0.0, 0.0, 1.0]]},
            {"time": 1.0, "joints": None},
            {"time": 2.0, "joints": [[2.0, 2.0, 2.0, 1.0]]},
        ]
        result = _interpolate_missing_frames(frames)
        assert result[1]["joints"] is not None
        assert result[1]["landmarks2d"] is None


class TestStrideFrequency:
    """Test _estimate_stride_frequency()."""

    FPS = 30.0

    @staticmethod
    def _frames_from_ankle_y(values, fps: float) -> list[dict]:
        """Build frames whose ankles follow the given vertical series."""
        frames = []
        for i, v in enumerate(values):
            joints = [[0.0, 0.0, 0.0, 1.0] for _ in range(33)]
            joints[27] = [0.0, float(v), 0.0, 0.9]  # left ankle
            joints[28] = [0.0, float(v), 0.0, 0.9]  # right ankle
            frames.append({"time": i / fps, "joints": joints})
        return frames

    def test_detects_pure_periodic_signal(self):
        t = np.arange(150) / self.FPS
        frames = self._frames_from_ankle_y(np.sin(2 * np.pi * 2.0 * t), self.FPS)
        hz = _estimate_stride_frequency(frames, self.FPS)
        assert hz is not None
        assert hz == pytest.approx(2.0, abs=0.1)

    def test_returns_none_for_short_clip(self):
        t = np.arange(10) / self.FPS
        frames = self._frames_from_ankle_y(np.sin(2 * np.pi * 2.0 * t), self.FPS)
        assert _estimate_stride_frequency(frames, self.FPS) is None

    def test_returns_none_for_random_noise(self):
        rng = np.random.default_rng(42)
        frames = self._frames_from_ankle_y(rng.normal(size=150), self.FPS)
        assert _estimate_stride_frequency(frames, self.FPS) is None

    def test_returns_none_without_ankle_data(self):
        frames = [
            {"time": i / self.FPS, "joints": [[0.0, 0.0, 0.0, 1.0]]}
            for i in range(30)
        ]
        assert _estimate_stride_frequency(frames, self.FPS) is None


class TestCyclicSmoothing:
    """Test _smooth_cyclic()."""

    FPS = 30.0

    @staticmethod
    def _frames_from_series(values, fps: float) -> list[dict]:
        return [
            {"time": i / fps, "joints": [[float(v), float(v), float(v), 1.0]]}
            for i, v in enumerate(values)
        ]

    @staticmethod
    def _series(frames: list[dict]) -> np.ndarray:
        return np.array([f["joints"][0][0] for f in frames])

    def test_high_frequency_noise_is_attenuated(self):
        t = np.arange(180) / self.FPS
        signal = np.sin(2 * np.pi * 2.0 * t)          # 2 Hz gait-like cycle
        noise = 0.5 * np.sin(2 * np.pi * 14.0 * t)    # 14 Hz detection noise
        frames = self._frames_from_series(signal + noise, self.FPS)
        out = _smooth_cyclic(frames, self.FPS, stride_hz=2.0)  # cutoff 6 Hz
        assert np.std(self._series(out) - signal) < 0.25 * np.std(noise)

    def test_single_frame_spike_is_removed_without_distorting_fit(self):
        t = np.arange(180) / self.FPS
        signal = np.sin(2 * np.pi * 2.0 * t)
        frames = self._frames_from_series(signal, self.FPS)
        frames[90]["joints"][0][0] += 0.6  # one glaring detection spike
        out = _smooth_cyclic(frames, self.FPS, stride_hz=2.0)
        # The harmonic fit stays locked to the clean cycle everywhere ...
        assert np.std(self._series(out) - signal) < 0.05
        # ... and the spike itself is gone (residual winsorised, MAD ~ 0).
        assert abs(self._series(out)[90] - signal[90]) < 0.1

    def test_cyclic_amplitude_and_phase_preserved(self):
        t = np.arange(180) / self.FPS
        signal = np.sin(2 * np.pi * 1.5 * t)          # slow, clean cycle
        frames = self._frames_from_series(signal, self.FPS)
        out = _smooth_cyclic(frames, self.FPS, stride_hz=1.5)  # cutoff 4.5 Hz
        assert np.max(np.abs(self._series(out))) == pytest.approx(1.0, abs=0.1)
        assert np.std(self._series(out) - signal) < 0.05

    def test_default_cutoff_without_stride(self):
        t = np.arange(180) / self.FPS
        signal = np.sin(2 * np.pi * 2.0 * t)
        noise = 0.5 * np.sin(2 * np.pi * 14.0 * t)
        frames = self._frames_from_series(signal + noise, self.FPS)
        out = _smooth_cyclic(frames, self.FPS, stride_hz=None)  # cutoff 6 Hz
        assert np.std(self._series(out) - signal) < 0.25 * np.std(noise)

    def test_missing_frames_are_untouched(self):
        t = np.arange(60) / self.FPS
        frames = self._frames_from_series(np.sin(2 * np.pi * 2.0 * t), self.FPS)
        frames.insert(2, {"time": 2 / self.FPS, "joints": None})
        out = _smooth_cyclic(frames, self.FPS, stride_hz=2.0)
        assert out[2]["joints"] is None

    def test_short_sequence_unchanged(self):
        frames = self._frames_from_series([0.0, 1.0, 0.0], self.FPS)
        out = _smooth_cyclic(frames, self.FPS, stride_hz=2.0)
        assert self._series(out)[1] == pytest.approx(1.0)


class TestNormalisation:
    """Test _normalise_pose()."""

    HIP_L, HIP_R = 23, 24
    SH_L, SH_R = 11, 12

    def test_missing_joints_unchanged(self):
        frames = [{"time": 0.0, "joints": None}]
        result = _normalise_pose(frames)
        assert result[0]["joints"] is None

    def test_scale_normalised_to_unity(self):
        """Torso height should approximately equal 1.0 after normalisation."""
        joints = [[float(i), 0.0, 0.0, 1.0] for i in range(33)]
        joints[self.HIP_L] = [0.0, 0.0, 0.0, 1.0]
        joints[self.HIP_R] = [0.1, 0.0, 0.0, 1.0]
        joints[self.SH_L] = [0.0, 0.6, 0.0, 1.0]
        joints[self.SH_R] = [0.1, 0.6, 0.0, 1.0]

        frames = [{"time": 0.0, "joints": joints}]
        result = _normalise_pose(frames)

        lh = result[0]["joints"][self.HIP_L]
        rh = result[0]["joints"][self.HIP_R]
        ls = result[0]["joints"][self.SH_L]
        rs = result[0]["joints"][self.SH_R]
        hip_y = (lh[1] + rh[1]) / 2
        shoulder_y = (ls[1] + rs[1]) / 2
        assert abs(shoulder_y - hip_y) == pytest.approx(1.0, abs=0.01)