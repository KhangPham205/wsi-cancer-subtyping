"""Persistent job-state store (SQLite, standard library only).

Shared by the backend dispatcher (creates/claims jobs, reads status) and the
worker process (reports progress, completes/fails jobs). SQLite in WAL mode
with a busy timeout is safe for this handful of cooperating local processes;
every call opens its own short-lived connection, so the store can be used from
any thread or process.

Job lifecycle: ``queued -> running -> completed | failed``.

``spec`` holds internal execution parameters (e.g. resolved local slide path)
and is never exposed through the public API; use ``JobRecord.public_dict()``.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"
ACTIVE_STATUSES = (STATUS_QUEUED, STATUS_RUNNING)
JOB_ID_PATTERN = re.compile(r"^job_[0-9a-f]{16}$")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id         TEXT PRIMARY KEY,
    job_type       TEXT NOT NULL,
    slide_id       TEXT NOT NULL,
    dedup_key      TEXT NOT NULL,
    status         TEXT NOT NULL,
    stage          TEXT,
    progress_done  INTEGER,
    progress_total INTEGER,
    message        TEXT,
    spec_json      TEXT NOT NULL,
    result_json    TEXT,
    error_code     TEXT,
    error_message  TEXT,
    worker_pid     INTEGER,
    created_at     TEXT NOT NULL,
    started_at     TEXT,
    finished_at    TEXT,
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_dedup ON jobs (dedup_key, status);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs (status, created_at);
CREATE INDEX IF NOT EXISTS idx_jobs_slide ON jobs (slide_id, created_at);
"""


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


@dataclass
class JobRecord:
    job_id: str
    job_type: str
    slide_id: str
    dedup_key: str
    status: str
    stage: str | None
    progress_done: int | None
    progress_total: int | None
    message: str | None
    spec: dict[str, Any]
    result: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    worker_pid: int | None
    created_at: str
    started_at: str | None
    finished_at: str | None
    updated_at: str

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    def public_dict(self) -> dict[str, Any]:
        """API-safe view: no internal spec (paths) and no process IDs."""
        return {
            "job_id": self.job_id,
            "job_type": self.job_type,
            "slide_id": self.slide_id,
            "status": self.status,
            "stage": self.stage,
            "progress_done": self.progress_done,
            "progress_total": self.progress_total,
            "message": self.message,
            "result": self.result,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "updated_at": self.updated_at,
        }


def _row_to_record(row: sqlite3.Row) -> JobRecord:
    return JobRecord(
        job_id=row["job_id"],
        job_type=row["job_type"],
        slide_id=row["slide_id"],
        dedup_key=row["dedup_key"],
        status=row["status"],
        stage=row["stage"],
        progress_done=row["progress_done"],
        progress_total=row["progress_total"],
        message=row["message"],
        spec=json.loads(row["spec_json"]),
        result=json.loads(row["result_json"]) if row["result_json"] else None,
        error_code=row["error_code"],
        error_message=row["error_message"],
        worker_pid=row["worker_pid"],
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        updated_at=row["updated_at"],
    )


class JobStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    # -- creation -------------------------------------------------------------
    def submit(
        self, job_type: str, slide_id: str, dedup_key: str, spec: dict[str, Any]
    ) -> tuple[JobRecord, bool]:
        """Create a queued job, or return the active job with the same dedup key."""
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE dedup_key = ? AND status IN (?, ?) ORDER BY created_at LIMIT 1",
                (dedup_key, *ACTIVE_STATUSES),
            ).fetchone()
            if row is not None:
                return _row_to_record(row), False
            job_id = "job_" + uuid.uuid4().hex[:16]
            now = _now()
            conn.execute(
                "INSERT INTO jobs (job_id, job_type, slide_id, dedup_key, status, stage, spec_json,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (job_id, job_type, slide_id, dedup_key, STATUS_QUEUED, "queued", json.dumps(spec), now, now),
            )
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return _row_to_record(row), True

    # -- queries --------------------------------------------------------------
    def get(self, job_id: str) -> JobRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return _row_to_record(row) if row else None

    def find_active(self, dedup_key: str) -> JobRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE dedup_key = ? AND status IN (?, ?) ORDER BY created_at LIMIT 1",
                (dedup_key, *ACTIVE_STATUSES),
            ).fetchone()
        return _row_to_record(row) if row else None

    def latest(self, dedup_key: str) -> JobRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE dedup_key = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (dedup_key,),
            ).fetchone()
        return _row_to_record(row) if row else None

    def latest_containing(self, token: str, *, job_type: str) -> JobRecord | None:
        """Newest job of ``job_type`` whose ``+``-delimited dedup key contains ``token`` exactly.

        Matches the whole token only (never a prefix of a longer id); every value is a bound
        SQL parameter. Callers validate the token against ``FEATURE_ID_PATTERN`` first.
        """
        if "+" in token or "%" in token:
            raise ValueError("token must not contain '+' or '%'")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE job_type = ? AND (dedup_key = ? OR "
                "instr('+' || dedup_key || '+', '+' || ? || '+') > 0) "
                "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (job_type, token, token),
            ).fetchone()
        return _row_to_record(row) if row else None

    def list_jobs(self, slide_id: str | None = None, limit: int = 50) -> list[JobRecord]:
        with self._connect() as conn:
            if slide_id is None:
                rows = conn.execute(
                    "SELECT * FROM jobs ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE slide_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (slide_id, limit),
                ).fetchall()
        return [_row_to_record(r) for r in rows]

    def running_jobs(self) -> list[JobRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM jobs WHERE status = ?", (STATUS_RUNNING,)).fetchall()
        return [_row_to_record(r) for r in rows]

    # -- state transitions ------------------------------------------------------
    def claim_next(self) -> JobRecord | None:
        """Atomically move the oldest queued job to ``running``."""
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE status = ? ORDER BY created_at, rowid LIMIT 1", (STATUS_QUEUED,)
            ).fetchone()
            if row is None:
                return None
            now = _now()
            conn.execute(
                "UPDATE jobs SET status = ?, stage = ?, started_at = ?, updated_at = ? WHERE job_id = ?",
                (STATUS_RUNNING, "starting", now, now, row["job_id"]),
            )
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (row["job_id"],)).fetchone()
            return _row_to_record(row)

    def set_worker_pid(self, job_id: str, pid: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET worker_pid = ?, updated_at = ? WHERE job_id = ?", (pid, _now(), job_id)
            )

    def update_progress(
        self, job_id: str, stage: str, done: int | None, total: int | None, message: str | None = None
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET stage = ?, progress_done = ?, progress_total = ?, message = ?, updated_at = ?"
                " WHERE job_id = ? AND status = ?",
                (stage, done, total, message, _now(), job_id, STATUS_RUNNING),
            )

    def complete(self, job_id: str, result: dict[str, Any]) -> None:
        now = _now()
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET status = ?, stage = ?, result_json = ?, finished_at = ?, updated_at = ?"
                " WHERE job_id = ? AND status = ?",
                (STATUS_COMPLETED, "completed", json.dumps(result), now, now, job_id, STATUS_RUNNING),
            )

    def fail(self, job_id: str, error_code: str, error_message: str) -> None:
        now = _now()
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET status = ?, stage = ?, error_code = ?, error_message = ?, finished_at = ?,"
                " updated_at = ? WHERE job_id = ? AND status IN (?, ?)",
                (STATUS_FAILED, "failed", error_code, error_message, now, now, job_id, *ACTIVE_STATUSES),
            )

    def recover_interrupted(self, is_alive: Callable[[int | None], bool]) -> list[str]:
        """Fail ``running`` jobs whose worker process no longer exists."""
        recovered = []
        for job in self.running_jobs():
            if not is_alive(job.worker_pid):
                self.fail(
                    job.job_id,
                    "interrupted",
                    "The job was interrupted (worker process ended, e.g. backend restart). Submit it again.",
                )
                recovered.append(job.job_id)
        return recovered
