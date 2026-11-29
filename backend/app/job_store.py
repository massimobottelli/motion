"""Persistent job store backed by SQLite.

Replaces the in-memory ``jobs`` dict used during early MVP phases.
Provides survival across server restarts and a foundation for future
queue-based processing (Redis + worker processes).
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id     TEXT PRIMARY KEY,
    status     TEXT NOT NULL DEFAULT 'queued',
    progress   INTEGER NOT NULL DEFAULT 0,
    message    TEXT NOT NULL DEFAULT '',
    video_path TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

ALLOWED_STATUSES = frozenset({"queued", "processing", "completed", "failed"})


class JobStore:
    """Thread-safe SQLite store for processing jobs."""

    def __init__(self, db_path: str | Path) -> None:
        self._path = Path(db_path)
        self._lock = threading.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self.conn = sqlite3.connect(str(self._path), check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def create(self, job_id: str) -> dict[str, Any]:
        """Insert a new queued job and return its dict representation."""
        with self._lock:
            self.conn.execute(
                "INSERT INTO jobs (job_id, status, progress, message) "
                "VALUES (?, 'queued', 0, 'In coda')",
                (job_id,),
            )
            self.conn.commit()
            return self.get(job_id)  # type: ignore[return-value]

    def get(self, job_id: str) -> dict[str, Any] | None:
        """Return a job dict or None if not found."""
        with self._lock:
            row = self.conn.execute(
                "SELECT job_id, status, progress, message, video_path "
                "FROM jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
        if row is None:
            return None
        return dict(row)

    def update(self, job_id: str, **fields: Any) -> None:
        """Update one or more fields on an existing job."""
        allowed = {"status", "progress", "message", "video_path"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return
        if "status" in updates and updates["status"] not in ALLOWED_STATUSES:
            msg = f"Invalid status: {updates['status']!r}"
            raise ValueError(msg)
        updates["updated_at"] = "datetime('now')"
        set_clause = ", ".join(
            f"{k} = ?" if k != "updated_at" else f"{k} = {v}"
            for k in updates
        )
        values = [v for k, v in updates.items() if k != "updated_at"] + [job_id]
        with self._lock:
            self.conn.execute(
                f"UPDATE jobs SET {set_clause} WHERE job_id = ?", values
            )
            self.conn.commit()

    def stats(self) -> dict[str, Any]:
        """Aggregate job counts by status."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM jobs GROUP BY status"
            ).fetchall()
        return {row["status"]: row["cnt"] for row in rows}

    def cleanup_old_jobs(self, max_age_hours: int = 48) -> int:
        """Remove completed/failed jobs older than *max_age_hours* and return count."""
        cutoff_sql = f"datetime('now', '-{max_age_hours} hours')"
        with self._lock:
            rows = self.conn.execute(
                f"SELECT job_id, video_path FROM jobs "
                f"WHERE status IN ('completed', 'failed') AND updated_at < {cutoff_sql}"
            ).fetchall()
            for row in rows:
                video = row["video_path"]
                if video:
                    Path(video).unlink(missing_ok=True)
                self.conn.execute("DELETE FROM jobs WHERE job_id = ?", (row["job_id"],))
            self.conn.commit()
        return len(rows)