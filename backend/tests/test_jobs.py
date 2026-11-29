"""Job lifecycle tests.

Tests cover the full API contract defined in docs/API_CONTRACT.md:
- Health check.
- Job creation (valid / invalid).
- Job status transitions (queued -> processing -> completed / failed).
- Result retrieval.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from unittest.mock import ANY
# ── Health ──────────────────────────────────────────────────────────────────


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
# ── Job status ──────────────────────────────────────────────────────────────


class TestGetJob:
    def test_returns_404_for_unknown_job(self, client: TestClient):
        resp = client.get("/api/jobs/unknown-job-id")
        assert resp.status_code == 404

    def test_returns_queued_job(self, client: TestClient):
        from app.main import jobs

        jobs["test-1"] = {
            "job_id": "test-1",
            "status": "queued",
            "progress": 0,
            "message": "In coda",
        }
        resp = client.get("/api/jobs/test-1")
        assert resp.status_code == 200
        body = resp.json()
        assert body["job_id"] == "test-1"
        assert body["status"] == "queued"
        assert body["progress"] == 0

    def test_returns_completed_job(self, client: TestClient):
        from app.main import jobs

        jobs["test-2"] = {
            "job_id": "test-2",
            "status": "completed",
            "progress": 100,
            "message": "Done",
        }
        resp = client.get("/api/jobs/test-2")
        assert resp.status_code == 200
        assert resp.json()["status"] == "completed"

    def test_returns_failed_job(self, client: TestClient):
        from app.main import jobs

        jobs["test-3"] = {
            "job_id": "test-3",
            "status": "failed",
            "progress": 50,
            "message": "Something went wrong",
        }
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
        from app.main import jobs

        jobs["test-4"] = {
            "job_id": "test-4",
            "status": "processing",
            "progress": 50,
            "message": "...",
        }
        resp = client.get("/api/jobs/test-4/result")
        assert resp.status_code == 409

    def test_returns_animation_json_when_completed(
        self, client: TestClient, tmp_path: Path
    ):
        from app.main import jobs, RESULT_DIR
        import app.main as main_module

        main_module.RESULT_DIR = tmp_path

        jobs["test-5"] = {
            "job_id": "test-5",
            "status": "completed",
            "progress": 100,
            "message": "",
        }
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

from app.main import MODEL_PATH