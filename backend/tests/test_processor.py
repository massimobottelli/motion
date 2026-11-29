"""Processor unit tests.

Tests cover:
- BONES / JOINT_NAMES consistency (indices within bounds).
- Animation payload structure validation.
- Schema validation of the animation response.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.processor import BONES, JOINT_NAMES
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
        import copy

        payload = copy.deepcopy(valid_animation_payload)
        payload["fps"] = -1
        with pytest.raises(Exception):  # pydantic.ValidationError
            AnimationResponse(**payload)

    def test_invalid_progress_out_of_range(self, valid_animation_payload):
        """Test that the JobStatus schema rejects progress > 100."""
        from app.schemas import JobStatus

        with pytest.raises(Exception):
            JobStatus(job_id="x", status="processing", progress=150, message="")

    def test_invalid_status_string(self):
        from app.schemas import JobStatus

        with pytest.raises(Exception):
            JobStatus(job_id="x", status="invalid", progress=0, message="")

    def test_frame_joints_may_be_null(self, valid_animation_payload):
        import copy

        payload = copy.deepcopy(valid_animation_payload)
        payload["frames"][0]["joints"] = None
        anim = AnimationResponse(**payload)
        assert anim.frames[0].joints is None