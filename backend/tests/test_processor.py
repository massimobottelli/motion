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
    _interpolate_missing_frames,
    _normalise_pose,
    _smooth_joints_1d,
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


class TestSmoothing:
    """Test _smooth_joints_1d()."""

    def test_short_frame_list_unchanged(self):
        frames = [
            {"time": 0.0, "joints": [[0.0, 0.0, 0.0, 1.0]]},
            {"time": 1.0, "joints": [[1.0, 1.0, 1.0, 1.0]]},
        ]
        result = _smooth_joints_1d(frames, window=3)
        assert result[0]["joints"][0][0] == pytest.approx(0.0)

    def test_smoothing_reduces_noise(self):
        """A single spike in a run of zeros should be attenuated."""
        frames = []
        for i in range(7):
            val = 5.0 if i == 3 else 0.0
            frames.append({
                "time": float(i),
                "joints": [[val, val, val, 1.0]],
            })
        result = _smooth_joints_1d(frames, window=3)
        # After smoothing the spike should be < 3.0
        assert result[3]["joints"][0][0] < 3.0
        assert result[3]["joints"][0][0] > 1.0

    def test_missing_frames_skipped(self):
        frames = []
        for i in range(5):
            if i == 2:
                frames.append({"time": float(i), "joints": None})
            else:
                frames.append({
                    "time": float(i),
                    "joints": [[float(i), float(i), float(i), 1.0]],
                })
        result = _smooth_joints_1d(frames, window=3)
        assert result[2]["joints"] is None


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