"""Tests for JobStore deadlock prevention and CRUD."""
from __future__ import annotations

import threading
from pathlib import Path

import pytest
from app.job_store import JobStore


def _make_store(tmp_path: Path, name: str = "store") -> JobStore:
    return JobStore(tmp_path / f"{name}.db")


class TestCreateNoDeadlock:
    def test_create_completes_immediately(self, tmp_path: Path):
        store = _make_store(tmp_path)
        result = store.create("deadlock-test-1")
        assert result["status"] == "queued"
        assert result["progress"] == 0

    def test_concurrent_create_does_not_block(self, tmp_path: Path):
        store = _make_store(tmp_path, "concurrent")
        errors: list[Exception] = []

        def worker(nid: int) -> None:
            try:
                store.create(f"conc-{nid}")
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)

        alive = [t for t in threads if t.is_alive()]
        assert not alive, f"{len(alive)} threads still alive after 5s"
        assert not errors

    def test_create_then_get_chain(self, tmp_path: Path):
        store = _make_store(tmp_path, "chain")
        done = threading.Event()

        def seq() -> None:
            store.create("seq-1")
            job = store.get("seq-1")
            assert job is not None
            assert job["job_id"] == "seq-1"
            assert store.get("nonexistent") is None
            done.set()

        t = threading.Thread(target=seq)
        t.start()
        assert done.wait(timeout=3), "create-get chain blocked"
        t.join()


class TestLifecycle:
    def test_create_get_update_stats(self, tmp_path: Path):
        store = _make_store(tmp_path, "lifecycle")
        jid = "lc-1"
        created = store.create(jid)
        assert created["status"] == "queued"
        got = store.get(jid)
        assert got is not None
        store.update(jid, status="processing", progress=25)
        updated = store.get(jid)
        assert updated["status"] == "processing"
        assert updated["progress"] == 25
        stats = store.stats()
        assert stats.get("processing", 0) == 1
        store.update(jid, status="completed", progress=100)
        stats = store.stats()
        assert stats.get("completed", 0) == 1

    def test_cleanup_removes_old_jobs(self, tmp_path: Path):
        """Jobs marked completed/failed and older than max_age_hours get removed."""
        store = _make_store(tmp_path, "cleanup")
        store.create("old-1")
        store.create("old-2")
        # Cleanup only acts on completed/failed jobs.
        store.update("old-1", status="completed", progress=100)
        store.update("old-2", status="failed", message="error")
        # Backdate both rows.
        with store._lock:
            store.conn.execute(
                "UPDATE jobs SET updated_at = datetime('now', '-200 hours')"
            )
            store.conn.commit()
        count = store.cleanup_old_jobs(max_age_hours=48)
        assert count == 2
        remaining = store.stats()
        assert remaining == {}

    def test_get_nonexistent_returns_none(self, tmp_path: Path):
        store = _make_store(tmp_path, "none")
        assert store.get("ghost-job-id") is None

    def test_invalid_status_raises_value_error(self, tmp_path: Path):
        store = _make_store(tmp_path, "err")
        store.create("err-1")
        with pytest.raises(ValueError, match="Invalid status"):
            store.update("err-1", status="bogus")
