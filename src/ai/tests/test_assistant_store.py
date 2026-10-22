"""AssistantStore: migration, CRUD, cascade, patterns, no-raw schema (14-02 Task 2, D-21/D-22)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from wsi_ai.workers.assistant_store import (
    ANSWER_ID_PATTERN,
    ASSISTANT_USER_VERSION,
    CONVERSATION_ID_PATTERN,
    INSIGHT_ID_PATTERN,
    MIGRATIONS,
    QA_ID_PATTERN,
    REPORT_ID_PATTERN,
    AssistantStore,
    AssistantStoreVersionError,
)

_BANNED_COLUMN_FRAGMENTS = ("raw", "prompt", "messages", "spec", "path", "dir", "host", "pid")


def _store(tmp_path: Path) -> AssistantStore:
    return AssistantStore(tmp_path / "assistant.sqlite3")


def _insight_kwargs(insight_id: str = "ins_0123456789abcdef") -> dict:
    import hashlib

    identity = {"kind": "insight", "inference_id": "inf_0123456789abcdef"}
    return {
        "insight_id": insight_id,
        "inference_id": "inf_0123456789abcdef",
        "slide_id": "slide_0123456789abcd",
        "model_id": "model_test",
        "language": "en",
        "index_id": "idx_0123456789abcdef",
        "identity_json": json.dumps(identity),
        "honesty_level": "SYNTHETIC-TESTED",
        "synthetic": True,
    }


def test_fresh_db_migrates_to_v2(tmp_path):
    store = _store(tmp_path)
    with sqlite3.connect(str(store.db_path)) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    assert version == ASSISTANT_USER_VERSION == 2
    assert [version for version, _ddl in MIGRATIONS] == [1, 2]
    tables = {
        row[0]
        for row in sqlite3.connect(str(store.db_path))
        .execute("SELECT name FROM sqlite_master WHERE type='table'")
        .fetchall()
    }
    assert {"insights", "conversations", "qa_turns", "reports"} <= tables


def test_reopen_is_idempotent(tmp_path):
    first = _store(tmp_path)
    first.upsert_insight_queued(**_insight_kwargs())
    second = _store(tmp_path)
    row = second.get_insight("ins_0123456789abcdef")
    assert row is not None and row["status"] == "queued"


def test_newer_user_version_refused(tmp_path):
    path = tmp_path / "assistant.sqlite3"
    _store(tmp_path)
    with sqlite3.connect(str(path)) as conn:
        conn.execute("PRAGMA user_version = 99")
    with pytest.raises(AssistantStoreVersionError):
        AssistantStore(path)


def test_migration_v2_creates_reports_table_idempotently(tmp_path):
    """Phase 15 D-42: migration 2 creates the reports table, idempotently."""
    first = _store(tmp_path)
    first.insert_report(
        report_id="rep_0123456789abcdef",
        inference_id="inf_0123456789abcdef",
        slide_id="slide_0123456789abcd",
        language="en",
        content_sha256="0" * 64,
        synthetic=True,
        honesty_level="SYNTHETIC-TESTED",
    )
    second = _store(tmp_path)
    row = second.get_report("rep_0123456789abcdef")
    assert row is not None and row["status"] == "queued"
    # Re-insert is idempotent on the content-addressed id.
    again = second.insert_report(
        report_id="rep_0123456789abcdef",
        inference_id="inf_0123456789abcdef",
        slide_id="slide_0123456789abcd",
        language="en",
        content_sha256="0" * 64,
        synthetic=True,
        honesty_level="SYNTHETIC-TESTED",
    )
    assert again["report_id"] == "rep_0123456789abcdef"


def test_v1_rows_survive_migration_v2(tmp_path):
    """Phase 15 D-42: v1 insight/conversation/turn rows stay intact under v2."""
    store = _store(tmp_path)
    store.upsert_insight_queued(**_insight_kwargs())
    conv = store.get_or_create_conversation(
        inference_id="inf_0123456789abcdef", slide_id="slide_0123456789abcd", language="en"
    )
    assert conv["conversation_id"].startswith("conv_")
    reopened = _store(tmp_path)
    assert reopened.get_insight("ins_0123456789abcdef") is not None
    assert reopened.get_conversation(conv["conversation_id"]) is not None


def test_reports_dao_lifecycle(tmp_path):
    store = _store(tmp_path)
    assert store.get_report("rep_aaaaaaaaaaaaaaaa") is None
    row = store.insert_report(
        report_id="rep_aaaaaaaaaaaaaaaa",
        inference_id="inf_0123456789abcdef",
        slide_id="slide_0123456789abcd",
        language="vi",
        content_sha256="1" * 64,
        synthetic=False,
        honesty_level="TRAINED-ON-REAL",
        insight_id="ins_0123456789abcdef",
        insight_included=True,
        qa_count=2,
        job_id="job_0123456789abcdef",
        stage="rendering_pdf",
    )
    assert row["language"] == "vi" and row["qa_count"] == 2
    running = store.set_report_status("rep_aaaaaaaaaaaaaaaa", "running", stage="verifying")
    assert running is not None and running["status"] == "running"
    done = store.complete_report(
        "rep_aaaaaaaaaaaaaaaa", pages=5, pdf_bytes=1024, pdf_sha256="2" * 64,
        render_ms=1200, renderer="weasyprint",
    )
    assert done is not None and done["status"] == "completed" and done["pages"] == 5
    history = store.list_reports("inf_0123456789abcdef")
    assert [entry["report_id"] for entry in history] == ["rep_aaaaaaaaaaaaaaaa"]
    assert store.set_report_status("rep_missing00000000", "failed") is None
    with pytest.raises(ValueError):
        store.insert_report(
            report_id="bad-id", inference_id="inf_0123456789abcdef",
            slide_id="slide_0123456789abcd", language="en", content_sha256="0" * 64,
            synthetic=True, honesty_level="SYNTHETIC-TESTED",
        )
    with pytest.raises(ValueError):
        store.set_report_status("rep_aaaaaaaaaaaaaaaa", "bogus")
    assert REPORT_ID_PATTERN.fullmatch("rep_0123456789abcdef")
    assert not REPORT_ID_PATTERN.fullmatch("rep_SHORT")
    assert store.delete_report("rep_aaaaaaaaaaaaaaaa") is True
    assert store.get_report("rep_aaaaaaaaaaaaaaaa") is None
    assert store.delete_report("rep_aaaaaaaaaaaaaaaa") is False


def test_insight_state_transitions(tmp_path):
    store = _store(tmp_path)
    row = store.upsert_insight_queued(**_insight_kwargs())
    assert row["status"] == "queued"
    # Upsert is idempotent on the deterministic id.
    again = store.upsert_insight_queued(**_insight_kwargs())
    assert again["insight_id"] == row["insight_id"]
    running = store.mark_insight(row["insight_id"], status="running", job_id="job_1")
    assert running["status"] == "running" and running["job_id"] == "job_1"
    done = store.mark_insight(
        row["insight_id"], status="completed", request_id="gen_1",
        outcome="generated", honesty_level="SYNTHETIC-TESTED", answer_sha256="a" * 64,
    )
    assert done["status"] == "completed" and done["finished_at"]
    latest = store.latest_insight("inf_0123456789abcdef", "en")
    assert latest is not None and latest["insight_id"] == row["insight_id"]
    assert store.latest_insight("inf_0123456789abcdef", "vi") is None


def test_conversation_uniqueness(tmp_path):
    store = _store(tmp_path)
    first = store.get_or_create_conversation(
        inference_id="inf_0123456789abcdef", slide_id="slide_0123456789abcd", language="en"
    )
    assert CONVERSATION_ID_PATTERN.fullmatch(first["conversation_id"])
    second = store.get_or_create_conversation(
        inference_id="inf_0123456789abcdef", slide_id="slide_0123456789abcd", language="en"
    )
    assert second["conversation_id"] == first["conversation_id"]
    other = store.get_or_create_conversation(
        inference_id="inf_0123456789abcdef", slide_id="slide_0123456789abcd", language="vi"
    )
    assert other["conversation_id"] != first["conversation_id"]


def _sanitized_payload() -> dict:
    from wsi_ai.generation.sanitize import sanitize_question

    sq = sanitize_question("What tests might the doctor recommend?")
    return {
        "question_text": sq.text,
        "question_id_text": sq.id_text,
        "question_sha256": sq.raw_sha256,
        "redactions": sq.redactions,
        "truncated": sq.truncated,
        "sanitized_json": sq.model_dump_json(),
        "injection_flags": list(sq.injection_flags),
    }


def _add_turn(store: AssistantStore, conversation_id: str, answer_id: str, **overrides) -> dict:
    payload = _sanitized_payload()
    params = {
        "qa_id": "qa_1111111111111111",
        "conversation_id": conversation_id,
        "suggested_key": None,
        "answer_id": answer_id,
        "route_category": "tests",
        "route_urgent": False,
        "router_version": "router-1.0.0",
        "injection_flags_json": json.dumps(payload.pop("injection_flags")),
        "index_id": "idx_0123456789abcdef",
        "status": "queued",
        "honesty_level": "SYNTHETIC-TESTED",
        **payload,
    }
    params.update(overrides)
    return store.add_turn(**params)


def test_turn_monotonicity_and_limit_shape(tmp_path):
    store = _store(tmp_path)
    conv = store.get_or_create_conversation(
        inference_id="inf_0123456789abcdef", slide_id="slide_0123456789abcd", language="en"
    )
    first = _add_turn(store, conv["conversation_id"], "ans_aaaaaaaaaaaaaaaa", qa_id="qa_aaaaaaaaaaaaaaaa")
    second = _add_turn(store, conv["conversation_id"], "ans_bbbbbbbbbbbbbbbb", qa_id="qa_bbbbbbbbbbbbbbbb")
    assert (first["turn_index"], second["turn_index"]) == (0, 1)
    assert QA_ID_PATTERN.fullmatch(first["qa_id"])
    assert [turn["turn_index"] for turn in store.turns(conv["conversation_id"])] == [0, 1]
    assert store.active_turn(conv["conversation_id"])["qa_id"] == "qa_bbbbbbbbbbbbbbbb"
    # Completing every turn sharing one answer id fans out; the other stays active.
    assert store.complete_turns_for_answer(
        "ans_aaaaaaaaaaaaaaaa", request_id="gen_1", outcome="generated",
        honesty_level="SYNTHETIC-TESTED", answer_sha256="b" * 64,
    ) == 1
    assert store.get_turn("qa_aaaaaaaaaaaaaaaa")["status"] == "completed"
    assert store.get_turn("qa_aaaaaaaaaaaaaaaa")["finished_at"]
    assert store.active_turn(conv["conversation_id"])["qa_id"] == "qa_bbbbbbbbbbbbbbbb"
    assert store.fail_turns_for_answer("ans_bbbbbbbbbbbbbbbb", "llm_timeout", "timed out") == 1
    assert store.get_turn("qa_bbbbbbbbbbbbbbbb")["error_code"] == "llm_timeout"


def test_delete_cascade_with_orphans(tmp_path):
    store = _store(tmp_path)
    conv = store.get_or_create_conversation(
        inference_id="inf_0123456789abcdef", slide_id="slide_0123456789abcd", language="en"
    )
    other = store.get_or_create_conversation(
        inference_id="inf_aaaaaaaaaaaaaaaa", slide_id="slide_0123456789abcd", language="en"
    )
    shared = "ans_cccccccccccccccc"
    _add_turn(store, conv["conversation_id"], shared, qa_id="qa_cccccccccccccccc")
    _add_turn(store, conv["conversation_id"], "ans_dddddddddddddddd", qa_id="qa_dddddddddddddddd")
    _add_turn(store, other["conversation_id"], shared, qa_id="qa_eeeeeeeeeeeeeeee")
    store.upsert_insight_queued(**_insight_kwargs())
    orphaned = store.delete_conversation(conv["conversation_id"])
    # The private answer is orphaned; the shared one still has a live turn.
    assert orphaned == ["ans_dddddddddddddddd"]
    assert store.get_conversation(conv["conversation_id"]) is None
    assert store.turns(conv["conversation_id"]) == []
    assert len(store.turns(other["conversation_id"])) == 1
    # Insights are untouched by conversation deletes.
    assert store.get_insight("ins_0123456789abcdef") is not None


def test_referenced_index_ids(tmp_path):
    store = _store(tmp_path)
    assert store.referenced_index_ids() == []
    store.upsert_insight_queued(**_insight_kwargs())
    conv = store.get_or_create_conversation(
        inference_id="inf_0123456789abcdef", slide_id="slide_0123456789abcd", language="en"
    )
    _add_turn(store, conv["conversation_id"], "ans_ffffffffffffffff", qa_id="qa_ffffffffffffffff")
    assert store.referenced_index_ids() == ["idx_0123456789abcdef"]


def test_id_patterns(tmp_path):
    assert INSIGHT_ID_PATTERN.fullmatch("ins_0123456789abcdef")
    assert ANSWER_ID_PATTERN.fullmatch("ans_0123456789abcdef")
    assert not INSIGHT_ID_PATTERN.fullmatch("ans_0123456789abcdef")
    assert not QA_ID_PATTERN.fullmatch("qa_SHORT")
    assert not CONVERSATION_ID_PATTERN.fullmatch("../escape")


def test_schema_holds_no_raw_column(tmp_path):
    """No raw/prompt/spec/path/host/pid column anywhere (triple no-raw guarantee)."""
    store = _store(tmp_path)
    with sqlite3.connect(str(store.db_path)) as conn:
        for table in ("insights", "conversations", "qa_turns", "reports"):
            columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]
            for column in columns:
                lowered = column.lower()
                assert not any(
                    fragment in lowered for fragment in _BANNED_COLUMN_FRAGMENTS
                ), (table, column)


def test_sanitiser_round_trip_from_turn(tmp_path):
    """The worker rebuilds the exact SanitizedQuestion from sanitized_json (R-35)."""
    from wsi_ai.generation.contracts import SanitizedQuestion

    store = _store(tmp_path)
    conv = store.get_or_create_conversation(
        inference_id="inf_0123456789abcdef", slide_id="slide_0123456789abcd", language="en"
    )
    turn = _add_turn(store, conv["conversation_id"], "ans_1111111111111111", qa_id="qa_1111111111111111")
    rebuilt = SanitizedQuestion(**json.loads(turn["sanitized_json"]))
    assert rebuilt.text == turn["question_text"]
    assert rebuilt.id_text == turn["question_id_text"]
    assert rebuilt.raw_sha256 == turn["question_sha256"]
    assert "raw" not in turn["sanitized_json"].lower().replace("raw_sha256", "")


def test_active_rows_and_young_null_job_pending(tmp_path):
    store = _store(tmp_path)
    store.upsert_insight_queued(**_insight_kwargs())
    active = store.active_rows()
    assert [row["insight_id"] for row in active["insights"]] == ["ins_0123456789abcdef"]
    assert active["turns"] == []
    row = active["insights"][0]
    assert row["job_id"] is None
    assert AssistantStore.is_young_null_job_row(row["created_at"]) is True
    assert AssistantStore.is_young_null_job_row("2000-01-01T00:00:00Z") is False
    assert AssistantStore.is_young_null_job_row("not-a-stamp") is False
