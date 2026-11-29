"""Job lifecycle tests.

Tests cover the full API contract defined in docs/API_CONTRACT.md:
- Health check.
- Job creation (valid / invalid).
- Job status transitions (queued -> processing -> completed / failed).
- Result retrieval.
- Video file serving.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import jobs


# ── Helpers ─────────────────────────────────────────────────────────────────


def _seed_job(job_id: str, status: str = "completed",
              progress: int = 100, message: str = "",
              **extra: Any) -> None:
    jobs.conn.execute(
        "INSERT OR REPLACE INTO jobs (job_id, status, progress, message, video_path) "
        "VALUES (?, ?, ?, ?, ?)",
        (job_id, status, progress, message, extra.get("video_path", "")),
    )
    jobs.conn.commit()


class TestHealth:
    def test_health_returns_ok(self, client: TestClient):
        resp = client.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert isinstance(body["model_available"], bool)


# ── Job creation ────────────────────────────────────────────────────────────


class TestCreateJob:
    def test_rejects_unsupported_extension(self, client: TestClient):
        resp = client.post(
            "/api/jobs",
            files={"file": ("test.txt", b"hello", "text/plain")},
        )
        assert resp.status_code == 400
        assert "non supportato" in resp.json()["detail"]

    def test_rejects_missing_model(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("app.main.MODEL_PATH", Path("/nonexistent/model.task"))
        resp = client.post(
            "/api/jobs",
            files={"file": ("test.mp4", b"fakedata", "video/mp4")},
        )
        assert resp.status_code == 503
        assert "Modello" in resp.json()["detail"]

    def test_rejects_non_video_file(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("app.main.MODEL_PATH", Path(__file__))
        resp = client.post(
            "/api/jobs",
            files={"file": ("test.mp4", b"\x00\x00\x00\x00", "video/mp4")},
        )
        assert resp.status_code == 400
        assert "video valido" in resp.json()["detail"]

    def test_rejects_oversized_upload(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr("app.main.MODEL_PATH", Path(__file__))
        monkeypatch.setattr("app.main.MAX_UPLOAD_BYTES", 10)
        resp = client.post(
            "/api/jobs",
            files={"file": ("test.mp4", b"x" * 100, "video/mp4")},
        )
        assert resp.status_code == 413
        assert "500 MB" in resp.json()["detail"]

import pytest
from fastapi.testclient import TestClient

class TestGetJob:
    def test_returns_404_for_unknown_job(self, client: TestClient):
        resp = client.get("/api/jobs/unknown-job-id")
        assert resp.status_code == 404

    def test_returns_queued_job(self, client: TestClient):
        _seed_job("test-1", "queued", 0, "In coda")
        resp = client.get("/api/jobs/test-1")
        assert resp.status_code == 200
        body = resp.json()
        assert body["job_id"] == "test-1"
        assert body["status"] == "queued"
        assert body["progress"] == 0

    def test_returns_completed_job(self, client: TestClient):
        _seed_job("test-2", "completed")
        resp = client.get("/api/jobs/test-2")
        assert resp.status_code == 200
        assert resp.json()["status"] == "completed"

    def test_returns_failed_job(self, client: TestClient):
        _seed_job("test-3", "failed", 50, "Something went wrong")
        resp = client.get("/api/jobs/test-3")
        assert resp.status_code == 200
        assert resp.json()["status"] == "failed"
        assert resp.json()["message"] == "Something went wrong"


# ── Result retrieval ────────────────────────────────────────────────────────


class TestGetResult:
    def test_returns_404_for_unknown_job(self, client: TestClient):
        resp = client.get("/api/jobs/unknown/result")
        assert resp.status_code == 404

    def test_returns_409_for_incomplete_job(self, client: TestClient):
        _seed_job("test-4", "processing", 50, "...")
        resp = client.get("/api/jobs/test-4/result")
        assert resp.status_code == 409

    def test_returns_animation_json_when_completed(
        self, client: TestClient, tmp_path: Path
    ):
        import app.main as main_module
        main_module.RESULT_DIR = tmp_path

        _seed_job("test-5", "completed")
        result_path = tmp_path / "test-5.json"
        payload = {
            "fps": 30.0,
            "sourceFps": 30.0,
            "frameCount": 1,
            "duration": 0.033,
            "jointNames": ["nose"],
            "bones": [],
            "coordinateSystem": "x-right,y-up,z-depth",
            "frames": [{"time": 0.0, "joints": [[0.0, 0.0, 0.0, 0.9]]}],
        }
        result_path.write_text(json.dumps(payload))

        resp = client.get("/api/jobs/test-5/result")
        assert resp.status_code == 200
        body = resp.json()
        assert body["frameCount"] == 1
        assert body["jointNames"] == ["nose"]


# ── Video serving ───────────────────────────────────────────────────────────


class TestVideoEndpoint:
    def test_returns_404_for_unknown_job(self, client: TestClient):
        resp = client.get("/api/jobs/unknown/video")
        assert resp.status_code == 404

    def test_returns_409_for_incomplete_job(self, client: TestClient):
        _seed_job("test-v1", "processing", 50, "...")
        resp = client.get("/api/jobs/test-v1/video")
        assert resp.status_code == 409

    def test_returns_404_when_no_video_path(self, client: TestClient):
        _seed_job("test-v2", "completed")
        resp = client.get("/api/jobs/test-v2/video")
        assert resp.status_code == 404

    def test_serves_video_file_when_path_exists(
        self, client: TestClient, tmp_path: Path
    ):
        video_file = tmp_path / "test.mp4"
        video_file.write_bytes(b"\x00\x00\x00\x00fake-mp4")

        _seed_job("test-v3", "completed", video_path=str(video_file))
        resp = client.get("/api/jobs/test-v3/video")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "video/mp4"