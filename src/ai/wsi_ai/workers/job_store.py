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
from collections.abc import Callable, Iterator, Sequence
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

#: The ``PRAGMA user_version`` this code reads and writes (D-05 migration v1).
JOBS_USER_VERSION = 1


class JobStoreVersionError(RuntimeError):
    """The jobs DB is newer than this code (refuse loudly, never misread)."""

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
    priority: int = 0  # D-05 migration v1; v0 rows default 0.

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
            "priority": self.priority,
        }


def _row_to_record(row: sqlite3.Row) -> JobRecord:
    keys = set(row.keys())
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
        priority=int(row["priority"]) if "priority" in keys and row["priority"] is not None else 0,
    )


class JobStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Idempotent v0 -> v1 migration inside ``BEGIN IMMEDIATE`` (D-05).

        Adds the ``priority`` column (default 0, rows intact), the claim
        index, and stamps ``user_version = 1``.  Concurrent first-opens
        serialize on the write lock; a version above 1 raises
        :class:`JobStoreVersionError`.  There is no ``lane`` column: the lane
        derives from ``job_type`` via the registry.
        """
        with self._transaction() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > JOBS_USER_VERSION:
                raise JobStoreVersionError(
                    f"jobs DB {self.db_path} is version {version}, "
                    f"this code reads v{JOBS_USER_VERSION} (newer-DB refusal)."
                )
            if version < JOBS_USER_VERSION:
                columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
                if "priority" not in columns:
                    conn.execute("ALTER TABLE jobs ADD COLUMN priority INTEGER NOT NULL DEFAULT 0")
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_jobs_claim"
                    " ON jobs (status, priority DESC, created_at)"
                )
                conn.execute(f"PRAGMA user_version = {JOBS_USER_VERSION}")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            # The journal-mode transition needs momentary exclusive access and
            # does not honour busy_timeout, so concurrent first-opens retry it
            # briefly instead of crashing (14-01 concurrent-migration test).
            deadline = time.monotonic() + 10.0
            while True:
                try:
                    conn.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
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
        self, job_type: str, slide_id: str, dedup_key: str, spec: dict[str, Any], *, priority: int = 0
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
                " priority, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    job_id, job_type, slide_id, dedup_key, STATUS_QUEUED, "queued",
                    json.dumps(spec), int(priority), now, now,
                ),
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

    def active_jobs(
        self,
        job_types: Sequence[str] | None = None,
        *,
        min_priority: int = 0,
        statuses: Sequence[str] = ACTIVE_STATUSES,
    ) -> list[JobRecord]:
        """Active jobs, optionally filtered by kind and minimum priority (D-06).

        The store knows nothing about lanes; callers pass
        ``kinds_for_lane(lane)``.  Ordered priority-first, then FIFO.
        """
        query = "SELECT * FROM jobs WHERE status IN ({}) AND priority >= ?".format(
            ", ".join("?" for _ in statuses)
        )
        params: list[Any] = [*statuses, int(min_priority)]
        if job_types is not None:
            job_types = tuple(job_types)
            if not job_types:
                return []
            query += " AND job_type IN ({})".format(", ".join("?" for _ in job_types))
            params.extend(job_types)
        query += " ORDER BY priority DESC, created_at, rowid"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_row_to_record(r) for r in rows]

    def count_by_status(self, job_types: Sequence[str] | None = None) -> dict[str, int]:
        """``{"queued": n, "running": n}`` over all or the given kinds (D-06)."""
        query = "SELECT status, COUNT(*) FROM jobs WHERE status IN (?, ?)"
        params: list[Any] = [STATUS_QUEUED, STATUS_RUNNING]
        if job_types is not None:
            job_types = tuple(job_types)
            if not job_types:
                return {"queued": 0, "running": 0}
            query += " AND job_type IN ({})".format(", ".join("?" for _ in job_types))
            params.extend(job_types)
        query += " GROUP BY status"
        counts = {"queued": 0, "running": 0}
        with self._connect() as conn:
            for status, count in conn.execute(query, params).fetchall():
                counts[status] = int(count)
        return counts

    def requeue(self, job_id: str, message: str) -> bool:
        """Move a ``running`` job back to ``queued`` (D-06, D-13 deferral).

        ``created_at`` is kept so the job keeps its FIFO position;
        ``worker_pid`` and ``started_at`` are cleared.  Returns True when a
        row was requeued.
        """
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE jobs SET status = ?, stage = ?, message = ?, worker_pid = NULL,"
                " started_at = NULL, updated_at = ? WHERE job_id = ? AND status = ?",
                (STATUS_QUEUED, STATUS_QUEUED, message, _now(), job_id, STATUS_RUNNING),
            )
            return cursor.rowcount > 0

    # -- state transitions ------------------------------------------------------
    def claim_next(
        self, job_types: Sequence[str] | None = None, *, min_priority: int = 0
    ) -> JobRecord | None:
        """Atomically move the oldest queued job to ``running`` (D-06).

        Optional kind filter plus minimum priority; ties break FIFO
        (``priority DESC, created_at, rowid``), so equal priorities keep the
        legacy claim order.
        """
        with self._transaction() as conn:
            query = "SELECT * FROM jobs WHERE status = ? AND priority >= ?"
            params: list[Any] = [STATUS_QUEUED, int(min_priority)]
            if job_types is not None:
                job_types = tuple(job_types)
                if not job_types:
                    return None
                query += " AND job_type IN ({})".format(", ".join("?" for _ in job_types))
                params.extend(job_types)
            query += " ORDER BY priority DESC, created_at, rowid LIMIT 1"
            row = conn.execute(query, params).fetchone()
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

    def cancel(self, job_id: str) -> tuple[JobRecord | None, bool]:
        """Mark an active job ``failed/cancelled``; returns the job and whether this call cancelled it.

        One transaction decides against a worker that is finishing: whichever writes first wins, because every other
        transition also requires an active status. A stored ``failed`` needs no new status value or migration.
        """
        with self._transaction() as conn:
            now = _now()
            cursor = conn.execute(
                "UPDATE jobs SET status = ?, stage = ?, error_code = ?, error_message = ?, finished_at = ?,"
                " updated_at = ? WHERE job_id = ? AND status IN (?, ?)",
                (STATUS_FAILED, "failed", "cancelled", "The job was cancelled.", now, now, job_id, *ACTIVE_STATUSES),
            )
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return (_row_to_record(row) if row else None), cursor.rowcount > 0

    def delete_slide(self, slide_id: str) -> list[str]:
        """Remove every job of a deleted slide; returns their ids so the caller can remove the worker logs."""
        with self._transaction() as conn:
            rows = conn.execute("SELECT job_id FROM jobs WHERE slide_id = ?", (slide_id,)).fetchall()
            conn.execute("DELETE FROM jobs WHERE slide_id = ?", (slide_id,))
        return [row["job_id"] for row in rows]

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
