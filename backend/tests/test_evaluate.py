"""Tests for reconstruction evaluation metrics."""

from __future__ import annotations

import math

import pytest

from app.evaluate import (
    measure_detection_rate,
    measure_symmetry,
    measure_temporal_jitter,
    evaluate,
)


def _frame(joints: list[list[float]] | None) -> dict:
    return {"time": 0.0, "joints": joints}


_33_JOINTS = [[float(i), float(i), float(i), 1.0] for i in range(33)]


class TestTemporalJitter:
    def test_identical_frames_zero_jitter(self):
        fj = _frame(_33_JOINTS)
        frames = [fj, fj, fj]
        result = measure_temporal_jitter(frames)
        assert result["mean"] == pytest.approx(0.0)

    def test_single_frame_returns_nan(self):
        frames = [_frame(_33_JOINTS)]
        result = measure_temporal_jitter(frames)
        assert math.isnan(result["mean"])

    def test_null_frame_skips(self):
        frames = [_frame(_33_JOINTS), _frame(None), _frame(_33_JOINTS)]
        result = measure_temporal_jitter(frames)
        assert math.isnan(result["mean"])

    def test_moving_joints(self):
        j1 = [[0.0, 0.0, 0.0, 1.0]]
        j2 = [[1.0, 0.0, 0.0, 1.0]]
        frames = [_frame(j1), _frame(j2)]
        result = measure_temporal_jitter(frames)
        assert result["mean"] == pytest.approx(1.0)


class TestDetectionRate:
    def test_all_detected(self):
        frames = [_frame(_33_JOINTS), _frame(_33_JOINTS)]
        r = measure_detection_rate(frames)
        assert r["pose_rate"] == pytest.approx(1.0)
        assert r["observation_rate"] == pytest.approx(1.0)

    def test_half_missing(self):
        frames = [_frame(_33_JOINTS), _frame(None)]
        r = measure_detection_rate(frames)
        assert r["pose_rate"] == pytest.approx(0.5)

    def test_empty_returns_nan(self):
        r = measure_detection_rate([])
        assert math.isnan(r["pose_rate"])


class TestSymmetry:
    def test_perfect_symmetry_zero_score(self):
        """Identical left/right pairs at same position → distance=0."""
        joints = [[0.0, 0.0, 0.0, 1.0] for _ in range(33)]
        frames = [_frame(joints)]
        r = measure_symmetry(frames)
        assert r["mean"] == pytest.approx(0.0)

    def test_asymmetric_pairs(self):
        """Different x coordinates for left/right should give distance > 0."""
        joints = [[float(i), 0.0, 0.0, 1.0] for i in range(33)]
        joints[11] = [0.0, 0.0, 0.0, 1.0]   # left shoulder
        joints[12] = [1.0, 0.0, 0.0, 1.0]   # right shoulder
        frames = [_frame(joints)]
        r = measure_symmetry(frames)
        assert r["mean"] > 0


class TestEvaluate:
    def test_returns_all_sections(self):
        payload = {
            "frameCount": 2,
            "fps": 30.0,
            "frames": [_frame(_33_JOINTS), _frame(_33_JOINTS)],
        }
        r = evaluate(payload)
        for key in ("metadata", "temporal_jitter", "depth_stability",
                    "symmetry", "detection_rate", "summary"):
            assert key in r
        assert r["metadata"]["frame_count"] == 2
        assert r["metadata"]["fps"] == 30.0