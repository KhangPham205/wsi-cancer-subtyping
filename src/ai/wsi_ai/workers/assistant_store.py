"""Versioned assistant result store (SQLite, standard library only).

Holds ``insights``, ``conversations`` and ``qa_turns`` under
``data/assistant/assistant.sqlite3`` (14-02 D-21/D-22). Connection discipline
follows :mod:`wsi_ai.workers.job_store`: a short-lived connection per call,
WAL, ``busy_timeout=30000`` and ``BEGIN IMMEDIATE``, plus
``PRAGMA foreign_keys=ON``.

Migrations run under ``PRAGMA user_version``; a newer version raises
:class:`AssistantStoreVersionError` and the app fails loudly at startup.
Phase 15's ``(2, reports DDL)`` creates the ``reports`` table (D-42).

There is no raw-output column anywhere: raw LLM text lives only in
``audit.sqlite3 generation_attempts.raw_output_text`` (R-18), and raw
question text is never stored — ``sanitized_json`` holds the full
``SanitizedQuestion`` serialisation (raw sha, never raw text; R-35).

``ins_``/``ans_`` ids are deterministic (Phase 13 identity, computed by
callers, never here); ``conv_``/``qa_`` are random ``uuid4().hex[:16]``
suffixes like ``job_store`` ids.
"""

from __future__ import annotations

import calendar
import re
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

INSIGHT_ID_PATTERN = re.compile(r"^ins_[0-9a-f]{16}$")
ANSWER_ID_PATTERN = re.compile(r"^ans_[0-9a-f]{16}$")
CONVERSATION_ID_PATTERN = re.compile(r"^conv_[0-9a-f]{16}$")
QA_ID_PATTERN = re.compile(r"^qa_[0-9a-f]{16}$")
#: Content-addressed report ids (Phase 15, D-39; the pattern lives here so the
#: stdlib-only store owns it — ``reporting.snapshot`` imports it).
REPORT_ID_PATTERN = re.compile(r"^rep_[0-9a-f]{16}$")

#: The ``PRAGMA user_version`` this code reads and writes (schema v2).
ASSISTANT_USER_VERSION = 2

#: Rows younger than this with a NULL job id count as pending, never missing (D-26).
YOUNG_ROW_PENDING_S = 30.0


class AssistantStoreVersionError(RuntimeError):
    """The assistant DB is newer than this code (refuse loudly, never misread)."""


SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS insights (
    insight_id     TEXT PRIMARY KEY,
    inference_id   TEXT NOT NULL,
    slide_id       TEXT NOT NULL,
    model_id       TEXT NOT NULL,
    language       TEXT NOT NULL CHECK (language IN ('en','vi')),
    index_id       TEXT,
    status         TEXT NOT NULL CHECK (status IN ('queued','running','completed','failed')),
    job_id         TEXT,
    request_id     TEXT,
    outcome        TEXT CHECK (outcome IN ('generated','repaired','fallback','refused')),
    error_code     TEXT,
    error_message  TEXT,
    synthetic      INTEGER NOT NULL DEFAULT 0,
    honesty_level  TEXT NOT NULL,
    identity_json  TEXT NOT NULL,
    answer_sha256  TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    finished_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_insights_inf ON insights (inference_id, language, created_at);
CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY,
    inference_id    TEXT NOT NULL,
    slide_id        TEXT NOT NULL,
    language        TEXT NOT NULL CHECK (language IN ('en','vi')),
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    UNIQUE (inference_id, language)
);
CREATE TABLE IF NOT EXISTS qa_turns (
    qa_id                TEXT PRIMARY KEY,
    conversation_id      TEXT NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
    turn_index           INTEGER NOT NULL,
    question_text        TEXT NOT NULL,
    question_id_text     TEXT NOT NULL,
    question_sha256      TEXT NOT NULL,
    redactions           INTEGER NOT NULL DEFAULT 0,
    truncated            INTEGER NOT NULL DEFAULT 0,
    sanitized_json       TEXT NOT NULL,
    suggested_key        TEXT,
    answer_id            TEXT NOT NULL,
    route_category       TEXT NOT NULL,
    route_urgent         INTEGER NOT NULL DEFAULT 0,
    router_version       TEXT NOT NULL,
    injection_flags_json TEXT NOT NULL DEFAULT '[]',
    index_id             TEXT,
    status               TEXT NOT NULL CHECK (status IN ('queued','running','completed','failed')),
    job_id               TEXT,
    request_id           TEXT,
    outcome              TEXT CHECK (outcome IN ('generated','repaired','fallback','refused')),
    error_code           TEXT,
    error_message        TEXT,
    synthetic            INTEGER NOT NULL DEFAULT 0,
    honesty_level        TEXT NOT NULL,
    answer_sha256        TEXT,
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL,
    finished_at          TEXT,
    UNIQUE (conversation_id, turn_index)
);
CREATE INDEX IF NOT EXISTS idx_qa_answer ON qa_turns (answer_id, status);
"""

#: Phase 15 reports table (D-42): one row per content-addressed report. No
#: question text and no path is stored (R-18) — only ids, hashes and counters.
SCHEMA_V2_REPORTS = """
CREATE TABLE IF NOT EXISTS reports (
    report_id      TEXT PRIMARY KEY,
    inference_id   TEXT NOT NULL,
    slide_id       TEXT NOT NULL,
    language       TEXT NOT NULL CHECK (language IN ('en','vi')),
    content_sha256 TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('queued','running','completed','failed')),
    stage          TEXT,
    job_id         TEXT,
    insight_id     TEXT,
    insight_included INTEGER NOT NULL DEFAULT 0,
    qa_count       INTEGER NOT NULL DEFAULT 0,
    synthetic      INTEGER NOT NULL DEFAULT 0,
    honesty_level  TEXT NOT NULL,
    pages          INTEGER,
    pdf_bytes      INTEGER,
    pdf_sha256     TEXT,
    render_ms      INTEGER,
    renderer       TEXT,
    error_code     TEXT,
    error_message  TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    finished_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_reports_inf ON reports (inference_id, language, created_at);
