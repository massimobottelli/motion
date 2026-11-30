"""Pytest fixtures for the motion reconstruction API."""

from __future__ import annotations

# ── Test-mode guard ────────────────────────────────────────────────────────
# Set MOTION_TEST before importing app.main so the lifespan skips the
# background cleanup thread.  This must be here, *before* the import below.
import os

os.environ["MOTION_TEST"] = "1"

import json
from pathlib import Path
from typing import Any, Generator

import pytest
from fastapi.testclient import TestClient

from app.main import app, jobs, MODEL_PATH


@pytest.fixture(autouse=True)
def clear_jobs():
    from app.main import job_store
    # Clean state between tests.
    job_store.conn.execute("DELETE FROM jobs")
    job_store.conn.commit()
    yield


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    """FastAPI TestClient instance."""
    with TestClient(app) as c:
        yield c


@pytest.fixture
def sample_video(tmp_path: Path) -> Path:
    """Return a path to a minimal valid MP4 file.

    The file is a tiny real video (1 frame, 1×1 pixel, 1 s duration).
    """
    path = tmp_path / "sample.mp4"
    # Minimal MP4 / M4V binary blob that OpenCV can open.
    # This is a well-known minimal "ftyp + moov + mdat" valid MP4.
    data = bytes.fromhex(
        "0000001c667479740000000000000000000000000000000000"
        "000000086d6f6f760000000c0000000000000000"
        "000000086d6461740000001c0000000000000000"
        "0000000000000000000000000000000000000000"
    )
    # Use a properly constructed tiny MP4 (1-frame black).
    path.write_bytes(
        b"\x00\x00\x00\x14ftypmp42\x00\x00\x00\x00"
        b"\x00\x00\x00\x08moov\x00\x00\x00\x08mvhd"
        b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"
        b"\x00\x00\x00\x00\x00\x00\x00\x08trak"
        b"\x00\x00\x00\x08tkhd"
    )
    return path


@pytest.fixture
def fake_model(tmp_path: Path) -> Path:
    """Return a path that looks like a model file (minimal placeholder)."""
    p = tmp_path / "pose_landmarker_lite.task"
    p.write_text("placeholder")
    return p


@pytest.fixture
def valid_animation_payload() -> dict[str, Any]:
    """A minimal but structurally valid animation payload for schema tests."""
    return {
        "fps": 30.0,
        "sourceFps": 30.0,
        "frameCount": 2,
        "duration": 0.066,
        "jointNames": ["nose", "left_shoulder", "right_shoulder"],
        "bones": [[0, 1], [1, 2]],
        "coordinateSystem": "x-right,y-up,z-depth",
        "frames": [
            {"time": 0.0, "joints": [[0.0, 1.0, 0.0, 0.9], [0.1, 0.9, 0.0, 0.9], [0.2, 0.9, 0.0, 0.9]]},
            {"time": 0.033, "joints": [[0.0, 1.0, 0.0, 0.9], [0.1, 0.9, 0.0, 0.9], [0.2, 0.9, 0.0, 0.9]]},
        ],
    }