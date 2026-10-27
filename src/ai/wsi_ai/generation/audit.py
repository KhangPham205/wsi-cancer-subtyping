"""Append-only generation audit store (D-53, D-54, D-55, SAFE-05).

:class:`AuditStore` opens ``<assistant_dir>/audit.sqlite3`` and copies the
:mod:`wsi_ai.workers.job_store` discipline: short-lived connections, WAL,
``busy_timeout=30000``, ``BEGIN IMMEDIATE`` for multi-row writes, and
parent-dir creation — so concurrent API and worker writers stay safe
(SAFE-05/adjacency).  Migrations run under ``PRAGMA user_version`` (v2);
a newer DB raises instead of being misread.

The three tables (``generation_requests``, ``generation_attempts``,
``filter_verdicts``) carry the locked D-54 columns plus the
``(inference_id, created_at)`` and ``(rule_id)`` indexes.  Triggers make
the store append-only: DELETE is rejected everywhere, a finished request
or attempt row is frozen, and verdict rows are never updated — a mutated
DB fails loudly instead of faking provenance.

Write protocol (D-55): ``begin_request`` once, then per attempt
``start_attempt`` → ``finish_attempt`` → ``record_verdicts``, then
``finish_request`` exactly once; a router answer uses
``record_router_answer`` instead (one zero-attempt refused transaction).
``finish_orphaned`` lets Phase 14 recovery close the running rows of one
job.  ``app_version`` comes from distribution metadata and ``git_commit``
from the env/``HEAD`` file (never a subprocess).  Raw LLM text is stored
only when ``store_raw`` is true and is read only by ``replay.py`` — never
by any API response path, which never reads this DB at all.

Only stdlib; importing this module must not import torch.
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import sqlite3
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from wsi_ai.generation.identity import new_generation_request_id
from wsi_ai.generation.safety.ruleset import RULESET_SHA256, RULESET_VERSION

__all__ = [
    "ATTEMPT_VERDICTS",
    "AUDIT_SCHEMA_VERSION",
    "AUDIT_USER_VERSION",
    "AuditError",
    "AuditStore",
    "map_decision_to_verdict",
]

#: The audit row-schema tag stored on every request row.
AUDIT_SCHEMA_VERSION = "audit/2"

#: The ``PRAGMA user_version`` this code reads and writes (D-53).
AUDIT_USER_VERSION = 2

#: The locked ``generation_attempts.verdict`` vocabulary (D-54): the
#: ``repair.decide`` outcome mapped onto storage (``accept`` → ``pass``,
#: ``accept_redacted`` → ``drop``; an accepted attempt that still applied
#: auto-fixes records ``auto_fixed`` — see :func:`map_decision_to_verdict`).
ATTEMPT_VERDICTS: tuple[str, ...] = ("pass", "auto_fixed", "repair", "drop", "fallback")

#: Outcome details for zero-attempt router answers (D-31, D-48).
ROUTER_OUTCOME_DETAILS: tuple[str, ...] = ("router_template", "urgent_template", "crisis_template")


class AuditError(Exception):
    """The audit DB is newer than this code, or a write broke the protocol."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS generation_requests (
    request_id         TEXT PRIMARY KEY,
    schema_version     TEXT NOT NULL,
    kind               TEXT NOT NULL CHECK (kind IN ('insight', 'followup')),
    answer_id          TEXT,
    job_id             TEXT,
    created_at         TEXT NOT NULL,
    finished_at        TEXT,
    status             TEXT NOT NULL CHECK (status IN ('running', 'completed', 'cancelled', 'error')),
    outcome            TEXT CHECK (outcome IN ('generated', 'repaired', 'fallback', 'refused')),
    outcome_detail     TEXT,
    output_language    TEXT CHECK (output_language IN ('en', 'vi')),
    slide_id           TEXT,
    inference_id       TEXT NOT NULL,
    model_id           TEXT NOT NULL,
    model_weights_sha256 TEXT,
    model_provenance   TEXT NOT NULL,
    honesty_level      TEXT NOT NULL,
    synthetic          INTEGER NOT NULL,
    task_id            TEXT NOT NULL,
    predicted_label    TEXT NOT NULL,
    model_confidence   REAL,
    calibrated         INTEGER,
    index_id           TEXT,
    kg_version         TEXT,
    qf_version         TEXT,
    retriever_version  TEXT,
    embedding_model_id TEXT,
    evidence_packs_sha256 TEXT,
    retrieved_json     TEXT NOT NULL DEFAULT '[]',
    dropped_json       TEXT,
    question_redacted  TEXT,
    question_sha256    TEXT,
    question_category  TEXT,
    suggested_key      TEXT,
    router_version     TEXT,
    route_json         TEXT,
    injection_flags_json TEXT,
    sanitizer_json     TEXT,
    prompt_set_version TEXT,
    prompt_set_sha256  TEXT,
    prompt_templates_json TEXT,
    system_prompt_sha256 TEXT,
    grounded_input_json TEXT,
    grounded_input_sha256 TEXT,
    glossary_version   TEXT,
    glossary_sha256    TEXT,
    texts_version      TEXT,
    texts_sha256       TEXT,
    ruleset_version    TEXT NOT NULL,
    ruleset_sha256     TEXT,
    schema_sha256      TEXT,
    identity_json      TEXT,
    provider           TEXT,
    llm_model_name     TEXT,
    llm_model_digest   TEXT,
    ollama_version     TEXT,
    params_json        TEXT,
    gpu_placement_json TEXT,
    n_attempts         INTEGER,
    n_repairs          INTEGER,
    final_output_json  TEXT,
    final_output_sha256 TEXT,
    latency_json       TEXT,
    app_version        TEXT,
    git_commit         TEXT,
    error_code         TEXT,
    error_message      TEXT
);
CREATE TABLE IF NOT EXISTS generation_attempts (
    request_id         TEXT NOT NULL,
    attempt            INTEGER NOT NULL,
    started_at         TEXT,
    finished_at        TEXT,
    messages_sha256    TEXT,
    raw_output_sha256  TEXT,
    raw_output_text    TEXT,
    done_reason        TEXT,
    prompt_eval_count  INTEGER,
    eval_count         INTEGER,
    first_chunk_ms     REAL,
    load_ms            REAL,
    prompt_eval_ms     REAL,
    eval_ms            REAL,
    total_ms           REAL,
    parse_ok           INTEGER,
    schema_ok          INTEGER,
    verdict            TEXT CHECK (verdict IN ('pass', 'auto_fixed', 'repair', 'drop', 'fallback')),
    decision_json      TEXT,
    PRIMARY KEY (request_id, attempt)
);
CREATE TABLE IF NOT EXISTS filter_verdicts (
    request_id         TEXT NOT NULL,
    attempt            INTEGER NOT NULL,
    seq                INTEGER NOT NULL,
    rule_id            TEXT NOT NULL,
    severity           TEXT NOT NULL CHECK (severity IN ('info', 'warn', 'violation')),
    action             TEXT NOT NULL CHECK (action IN ('log', 'auto_fix', 'repair', 'drop', 'redact', 'mask')),
    section            TEXT NOT NULL,
    sentence_index     INTEGER NOT NULL,
    lang               TEXT NOT NULL,
    matched_sha256     TEXT NOT NULL,
    matched_excerpt    TEXT NOT NULL,
    message_key        TEXT NOT NULL,
    created_at         TEXT NOT NULL,
    PRIMARY KEY (request_id, attempt, seq)
);
CREATE INDEX IF NOT EXISTS idx_gen_requests_inference ON generation_requests (inference_id, created_at);
CREATE INDEX IF NOT EXISTS idx_gen_verdicts_rule ON filter_verdicts (rule_id);
CREATE TRIGGER IF NOT EXISTS trg_gen_requests_no_delete
    BEFORE DELETE ON generation_requests
    BEGIN SELECT RAISE(ABORT, 'generation_requests is append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_gen_attempts_no_delete
    BEFORE DELETE ON generation_attempts
    BEGIN SELECT RAISE(ABORT, 'generation_attempts is append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_gen_verdicts_no_delete
    BEFORE DELETE ON filter_verdicts
    BEGIN SELECT RAISE(ABORT, 'filter_verdicts is append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_gen_requests_frozen
    BEFORE UPDATE ON generation_requests WHEN OLD.status != 'running'
    BEGIN SELECT RAISE(ABORT, 'generation_requests row is finalised'); END;
CREATE TRIGGER IF NOT EXISTS trg_gen_attempts_frozen
    BEFORE UPDATE ON generation_attempts WHEN OLD.finished_at IS NOT NULL
    BEGIN SELECT RAISE(ABORT, 'generation_attempts row is finished'); END;
CREATE TRIGGER IF NOT EXISTS trg_gen_verdicts_no_update
    BEFORE UPDATE ON filter_verdicts
    BEGIN SELECT RAISE(ABORT, 'filter_verdicts is append-only'); END;
"""

_REQUEST_JSON_COLUMNS = frozenset(
    {
        "retrieved_json",
        "dropped_json",
        "route_json",
        "injection_flags_json",
        "sanitizer_json",
        "prompt_templates_json",
        "grounded_input_json",
        "identity_json",
        "params_json",
        "gpu_placement_json",
        "final_output_json",
        "latency_json",
        "decision_json",
    }
)

_REQUIRED_BEGIN_FIELDS = (
    "kind",
    "inference_id",
    "model_id",
    "model_provenance",
    "honesty_level",
    "synthetic",
    "task_id",
    "predicted_label",
    "ruleset_version",
)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _app_version() -> str | None:
    """Distribution version of ``wsi-ai`` (None when uninstalled metadata is absent)."""
    try:
        return importlib.metadata.version("wsi-ai")
    except importlib.metadata.PackageNotFoundError:
        return None


def _git_commit() -> str | None:
    """Commit sha from the env or the ``.git/HEAD`` file (never a subprocess).

    The lookup anchors at this file's checkout and walks up, so it resolves
    the same sha for tmp-path test DBs as for the production DB.  Returns
    None when no sha resolves.
    """
    env = os.environ.get("WSI_GIT_COMMIT")
    if env and env.strip():
        return env.strip()
    current = Path(__file__).resolve().parent
    for _ in range(12):
        head = current / ".git" / "HEAD"
        if head.is_file():
            try:
                text = head.read_text(encoding="utf-8").strip()
            except OSError:
                return None
            if text.startswith("ref:"):
                ref = current / ".git" / text[4:].strip()
                try:
                    sha = ref.read_text(encoding="utf-8").strip().split()[0]
                except (OSError, IndexError):
                    return None
                return sha or None
            return text.split()[0] if text.split() else None
        parent = current.parent
        if parent == current:
            return None
        current = parent
    return None


def _dump_json(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def map_decision_to_verdict(decision: str, verdicts: Sequence[Any]) -> str:
    """Map a ``repair.decide`` outcome onto the locked attempt vocabulary (D-54).

    ``accept`` with no auto-fix verdict becomes ``pass``; ``accept`` over
    attempts that applied ``auto_fix`` verdicts becomes ``auto_fixed``;
    ``accept_redacted`` becomes ``drop``; ``repair``/``fallback`` pass
    through.  *verdicts* are engine verdicts (objects or mappings) carrying
    an ``action``.
    """
    if decision == "accept":
        for verdict in verdicts:
            action = verdict.get("action") if isinstance(verdict, Mapping) else getattr(verdict, "action", None)
            if action == "auto_fix":
                return "auto_fixed"
        return "pass"
    if decision == "accept_redacted":
        return "drop"
    if decision in ("repair", "fallback"):
        return decision
    raise ValueError(f"unknown repair decision {decision!r}.")


def _verdict_row(verdict: Any) -> dict[str, Any]:
    if isinstance(verdict, Mapping):
        get = verdict.get
        row = {
            "rule_id": get("rule_id"),
            "severity": get("severity"),
            "action": get("action"),
            "section": get("section"),
            "sentence_index": get("sentence_index"),
            "lang": get("lang"),
            "matched_sha256": get("matched_sha256"),
            "matched_excerpt": get("matched_excerpt"),
            "message_key": get("message_key"),
        }
    else:
        row = {
            "rule_id": getattr(verdict, "rule_id", None),
            "severity": getattr(verdict, "severity", None),
            "action": getattr(verdict, "action", None),
            "section": getattr(verdict, "section", None),
            "sentence_index": getattr(verdict, "sentence_index", None),
            "lang": getattr(verdict, "lang", None),
            "matched_sha256": getattr(verdict, "matched_sha256", None),
            "matched_excerpt": getattr(verdict, "matched_excerpt", None),
            "message_key": getattr(verdict, "message_key", None),
        }
    missing = sorted(key for key, value in row.items() if value is None and key != "message_key")
    if missing:
        raise AuditError(f"verdict is missing fields: {missing}.")
    for key in ("rule_id", "severity", "action", "section", "lang", "matched_sha256", "message_key"):
        if not isinstance(row[key], str) or not row[key]:
            raise AuditError(f"verdict field {key!r} must be a non-empty string.")
    if not isinstance(row["sentence_index"], int) or isinstance(row["sentence_index"], bool):
        raise AuditError("verdict field 'sentence_index' must be an int.")
    excerpt = str(row["matched_excerpt"])[:80]
    row["matched_excerpt"] = excerpt
    return row


class AuditStore:
    """Append-only generation audit over one SQLite file (D-53..D-55)."""

    def __init__(self, db_path: str | Path, *, store_raw: bool = True) -> None:
        self.db_path = Path(db_path)
        self.store_raw = bool(store_raw)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > AUDIT_USER_VERSION:
                raise AuditError(
                    f"audit DB {self.db_path} is version {version}, "
                    f"this code reads v{AUDIT_USER_VERSION} (newer-DB refusal)."
                )
            conn.executescript(_SCHEMA)
            conn.execute("BEGIN IMMEDIATE")
            try:
                # Re-read under the write lock: multiple processes can open the
                # same audit database while another process performs migration.
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                if version == 1:
                    self._migrate_v1(conn)
                if version < AUDIT_USER_VERSION:
                    conn.execute(f"PRAGMA user_version = {AUDIT_USER_VERSION}")
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    @staticmethod
    def _migrate_v1(conn: sqlite3.Connection) -> None:
        """Add evidence-screen actions without losing append-only audit rows."""
        sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'filter_verdicts'"
        ).fetchone()[0]
        old = "action IN ('log', 'auto_fix', 'repair', 'drop')"
        if old not in sql:
            raise AuditError("Unexpected v1 filter_verdicts schema; refusing migration.")
        sql = sql.replace("CREATE TABLE filter_verdicts", "CREATE TABLE filter_verdicts_v2", 1)
        sql = sql.replace(old, "action IN ('log', 'auto_fix', 'repair', 'drop', 'redact', 'mask')", 1)
        conn.execute(sql)
        conn.execute("INSERT INTO filter_verdicts_v2 SELECT * FROM filter_verdicts")
        conn.execute("DROP TRIGGER IF EXISTS trg_gen_verdicts_no_delete")
        conn.execute("DROP TRIGGER IF EXISTS trg_gen_verdicts_no_update")
        conn.execute("DROP TABLE filter_verdicts")
        conn.execute("ALTER TABLE filter_verdicts_v2 RENAME TO filter_verdicts")
        conn.execute("CREATE INDEX idx_gen_verdicts_rule ON filter_verdicts (rule_id)")
        conn.execute("CREATE TRIGGER trg_gen_verdicts_no_delete BEFORE DELETE ON filter_verdicts "
                     "BEGIN SELECT RAISE(ABORT, 'filter_verdicts is append-only'); END")
        conn.execute("CREATE TRIGGER trg_gen_verdicts_no_update BEFORE UPDATE ON filter_verdicts "
                     "BEGIN SELECT RAISE(ABORT, 'filter_verdicts is append-only'); END")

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

    # ------------------------------------------------------------------ write
    def begin_request(self, **fields: Any) -> str:
        """Open one ``running`` request row and return its id (D-55).

        Required: ``kind``, ``inference_id``, ``model_id``,
        ``model_provenance``, ``honesty_level``, ``synthetic``, ``task_id``,
        ``predicted_label``, ``ruleset_version``.  Mapping values for the
        ``*_json`` columns are serialised; ``request_id`` defaults to a new
        ``gen_`` id; ``app_version``/``git_commit`` provenance is filled in.
        """
        missing = [key for key in _REQUIRED_BEGIN_FIELDS if fields.get(key) is None]
        if missing:
            raise AuditError(f"begin_request is missing required fields: {missing}.")
        if fields["kind"] not in ("insight", "followup"):
            raise AuditError(f"kind must be 'insight' or 'followup', got {fields['kind']!r}.")
        request_id = fields.get("request_id") or new_generation_request_id()
        row: dict[str, Any] = {
            "request_id": request_id,
            "schema_version": fields.get("schema_version", AUDIT_SCHEMA_VERSION),
            "kind": fields["kind"],
            "status": "running",
            "created_at": fields.get("created_at", _now()),
            "retrieved_json": _dump_json(fields.get("retrieved_json", fields.get("retrieved", []))),
            "app_version": fields.get("app_version", _app_version()),
            "git_commit": fields.get("git_commit", _git_commit()),
        }
        passthrough = (
            "answer_id", "job_id", "finished_at", "outcome", "outcome_detail", "output_language",
            "slide_id", "inference_id", "model_id", "model_weights_sha256", "model_provenance",
            "honesty_level", "synthetic", "task_id", "predicted_label", "model_confidence",
            "calibrated", "index_id", "kg_version", "qf_version", "retriever_version",
            "embedding_model_id", "evidence_packs_sha256", "question_redacted", "question_sha256",
            "question_category", "suggested_key", "router_version", "prompt_set_version",
            "prompt_set_sha256", "system_prompt_sha256", "grounded_input_sha256",
            "glossary_version", "glossary_sha256", "texts_version", "texts_sha256",
            "ruleset_version", "ruleset_sha256", "schema_sha256", "provider", "llm_model_name",
            "llm_model_digest", "ollama_version", "n_attempts", "n_repairs",
            "final_output_sha256", "error_code", "error_message",
        )
        for key in passthrough:
            if fields.get(key) is not None:
                row[key] = fields[key]
        json_passthrough = (
            "dropped_json", "route_json", "injection_flags_json", "sanitizer_json",
            "prompt_templates_json", "grounded_input_json", "identity_json",
            "params_json", "gpu_placement_json", "final_output_json", "latency_json",
        )
        for key in json_passthrough:
            if fields.get(key) is not None:
                row[key] = _dump_json(fields[key])
        # Aliases without the _json suffix.
        aliases = {
            "retrieved": "retrieved_json",
            "dropped": "dropped_json",
            "route": "route_json",
            "injection_flags": "injection_flags_json",
            "sanitizer": "sanitizer_json",
            "prompt_templates": "prompt_templates_json",
            "grounded_input": "grounded_input_json",
            "identity": "identity_json",
            "params": "params_json",
            "gpu_placement": "gpu_placement_json",
            "final_output": "final_output_json",
            "latency": "latency_json",
        }
        for alias, column in aliases.items():
            if column not in row and fields.get(alias) is not None:
                row[column] = _dump_json(fields[alias])
        if isinstance(row.get("synthetic"), bool):
            row["synthetic"] = int(row["synthetic"])
        if isinstance(row.get("calibrated"), bool):
            row["calibrated"] = int(row["calibrated"])
        columns = ", ".join(row)
        with self._transaction() as conn:
            conn.execute(
                f"INSERT INTO generation_requests ({columns}) VALUES ({', '.join('?' for _ in row)})",
                tuple(row.values()),
            )
        return str(request_id)

    def start_attempt(
        self,
        *,
        request_id: str,
        attempt: int,
        messages_sha256: str | None = None,
        started_at: str | None = None,
    ) -> None:
        """Open one attempt row (D-55)."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO generation_attempts (request_id, attempt, started_at, messages_sha256)"
                " VALUES (?, ?, ?, ?)",
                (request_id, attempt, started_at or _now(), messages_sha256),
            )

    def finish_attempt(
        self,
        *,
        request_id: str,
        attempt: int,
        raw_output_text: str | None = None,
        raw_output_sha256: str | None = None,
        done_reason: str | None = None,
        prompt_eval_count: int | None = None,
        eval_count: int | None = None,
        first_chunk_ms: float | None = None,
        load_ms: float | None = None,
        prompt_eval_ms: float | None = None,
        eval_ms: float | None = None,
        total_ms: float | None = None,
        parse_ok: bool | None = None,
        schema_ok: bool | None = None,
        verdict: str | None = None,
        decision: Mapping[str, Any] | None = None,
        finished_at: str | None = None,
    ) -> None:
        """Close one attempt row (D-55).

        The raw text is stored only when this store was opened with
        ``store_raw=True``; its sha is always stored.  A second finish of
        the same row is refused by the frozen-row trigger.
        """
        if verdict is not None and verdict not in ATTEMPT_VERDICTS:
            raise AuditError(f"verdict must be one of {list(ATTEMPT_VERDICTS)}, got {verdict!r}.")
        stored_text = raw_output_text if self.store_raw else None
        with self._connect() as conn:
            conn.execute(
                "UPDATE generation_attempts SET finished_at = ?, raw_output_sha256 = ?,"
                " raw_output_text = ?, done_reason = ?, prompt_eval_count = ?, eval_count = ?,"
                " first_chunk_ms = ?, load_ms = ?, prompt_eval_ms = ?, eval_ms = ?, total_ms = ?,"
                " parse_ok = ?, schema_ok = ?, verdict = ?, decision_json = ?"
                " WHERE request_id = ? AND attempt = ?",
                (
                    finished_at or _now(),
                    raw_output_sha256,
                    stored_text,
                    done_reason,
                    prompt_eval_count,
                    eval_count,
                    first_chunk_ms,
                    load_ms,
                    prompt_eval_ms,
                    eval_ms,
                    total_ms,
                    None if parse_ok is None else int(bool(parse_ok)),
                    None if schema_ok is None else int(bool(schema_ok)),
                    verdict,
                    _dump_json(dict(decision) if decision is not None else None),
                    request_id,
                    attempt,
                ),
            )

    def record_verdicts(
        self, request_id: str, attempt: int, verdicts: Sequence[Any]
    ) -> int:
        """Append verdict rows keyed ``(request_id, attempt, seq)`` (D-55).

        ``attempt = -1`` holds input-side verdicts (``IN-*``, ``EV-*``,
        router).  ``action`` is always the rule's own action — never the
        repair decision, which lives on the attempt row.  Returns the row
        count.  Rows are stored in the given order (callers pass
        engine-ordered verdicts, so ``seq`` orders deterministically).
        """
        rows = [_verdict_row(verdict) for verdict in verdicts]
        if not rows:
            return 0
        created = _now()
        with self._transaction() as conn:
            start = conn.execute(
                "SELECT COALESCE(MAX(seq), -1) FROM filter_verdicts WHERE request_id = ? AND attempt = ?",
                (request_id, attempt),
            ).fetchone()[0] + 1
            for offset, row in enumerate(rows):
                conn.execute(
                    "INSERT INTO filter_verdicts (request_id, attempt, seq, rule_id, severity, action,"
                    " section, sentence_index, lang, matched_sha256, matched_excerpt, message_key,"
                    " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        request_id, attempt, start + offset, row["rule_id"], row["severity"],
                        row["action"], row["section"], row["sentence_index"], row["lang"],
                        row["matched_sha256"], row["matched_excerpt"], row["message_key"] or "",
                        created,
                    ),
                )
        return len(rows)

    def finish_request(
        self,
        *,
        request_id: str,
        status: str,
        outcome: str | None = None,
        outcome_detail: str | None = None,
        final_output: Mapping[str, Any] | None = None,
        n_attempts: int | None = None,
        n_repairs: int | None = None,
        latency: Mapping[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        finished_at: str | None = None,
    ) -> None:
        """Close one request row, exactly once (D-55).

        A second finish is refused by the finalised-row trigger.  Provider
        or precondition failures finish with ``status="error"`` (or
        ``"cancelled"``) and an ``error_code`` — no answer object is
        invented.  Raw LLM text never lands here (it lives only on the
        attempt rows).
        """
        if status not in ("completed", "cancelled", "error"):
            raise AuditError(f"status must be completed/cancelled/error, got {status!r}.")
        final_json = _dump_json(dict(final_output) if final_output is not None else None)
        import hashlib as _hashlib

        final_sha = _hashlib.sha256(final_json.encode("utf-8")).hexdigest() if final_json else None
        with self._connect() as conn:
            conn.execute(
                "UPDATE generation_requests SET status = ?, outcome = ?, outcome_detail = ?,"
                " final_output_json = ?, final_output_sha256 = ?, n_attempts = ?, n_repairs = ?,"
                " latency_json = ?, error_code = ?, error_message = ?, finished_at = ?"
                " WHERE request_id = ?",
                (
                    status, outcome, outcome_detail, final_json, final_sha, n_attempts, n_repairs,
                    _dump_json(dict(latency) if latency is not None else None),
                    error_code, error_message, finished_at or _now(), request_id,
                ),
            )

    def record_router_answer(
        self,
        *,
        request_id: str | None = None,
        answer: Any,
        sanitized: Any,
        decision: Any,
        inference_result: Mapping[str, Any],
        identity: Any,
        input_verdicts: Sequence[Any] = (),
        model_id: str | None = None,
        honesty_level: str | None = None,
        synthetic: bool | None = None,
        model_confidence: float | None = None,
        calibrated: bool | None = None,
        ruleset_version: str = RULESET_VERSION,
        ruleset_sha256: str = RULESET_SHA256,
        suggested_key: str | None = None,
    ) -> str:
        """Persist one terminal router answer with zero attempts (D-31, D-55).

        One ``BEGIN IMMEDIATE`` transaction writes the ``completed``/``refused``
        request row (``n_attempts = 0``) plus the attempt ``-1`` input
        verdicts.  ``outcome_detail`` maps the template: ``crisis_template``
        for self-harm, ``urgent_template`` for urgent-first or urgent-only,
        else ``router_template``.  Only the terminal preconditions apply
        (a completed inference plus the provenance gates) — no task or label
        checks, so safety templates are always available.
        """
        resolved_id = request_id or new_generation_request_id()
        answer_dict = answer if isinstance(answer, Mapping) else answer.model_dump(mode="json")
        template_key = (
            decision.get("template_key") if isinstance(decision, Mapping)
            else getattr(decision, "template_key", None)
        )
        urgent_first = (
            decision.get("urgent_first") if isinstance(decision, Mapping)
            else bool(getattr(decision, "urgent_first", False))
        )
        if template_key == "crisis.self_harm":
            outcome_detail = "crisis_template"
        elif urgent_first or template_key == "urgent_only":
            outcome_detail = "urgent_template"
        else:
            outcome_detail = "router_template"
        category = (
            decision.get("category") if isinstance(decision, Mapping)
            else getattr(decision, "category", None)
        )
        router_version = (
            decision.get("router_version") if isinstance(decision, Mapping)
            else getattr(decision, "router_version", None)
        )
        injection = (
            list(sanitized.get("injection_flags", ())) if isinstance(sanitized, Mapping)
            else list(getattr(sanitized, "injection_flags", ()) or ())
        )
        if isinstance(sanitized, Mapping):
            question_text = sanitized.get("text")
            question_sha = sanitized.get("raw_sha256")
            sanitizer = {
                "original_length": sanitized.get("original_length"),
                "truncated": sanitized.get("truncated"),
                "redactions": sanitized.get("redactions"),
                "redaction_kinds": list(sanitized.get("redaction_kinds", ()) or ()),
                "removed_special_tokens": list(sanitized.get("removed_special_tokens", ()) or ()),
            }
        else:
            question_text = getattr(sanitized, "text", None)
            question_sha = getattr(sanitized, "raw_sha256", None)
            sanitizer = {
                "original_length": getattr(sanitized, "original_length", None),
                "truncated": getattr(sanitized, "truncated", None),
                "redactions": getattr(sanitized, "redactions", None),
                "redaction_kinds": list(getattr(sanitized, "redaction_kinds", ()) or ()),
                "removed_special_tokens": list(getattr(sanitized, "removed_special_tokens", ()) or ()),
            }
        identity_dict = identity if isinstance(identity, Mapping) else identity.to_dict()
        resolved_model_id = model_id or inference_result.get("model_id")
        if resolved_model_id is None:
            raise AuditError("record_router_answer needs a model_id (param or inference_result).")
        if honesty_level is None or synthetic is None:
            raise AuditError("record_router_answer needs honesty_level and synthetic.")
        row: dict[str, Any] = {
            "request_id": resolved_id,
            "schema_version": AUDIT_SCHEMA_VERSION,
            "kind": "followup",
            "answer_id": answer_dict.get("answer_id"),
            "status": "completed",
            "outcome": "refused",
            "outcome_detail": outcome_detail,
            "output_language": answer_dict.get("language"),
            "created_at": _now(),
            "finished_at": _now(),
            "inference_id": inference_result.get("inference_id"),
            "model_id": resolved_model_id,
            "model_provenance": inference_result.get("model_provenance"),
            "honesty_level": honesty_level,
            "synthetic": int(bool(synthetic)),
            "task_id": inference_result.get("task_id", "terminal"),
            "predicted_label": inference_result.get("predicted_label", "terminal"),
            "model_confidence": model_confidence,
            "calibrated": None if calibrated is None else int(bool(calibrated)),
            "question_redacted": question_text,
            "question_sha256": question_sha,
            "question_category": category,
            "suggested_key": suggested_key,
            "router_version": router_version,
            "route_json": _dump_json(dict(decision) if isinstance(decision, Mapping) else decision.model_dump(mode="json")),
            "injection_flags_json": _dump_json(injection),
            "sanitizer_json": _dump_json(sanitizer),
            "ruleset_version": ruleset_version,
            "ruleset_sha256": ruleset_sha256,
            "identity_json": _dump_json(dict(identity_dict)),
            "final_output_json": _dump_json(dict(answer_dict)),
            "n_attempts": 0,
            "n_repairs": 0,
            "app_version": _app_version(),
            "git_commit": _git_commit(),
        }
        if row["inference_id"] is None or row["model_provenance"] is None:
            raise AuditError("record_router_answer needs inference_id and model_provenance.")
        import hashlib as _hashlib

        if row["final_output_json"] is not None:
            row["final_output_sha256"] = _hashlib.sha256(row["final_output_json"].encode("utf-8")).hexdigest()
        verdict_rows = [_verdict_row(verdict) for verdict in input_verdicts]
        with self._transaction() as conn:
            columns = ", ".join(row)
            conn.execute(
                f"INSERT INTO generation_requests ({columns}) VALUES ({', '.join('?' for _ in row)})",
                tuple(row.values()),
            )
            for seq, verdict in enumerate(verdict_rows):
                conn.execute(
                    "INSERT INTO filter_verdicts (request_id, attempt, seq, rule_id, severity, action,"
                    " section, sentence_index, lang, matched_sha256, matched_excerpt, message_key,"
                    " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        resolved_id, -1, seq, verdict["rule_id"], verdict["severity"],
                        verdict["action"], verdict["section"], verdict["sentence_index"],
                        verdict["lang"], verdict["matched_sha256"], verdict["matched_excerpt"],
                        verdict["message_key"] or "", _now(),
                    ),
                )
        return resolved_id

    #: Columns ``update_running`` may patch while a row is ``running`` (D-54).
    _UPDATABLE_COLUMNS = frozenset(
        {
            "answer_id", "outcome", "outcome_detail", "output_language", "slide_id",
            "model_id", "model_weights_sha256", "model_provenance", "honesty_level",
            "synthetic", "task_id", "predicted_label", "model_confidence", "calibrated",
            "index_id", "kg_version", "qf_version", "retriever_version", "embedding_model_id",
            "evidence_packs_sha256", "retrieved_json", "dropped_json", "question_redacted",
            "question_sha256", "question_category", "suggested_key", "router_version",
            "route_json", "injection_flags_json", "sanitizer_json", "prompt_set_version",
            "prompt_set_sha256", "prompt_templates_json", "system_prompt_sha256",
            "grounded_input_json", "grounded_input_sha256", "glossary_version", "glossary_sha256",
            "texts_version", "texts_sha256", "ruleset_version", "ruleset_sha256",
            "schema_sha256", "identity_json", "provider", "llm_model_name", "llm_model_digest",
            "ollama_version", "params_json", "gpu_placement_json", "n_attempts", "n_repairs",
            "app_version", "git_commit",
        }
    )

    def update_running(self, request_id: str, **fields: Any) -> None:
        """Patch a ``running`` row with mid-flow provenance (pipeline owner).

        The pipeline opens its row before verification but learns the
        provider identity, retrieval components, grounded input, schema and
        identity later; those land here.  The frozen-row trigger refuses the
        update once the row is finalised, and unknown columns or a missing
        row raise :class:`AuditError`.  Mapping values for ``*_json``
        columns (or their short aliases) are serialised as in
        :meth:`begin_request`.
        """
        if not fields:
            raise AuditError("update_running needs at least one field.")
        aliases = {
            "retrieved": "retrieved_json",
            "dropped": "dropped_json",
            "route": "route_json",
            "injection_flags": "injection_flags_json",
            "sanitizer": "sanitizer_json",
            "prompt_templates": "prompt_templates_json",
            "grounded_input": "grounded_input_json",
            "identity": "identity_json",
            "params": "params_json",
            "gpu_placement": "gpu_placement_json",
        }
        unknown = sorted(key for key in fields if aliases.get(key, key) not in self._UPDATABLE_COLUMNS)
        if unknown:
            raise AuditError(f"update_running refuses unknown columns: {unknown}.")
        assignments: dict[str, Any] = {}
        for key, value in fields.items():
            column = aliases.get(key, key)
            if column in _REQUEST_JSON_COLUMNS and not isinstance(value, str):
                value = _dump_json(value)
            if isinstance(value, bool) and column in ("synthetic", "calibrated"):
                value = int(value)
            assignments[column] = value
        clause = ", ".join(f"{column} = ?" for column in assignments)
        with self._connect() as conn:
            cursor = conn.execute(
                f"UPDATE generation_requests SET {clause} WHERE request_id = ? AND status = 'running'",
                (*assignments.values(), request_id),
            )
            if cursor.rowcount == 0:
                raise AuditError(f"update_running found no running row {request_id!r}.")

    def finish_orphaned(self, job_id: str, error_code: str, error_message: str | None = None) -> int:
        """Close every ``running`` row of *job_id* as ``error`` (D-55).

        Owned here for Phase 14 recovery: the frozen-row trigger allows the
        close exactly because the rows are still ``running``.  Returns the
        closed count.
        """
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE generation_requests SET status = 'error', error_code = ?, error_message = ?,"
                " finished_at = ? WHERE job_id = ? AND status = 'running'",
                (error_code, error_message, _now(), job_id),
            )
            return int(cursor.rowcount)

    # ------------------------------------------------------------------ reads
    def get_request(self, request_id: str) -> dict[str, Any] | None:
        """One request row with the ``*_json`` columns parsed (replay reader)."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM generation_requests WHERE request_id = ?", (request_id,)
            ).fetchone()
        if row is None:
            return None
        record = dict(row)
        for column in _REQUEST_JSON_COLUMNS:
            if record.get(column) is not None:
                try:
                    record[column] = json.loads(record[column])
                except ValueError:
                    pass
        return record

    def list_attempts(self, request_id: str) -> list[dict[str, Any]]:
        """Attempt rows in attempt order, ``decision_json`` parsed (replay reader)."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM generation_attempts WHERE request_id = ? ORDER BY attempt",
                (request_id,),
            ).fetchall()
        attempts = []
        for row in rows:
            record = dict(row)
            if record.get("decision_json") is not None:
                try:
                    record["decision_json"] = json.loads(record["decision_json"])
                except ValueError:
                    pass
            attempts.append(record)
        return attempts

    def list_verdicts(self, request_id: str, attempt: int | None = None) -> list[dict[str, Any]]:
        """Verdict rows in ``(attempt, seq)`` order, optionally for one attempt."""
        with self._connect() as conn:
            if attempt is None:
                rows = conn.execute(
                    "SELECT * FROM filter_verdicts WHERE request_id = ? ORDER BY attempt, seq",
                    (request_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM filter_verdicts WHERE request_id = ? AND attempt = ? ORDER BY seq",
                    (request_id, attempt),
                ).fetchall()
        return [dict(row) for row in rows]