"""

#: ``(version, ddl)`` pairs applied in order (D-21). Phase 15 appends v2.
MIGRATIONS: list[tuple[int, str]] = [(1, SCHEMA_V1), (2, SCHEMA_V2_REPORTS)]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _utc_epoch() -> float:
    return time.time()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


class AssistantStore:
    """Insight/conversation/turn persistence (D-21)."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            for _version, ddl in MIGRATIONS:
                conn.executescript(ddl)
        self._migrate()

    def _migrate(self) -> None:
        """Stamp ``user_version``; refuse newer databases loudly (D-21)."""
        with self._transaction() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > ASSISTANT_USER_VERSION:
                raise AssistantStoreVersionError(
                    f"assistant DB {self.db_path} is version {version}, "
                    f"this code reads v{ASSISTANT_USER_VERSION} (newer-DB refusal)."
                )
            if version < ASSISTANT_USER_VERSION:
                conn.execute(f"PRAGMA user_version = {ASSISTANT_USER_VERSION}")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            # First-open WAL transition needs momentary exclusive access and
            # ignores busy_timeout; retry briefly like JobStore (14-01).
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
            conn.execute("PRAGMA foreign_keys=ON")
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

    # ------------------------------------------------------------- insights
    def upsert_insight_queued(
        self,
        *,
        insight_id: str,
        inference_id: str,
        slide_id: str,
        model_id: str,
        language: str,
        index_id: str | None,
        identity_json: str,
        honesty_level: str,
        synthetic: bool = False,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        """Insert a queued insight row, or return the existing row for the id."""
        now = _now()
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT * FROM insights WHERE insight_id = ?", (insight_id,)
            ).fetchone()
            if row is not None:
                return _row_to_dict(row)
            conn.execute(
                "INSERT INTO insights (insight_id, inference_id, slide_id, model_id,"
                " language, index_id, status, job_id, synthetic, honesty_level,"
                " identity_json, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?)",
                (
                    insight_id, inference_id, slide_id, model_id, language, index_id,
                    job_id, int(bool(synthetic)), honesty_level, identity_json, now, now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM insights WHERE insight_id = ?", (insight_id,)
            ).fetchone()
            return _row_to_dict(row)

    def mark_insight(self, insight_id: str, **fields: Any) -> dict[str, Any] | None:
        """Update mutable insight columns (status/job/request/outcome/error/synthetic/honesty/identity/answer sha)."""
        allowed = {
            "status", "job_id", "request_id", "outcome", "error_code", "error_message",
            "synthetic", "honesty_level", "identity_json", "answer_sha256", "index_id",
        }
        updates = {key: value for key, value in fields.items() if key in allowed}
        if "synthetic" in updates:
            updates["synthetic"] = int(bool(updates["synthetic"]))
        now = _now()
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT * FROM insights WHERE insight_id = ?", (insight_id,)
            ).fetchone()
            if row is None:
                return None
            if updates:
                assignments = ", ".join(f"{key} = ?" for key in updates)
                finished = ", finished_at = ?" if updates.get("status") in ("completed", "failed") else ""
                params: list[Any] = list(updates.values())
                if finished:
                    params.append(now)
                params.extend([now, insight_id])
                conn.execute(
                    f"UPDATE insights SET {assignments}{finished}, updated_at = ?"
                    " WHERE insight_id = ?",
                    params,
                )
            row = conn.execute(
                "SELECT * FROM insights WHERE insight_id = ?", (insight_id,)
            ).fetchone()
            return _row_to_dict(row)

    def get_insight(self, insight_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM insights WHERE insight_id = ?", (insight_id,)
            ).fetchone()
        return _row_to_dict(row) if row is not None else None

    def latest_insight(self, inference_id: str, language: str) -> dict[str, Any] | None:
        """Newest insight row for (inference, language); the service compares identities."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM insights WHERE inference_id = ? AND language = ?"
                " ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (inference_id, language),
            ).fetchone()
        return _row_to_dict(row) if row is not None else None

    # -------------------------------------------------------- conversations
    def get_or_create_conversation(
        self, *, inference_id: str, slide_id: str, language: str
    ) -> dict[str, Any]:
        """The single conversation per (inference, language); random conv_ id."""
        now = _now()
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE inference_id = ? AND language = ?",
                (inference_id, language),
            ).fetchone()
            if row is not None:
                return _row_to_dict(row)
            conversation_id = "conv_" + uuid.uuid4().hex[:16]
            conn.execute(
                "INSERT INTO conversations (conversation_id, inference_id, slide_id,"
                " language, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (conversation_id, inference_id, slide_id, language, now, now),
            )
            row = conn.execute(
                "SELECT * FROM conversations WHERE conversation_id = ?", (conversation_id,)
            ).fetchone()
            return _row_to_dict(row)

    def find_conversation(self, inference_id: str, language: str) -> dict[str, Any] | None:
        """The single conversation for (inference, language), if one exists (D-30).

        Unlike :meth:`get_or_create_conversation` this never creates a row,
        so read paths (report selection, history) stay side-effect free.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE inference_id = ? AND language = ?",
                (inference_id, language),
            ).fetchone()
        return _row_to_dict(row) if row is not None else None

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE conversation_id = ?", (conversation_id,)
            ).fetchone()
        return _row_to_dict(row) if row is not None else None

    def delete_slide(self, slide_id: str) -> None:
        """Remove every insight, conversation (with its turns) and report of a deleted slide."""
        with self._transaction() as conn:
            for table in ("insights", "conversations", "reports"):
                conn.execute(f"DELETE FROM {table} WHERE slide_id = ?", (slide_id,))

    def delete_conversation(self, conversation_id: str) -> list[str]:
        """Delete a conversation and its turns (cascade); insights untouched (D-25).

        Returns the orphaned ``ans_`` ids: answers of deleted turns that no
        remaining turn references (callers clean their caches).
        """
        with self._transaction() as conn:
            rows = conn.execute(
                "SELECT answer_id FROM qa_turns WHERE conversation_id = ?", (conversation_id,)
            ).fetchall()
            deleted_answers = [row["answer_id"] for row in rows]
            conn.execute(
                "DELETE FROM conversations WHERE conversation_id = ?", (conversation_id,)
            )
            orphaned: list[str] = []
            for answer_id in deleted_answers:
                still = conn.execute(
                    "SELECT 1 FROM qa_turns WHERE answer_id = ? LIMIT 1", (answer_id,)
                ).fetchone()
                if still is None:
                    orphaned.append(answer_id)
            return orphaned

    # ---------------------------------------------------------------- turns
    def add_turn(
        self,
        *,
        qa_id: str,
        conversation_id: str,
        question_text: str,
        question_id_text: str,
        question_sha256: str,
        redactions: int,
        truncated: bool,
        sanitized_json: str,
        suggested_key: str | None,
        answer_id: str,
        route_category: str,
        route_urgent: bool,
        router_version: str,
        injection_flags_json: str,
        index_id: str | None,
        status: str,
        honesty_level: str,
        synthetic: bool = False,
        job_id: str | None = None,
        request_id: str | None = None,
        outcome: str | None = None,
        answer_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Append a turn with the next monotonic turn_index (UNIQUE enforced)."""
        now = _now()
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(turn_index), -1) AS top FROM qa_turns"
                " WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            turn_index = int(row["top"]) + 1
            finished_at = now if status == "completed" else None
            conn.execute(
                "INSERT INTO qa_turns (qa_id, conversation_id, turn_index, question_text,"
                " question_id_text, question_sha256, redactions, truncated, sanitized_json,"
                " suggested_key, answer_id, route_category, route_urgent, router_version,"
                " injection_flags_json, index_id, status, job_id, request_id, outcome,"
                " synthetic, honesty_level, answer_sha256, created_at, updated_at,"
                " finished_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?, ?, ?)",
                (
                    qa_id, conversation_id, turn_index, question_text, question_id_text,
                    question_sha256, int(redactions), int(bool(truncated)), sanitized_json,
                    suggested_key, answer_id, route_category, int(bool(route_urgent)),
                    router_version, injection_flags_json, index_id, status, job_id,
                    request_id, outcome, int(bool(synthetic)), honesty_level,
                    answer_sha256, now, now, finished_at,
                ),
            )
            row = conn.execute("SELECT * FROM qa_turns WHERE qa_id = ?", (qa_id,)).fetchone()
            return _row_to_dict(row)

    def get_turn(self, qa_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM qa_turns WHERE qa_id = ?", (qa_id,)).fetchone()
        return _row_to_dict(row) if row is not None else None

    def mark_turn(self, qa_id: str, **fields: Any) -> dict[str, Any] | None:
        """Update one turn's mutable columns (status/job_id for the running flip)."""
        allowed = {"status", "job_id"}
        updates = {key: value for key, value in fields.items() if key in allowed}
        now = _now()
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM qa_turns WHERE qa_id = ?", (qa_id,)).fetchone()
            if row is None:
                return None
            if updates:
                assignments = ", ".join(f"{key} = ?" for key in updates)
                params: list[Any] = list(updates.values())
                params.extend([now, qa_id])
                conn.execute(
                    f"UPDATE qa_turns SET {assignments}, updated_at = ? WHERE qa_id = ?",
                    params,
                )
            row = conn.execute("SELECT * FROM qa_turns WHERE qa_id = ?", (qa_id,)).fetchone()
            return _row_to_dict(row)

    def turns(self, conversation_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM qa_turns WHERE conversation_id = ? ORDER BY turn_index, rowid",
                (conversation_id,),
            ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def active_turn(self, conversation_id: str) -> dict[str, Any] | None:
        """The newest queued/running turn of a conversation, if any (D-29 cap)."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM qa_turns WHERE conversation_id = ?"
                " AND status IN ('queued', 'running')"
                " ORDER BY turn_index DESC, rowid DESC LIMIT 1",
                (conversation_id,),
            ).fetchone()
        return _row_to_dict(row) if row is not None else None

    def complete_turns_for_answer(self, answer_id: str, **fields: Any) -> int:
        """Complete every active turn sharing ``answer_id`` (dedup fan-out, D-29)."""
        return self._finish_turns_for_answer(answer_id, "completed", **fields)

    def fail_turns_for_answer(
        self, answer_id: str, error_code: str, error_message: str
    ) -> int:
        """Fail every active turn sharing ``answer_id``."""
        return self._finish_turns_for_answer(
            answer_id, "failed", error_code=error_code, error_message=error_message
        )

    def _finish_turns_for_answer(self, answer_id: str, status: str, **fields: Any) -> int:
        allowed = {
            "request_id", "outcome", "error_code", "error_message", "synthetic",
            "honesty_level", "answer_sha256", "job_id",
        }
        updates = {key: value for key, value in fields.items() if key in allowed}
        if "synthetic" in updates:
            updates["synthetic"] = int(bool(updates["synthetic"]))
        now = _now()
        with self._transaction() as conn:
            assignments = ", ".join(f"{key} = ?" for key in updates)
            prefix = f"{assignments}, " if assignments else ""
            cursor = conn.execute(
                f"UPDATE qa_turns SET {prefix}status = ?, finished_at = ?, updated_at = ?"
                " WHERE answer_id = ? AND status IN ('queued', 'running')",
                (*updates.values(), status, now, now, answer_id),
            )
            return cursor.rowcount

    # -------------------------------------------------------------- reports
    def insert_report(
        self,
        *,
        report_id: str,
        inference_id: str,
        slide_id: str,
        language: str,
        content_sha256: str,
        synthetic: bool,
        honesty_level: str,
        insight_id: str | None = None,
        insight_included: bool = False,
        qa_count: int = 0,
        job_id: str | None = None,
        stage: str | None = None,
    ) -> dict[str, Any]:
        """Insert a queued report row, or return the existing row for the id."""
        if REPORT_ID_PATTERN.fullmatch(report_id) is None:
            raise ValueError(f"invalid report id {report_id!r}.")
        if language not in ("en", "vi"):
            raise ValueError(f"language must be 'en' or 'vi', got {language!r}.")
        now = _now()
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT * FROM reports WHERE report_id = ?", (report_id,)
            ).fetchone()
            if row is not None:
                return _row_to_dict(row)
            conn.execute(
                "INSERT INTO reports (report_id, inference_id, slide_id, language,"
                " content_sha256, status, stage, job_id, insight_id, insight_included,"
                " qa_count, synthetic, honesty_level, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    report_id, inference_id, slide_id, language, content_sha256,
                    stage, job_id, insight_id, int(bool(insight_included)),
                    int(qa_count), int(bool(synthetic)), honesty_level, now, now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM reports WHERE report_id = ?", (report_id,)
            ).fetchone()
            return _row_to_dict(row)

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM reports WHERE report_id = ?", (report_id,)
            ).fetchone()
        return _row_to_dict(row) if row is not None else None

    def list_reports(
        self, inference_id: str, language: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Newest-first report history for one inference (D-56: capped at 50)."""
        with self._connect() as conn:
            if language is None:
                rows = conn.execute(
                    "SELECT * FROM reports WHERE inference_id = ?"
                    " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (inference_id, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM reports WHERE inference_id = ? AND language = ?"
                    " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (inference_id, language, int(limit)),
                ).fetchall()
        return [_row_to_dict(row) for row in rows]

    def set_report_status(self, report_id: str, status: str, **fields: Any) -> dict[str, Any] | None:
        """Update a report's status plus stage/job/error columns."""
        if status not in ("queued", "running", "completed", "failed"):
            raise ValueError(f"invalid report status {status!r}.")
        allowed = {"stage", "job_id", "error_code", "error_message"}
        updates = {key: value for key, value in fields.items() if key in allowed}
        now = _now()
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT * FROM reports WHERE report_id = ?", (report_id,)
            ).fetchone()
            if row is None:
                return None
            assignments = ", ".join(["status = ?"] + [f"{key} = ?" for key in updates])
            finished = ", finished_at = ?" if status in ("completed", "failed") else ""
            params: list[Any] = [status, *updates.values()]
            if finished:
                params.append(now)
            params.extend([now, report_id])
            conn.execute(
                f"UPDATE reports SET {assignments}{finished}, updated_at = ?"
                " WHERE report_id = ?",
                params,
            )
            row = conn.execute(
                "SELECT * FROM reports WHERE report_id = ?", (report_id,)
            ).fetchone()
            return _row_to_dict(row)

    def complete_report(
        self,
        report_id: str,
        *,
        pages: int,
        pdf_bytes: int,
        pdf_sha256: str,
        render_ms: int,
        renderer: str,
    ) -> dict[str, Any] | None:
        """Mark a report completed with its render measurements (D-43)."""
        now = _now()
        with self._transaction() as conn:
            row = conn.execute(
                "SELECT * FROM reports WHERE report_id = ?", (report_id,)
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE reports SET status = 'completed', pages = ?, pdf_bytes = ?,"
                " pdf_sha256 = ?, render_ms = ?, renderer = ?, finished_at = ?,"
                " updated_at = ? WHERE report_id = ?",
                (int(pages), int(pdf_bytes), pdf_sha256, int(render_ms), renderer, now, now, report_id),
            )
            row = conn.execute(
                "SELECT * FROM reports WHERE report_id = ?", (report_id,)
            ).fetchone()
            return _row_to_dict(row)

    def delete_report(self, report_id: str) -> bool:
        """Delete one report row; True when a row existed (D-56)."""
        with self._transaction() as conn:
            cursor = conn.execute("DELETE FROM reports WHERE report_id = ?", (report_id,))
            return cursor.rowcount > 0

    # -------------------------------------------------------------- pruning
    def referenced_index_ids(self) -> list[str]:
        """Every index id cited by stored insights and turns (D-25 prune hook)."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT index_id FROM insights WHERE index_id IS NOT NULL"
                " UNION SELECT DISTINCT index_id FROM qa_turns WHERE index_id IS NOT NULL"
            ).fetchall()
        return sorted(row["index_id"] for row in rows)

    def active_rows(self) -> dict[str, list[dict[str, Any]]]:
        """Every queued/running insight and turn (reconcile-on-read, D-26)."""
        with self._connect() as conn:
            insights = conn.execute(
                "SELECT * FROM insights WHERE status IN ('queued', 'running')"
                " ORDER BY created_at, rowid"
            ).fetchall()
            turns = conn.execute(
                "SELECT * FROM qa_turns WHERE status IN ('queued', 'running')"
                " ORDER BY created_at, rowid"
            ).fetchall()
        return {
            "insights": [_row_to_dict(row) for row in insights],
            "turns": [_row_to_dict(row) for row in turns],
        }

    @staticmethod
    def is_young_null_job_row(created_at: str, *, now: float | None = None) -> bool:
        """A NULL-job row younger than 30 s counts as pending, never missing (D-26).

        UTC stamps parse with ``calendar.timegm`` (``time.mktime`` misreads
        UTC under TZ+07; 14-01 deviation 4).
        """
        try:
            stamp = calendar.timegm(time.strptime(created_at, "%Y-%m-%dT%H:%M:%SZ"))
        except (ValueError, TypeError):
            return False
        moment = _utc_epoch() if now is None else now
        return 0.0 <= moment - stamp < YOUNG_ROW_PENDING_S
