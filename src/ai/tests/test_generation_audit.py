"""Append-only audit store with the locked schema (D-53, D-54, D-55, SAFE-05).

Synthetic-honesty note: every row here is written to a tmp-path SQLite
file (never the real ``data/assistant`` tree — the R-40 session guard
fails the run otherwise) with static fixture values and scripted engine
verdicts.  These tests prove the schema version, the append-only
triggers, finalised-row immutability, raw-text gating, two-process writer
safety, zero-attempt router rows, engine-action storage, provenance
presence, orphaned-row scoping, and gate recording.  They assert nothing
about model quality, retrieval quality, runtime speed, or any performance
claim, and must never be cited as performance evidence.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from wsi_ai.generation.answer_contract import (
    AnswerContract,
    GroundingCounts,
    Provenance,
    SafetyBlock,
)
from wsi_ai.generation.audit import (
    ATTEMPT_VERDICTS,
    AUDIT_USER_VERSION,
    AuditError,
    AuditStore,
    map_decision_to_verdict,
)
from wsi_ai.generation.contracts import (
    ClassEntry,
    EvidenceItem,
    EvidenceSource,
    GroundedInput,
    ModelOutputBlock,
    RouteDecision,
    SanitizedQuestion,
    TaskBlock,
)
from wsi_ai.generation.glossary import load_glossary
from wsi_ai.generation.identity import components_for
from wsi_ai.generation.prompt_builder import PROMPT_SET_SHA256, PROMPT_SET_VERSION
from wsi_ai.generation.replay import AttemptReplay, ReplayError, replay_request
from wsi_ai.generation.safety.engine import SafetyEngine
from wsi_ai.generation.safety.repair import decide
from wsi_ai.generation.safety.ruleset import RULESET_SHA256
from wsi_ai.generation.safety_texts import load_text_set

ENGINE = SafetyEngine()
INF_ID = "inf_0123456789abcdef"

CLEAN_SENTENCE = "The summary notes the finding described in the cited evidence."
M1_SENTENCE = "The method notes its scope in the model record."
DOSE_SENTENCE = "Take 200 mg twice a day for relief."


def _store(tmp_path: Path, **kwargs: Any) -> AuditStore:
    return AuditStore(tmp_path / "audit.sqlite3", **kwargs)


def _begin_fields(**overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "kind": "insight",
        "inference_id": INF_ID,
        "model_id": "test_model",
        "model_provenance": "trained_on_labeled_data",
        "honesty_level": "TRAINED-ON-REAL",
        "synthetic": False,
        "task_id": "tcga_nsclc_luad_lusc",
        "predicted_label": "LUAD",
        "ruleset_version": "rules_v1",
        "output_language": "en",
    }
    fields.update(overrides)
    return fields


def _evidence(text: str = CLEAN_SENTENCE, cite_id: str = "E1") -> EvidenceItem:
    return EvidenceItem(
        cite_id=cite_id,
        text=text,
        source=EvidenceSource(
            source_id="nci_lung",
            title="Lung cancer guideline",
            publisher="NCI",
            publication_year=2024,
            section="Overview",
            guideline_context="Screening guidance",
            doc_id="doc_" + "a" * 16,
            language="en",
        ),
    )


def _grounded() -> GroundedInput:
    return GroundedInput(
        schema_version="grounded_input/1",
        request_kind="insight",
        output_language="en",
        task=TaskBlock(
            task_id="tcga_nsclc_luad_lusc",
            class_list=(
                ClassEntry(label="LUAD", name_en="Adenocarcinoma", name_vi="Ung thư biểu mô tuyến"),
                ClassEntry(label="LUSC", name_en="Squamous cell carcinoma", name_vi="Ung thư biểu mô vảy"),
            ),
            scope="Screening support",
        ),
        model_output=ModelOutputBlock(
            cite_id="M1",
            predicted_label="LUAD",
            model_confidence=0.87,
            model_confidence_meaning="A model score",
            calibrated=False,
            model_provenance="trained_on_labeled_data",
            honesty_level="TRAINED-ON-REAL",
            encoder_note="ImageNet encoders",
            heatmap_note="Heatmap note",
        ),
        evidence=[_evidence()],
        kg_facts=[],
        question=None,
        glossary_version="gloss_v1",
    )


def _insight_raw(sentences: tuple[tuple[str, list[str]], ...] = ((CLEAN_SENTENCE, ["E1"]),)) -> str:
    summary = [{"text": text, "cites": cites} for text, cites in sentences[:2]]
    rest = [{"text": text, "cites": cites} for text, cites in sentences[2:4]] or [
        {"text": CLEAN_SENTENCE, "cites": ["E1"]}
    ]
    return json.dumps(
        {
            "language": "en",
            "screening_summary": summary,
            "what_typically_happens_next": [summary[0], *rest][:5],
            "suggested_specialists": ["pathologist"],
            "specialist_rationale": [],
            "limitations": [{"text": M1_SENTENCE, "cites": ["M1"]}],
        },
        ensure_ascii=False,
    )


def _sanitized(**overrides: Any) -> SanitizedQuestion:
    fields: dict[str, Any] = {
        "text": "can you prescribe a dose",
        "id_text": "can you prescribe a dose",
        "raw_sha256": "a" * 64,
        "original_length": 24,
        "truncated": False,
        "redactions": 0,
    }
    fields.update(overrides)
    return SanitizedQuestion(**fields)


def _decision(category: str, template: str, urgent: bool) -> RouteDecision:
    return RouteDecision(
        category=category,
        secondary=None,
        terminal=True,
        urgent_first=urgent,
        template_key=template,
        matched_rules=(category,),
        router_version="router-1.0.0",
    )


def _router_contract(answer_id: str, detail: str) -> AnswerContract:
    return AnswerContract(
        answer_id=answer_id,
        kind="followup",
        language="en",
        language_review=None,
        outcome="refused",
        outcome_detail=detail,
        synthetic=False,
        question=None,
        blocks=[
            {
                "block_id": "b00-disclaimer",
                "type": "paragraph",
                "role": "disclaimer",
                "owner": "code",
                "segments": [{"text": "Screening support only."}],
            }
        ],
        evidence=[],
        safety=SafetyBlock(),
        grounding=GroundingCounts(
            sentences_total=0,
            sentences_cited=0,
            sentences_dropped=0,
            citation_validation="not_applicable",
            numbers_checked=0,
            numbers_grounded=0,
            glossary_terms_checked=0,
            glossary_terms_grounded=0,
        ),
        provenance=Provenance(),
    )


def _terminal_identity():
    return components_for(
        "followup",
        inference_id=INF_ID,
        language="en",
        synthetic=False,
        texts=load_text_set(),
        question_id_text="can you prescribe a dose",
        router_terminal=True,
    )


# ------------------------------------------------------------ schema (D-54)


def test_schema_version_tables_and_indexes(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with sqlite3.connect(str(store.db_path)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == AUDIT_USER_VERSION
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    assert {"generation_requests", "generation_attempts", "filter_verdicts"} <= tables
    with sqlite3.connect(str(store.db_path)) as conn:
        request_cols = {row[1] for row in conn.execute("PRAGMA table_info(generation_requests)")}
        attempt_cols = {row[1] for row in conn.execute("PRAGMA table_info(generation_attempts)")}
        verdict_cols = {row[1] for row in conn.execute("PRAGMA table_info(filter_verdicts)")}
        indexes = {row[1] for row in conn.execute("SELECT type, name FROM sqlite_master WHERE type = 'index'")}
    for column in (
        "request_id", "kind", "answer_id", "job_id", "status", "outcome", "outcome_detail",
        "output_language", "slide_id", "inference_id", "model_id", "model_weights_sha256",
        "model_provenance", "honesty_level", "synthetic", "task_id", "predicted_label",
        "model_confidence", "calibrated", "index_id", "kg_version", "qf_version",
        "retriever_version", "embedding_model_id", "evidence_packs_sha256", "retrieved_json",
        "dropped_json", "question_redacted", "question_sha256", "question_category",
        "suggested_key", "router_version", "route_json", "injection_flags_json", "sanitizer_json",
        "prompt_set_version", "prompt_set_sha256", "prompt_templates_json", "system_prompt_sha256",
        "grounded_input_json", "grounded_input_sha256", "glossary_version", "glossary_sha256",
        "texts_version", "texts_sha256", "ruleset_version", "ruleset_sha256", "schema_sha256",
        "identity_json", "provider", "llm_model_name", "llm_model_digest", "ollama_version",
        "params_json", "gpu_placement_json", "n_attempts", "n_repairs", "final_output_json",
        "final_output_sha256", "latency_json", "app_version", "git_commit", "error_code",
        "error_message",
    ):
        assert column in request_cols, column
    for column in (
        "request_id", "attempt", "started_at", "finished_at", "messages_sha256",
        "raw_output_sha256", "raw_output_text", "done_reason", "prompt_eval_count", "eval_count",
        "first_chunk_ms", "load_ms", "prompt_eval_ms", "eval_ms", "total_ms", "parse_ok",
        "schema_ok", "verdict", "decision_json",
    ):
        assert column in attempt_cols, column
    for column in (
        "request_id", "attempt", "seq", "rule_id", "severity", "action", "section",
        "sentence_index", "lang", "matched_sha256", "matched_excerpt", "message_key", "created_at",
    ):
        assert column in verdict_cols, column
    assert "idx_gen_requests_inference" in indexes
    assert "idx_gen_verdicts_rule" in indexes


def test_newer_db_refused(tmp_path: Path) -> None:
    db_path = tmp_path / "audit.sqlite3"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("PRAGMA user_version = 99")
    with pytest.raises(AuditError, match="newer"):
        AuditStore(db_path)


def test_begin_request_requires_locked_fields(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(AuditError):
        store.begin_request(kind="insight")
    request_id = store.begin_request(**_begin_fields())
    assert request_id.startswith("gen_")
    record = store.get_request(request_id)
    assert record is not None and record["status"] == "running"
    assert record["schema_version"] == "audit/2"


def test_v1_migration_preserves_verdicts_and_accepts_evidence_actions(tmp_path: Path) -> None:
    from wsi_ai.generation.audit import _SCHEMA

    db_path = tmp_path / "audit.sqlite3"
    v1_schema = _SCHEMA.replace("'log', 'auto_fix', 'repair', 'drop', 'redact', 'mask'", "'log', 'auto_fix', 'repair', 'drop'")
    with sqlite3.connect(db_path) as conn:
        conn.executescript(v1_schema)
        conn.execute("PRAGMA user_version = 1")
        conn.execute("INSERT INTO filter_verdicts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     ("old", -1, 0, "EV-INJ-01", "warn", "drop", "evidence", -1, "en", "a" * 64, "", "removed", "time"))
    store = AuditStore(db_path)
    assert store.list_verdicts("old")[0]["action"] == "drop"
    request_id = store.begin_request(**_begin_fields())
    for action in ("redact", "mask"):
        store.record_verdicts(request_id, -1, [{"rule_id": "EV-TEST", "severity": "warn", "action": action,
            "section": "evidence", "sentence_index": -1, "lang": "en", "matched_sha256": "b" * 64,
            "matched_excerpt": "", "message_key": "screened"}])
    assert [row["action"] for row in store.list_verdicts(request_id)] == ["redact", "mask"]
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("DELETE FROM filter_verdicts WHERE request_id = 'old'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("UPDATE filter_verdicts SET action = 'mask' WHERE request_id = 'old'")
    assert AuditStore(db_path).list_verdicts("old")[0]["action"] == "drop"


# ------------------------------------------------- append-only triggers (D-54)


def _full_request(store: AuditStore) -> str:
    request_id = store.begin_request(**_begin_fields())
    store.start_attempt(request_id=request_id, attempt=0)
    store.finish_attempt(request_id=request_id, attempt=0, done_reason="stop", verdict="pass")
    check = ENGINE.check(
        _insight_raw(((DOSE_SENTENCE, ["E1"]),)),
        _grounded(),
        kind="insight",
        done_reason="stop",
        route=None,
    )
    assert check.verdicts, "fixture must seed at least one verdict row"
    store.record_verdicts(request_id, 0, check.verdicts)
    store.finish_request(request_id=request_id, status="completed", outcome="generated", outcome_detail="clean")
    return request_id


def test_delete_rejected_on_all_tables(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request_id = _full_request(store)
    with sqlite3.connect(str(store.db_path)) as conn:
        for table in ("generation_requests", "generation_attempts", "filter_verdicts"):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                conn.execute(f"DELETE FROM {table}")
    assert store.get_request(request_id) is not None
    assert len(store.list_attempts(request_id)) == 1
    assert len(store.list_verdicts(request_id)) >= 0


def test_finalised_request_immutable(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request_id = _full_request(store)
    with sqlite3.connect(str(store.db_path)) as conn:
        with pytest.raises(sqlite3.IntegrityError, match="finalised"):
            conn.execute(
                "UPDATE generation_requests SET outcome_detail = 'edited' WHERE request_id = ?",
                (request_id,),
            )
    # A second finish is refused by the same trigger.
    with pytest.raises(sqlite3.IntegrityError):
        store.finish_request(request_id=request_id, status="completed", outcome="generated")


def test_finished_attempt_immutable(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request_id = store.begin_request(**_begin_fields())
    store.start_attempt(request_id=request_id, attempt=0)
    store.finish_attempt(request_id=request_id, attempt=0, done_reason="stop", verdict="pass")
    with sqlite3.connect(str(store.db_path)) as conn:
        with pytest.raises(sqlite3.IntegrityError, match="finished"):
            conn.execute(
                "UPDATE generation_attempts SET done_reason = 'edited'"
                " WHERE request_id = ? AND attempt = 0",
                (request_id,),
            )


def test_verdict_update_rejected(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request_id = store.begin_request(**_begin_fields())
    check = ENGINE.check(
        _insight_raw(((DOSE_SENTENCE, ["E1"]),)),
        _grounded(),
        kind="insight",
        done_reason="stop",
        route=None,
    )
    assert check.verdicts, "fixture must seed at least one verdict row"
    store.record_verdicts(request_id, -1, check.verdicts)
    with sqlite3.connect(str(store.db_path)) as conn:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute(
                "UPDATE filter_verdicts SET message_key = 'edited' WHERE request_id = ?",
                (request_id,),
            )


def test_attempt_verdict_vocabulary_locked() -> None:
    assert tuple(ATTEMPT_VERDICTS) == ("pass", "auto_fixed", "repair", "drop", "fallback")


def test_map_decision_to_verdict() -> None:
    assert map_decision_to_verdict("accept", []) == "pass"
    assert map_decision_to_verdict("repair", []) == "repair"
    assert map_decision_to_verdict("fallback", []) == "fallback"
    assert map_decision_to_verdict("accept_redacted", []) == "drop"
    auto = [{"action": "auto_fix"}, {"action": "log"}]
    assert map_decision_to_verdict("accept", auto) == "auto_fixed"
    with pytest.raises(ValueError):
        map_decision_to_verdict("invented", [])


# ------------------------------------------------------------- raw gating (D-55)


def test_raw_text_stored_only_when_enabled(tmp_path: Path) -> None:
    raw = _insight_raw()
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    gated = _store(tmp_path / "gated", store_raw=False)
    request_id = gated.begin_request(**_begin_fields())
    gated.start_attempt(request_id=request_id, attempt=0)
    gated.finish_attempt(
        request_id=request_id, attempt=0, raw_output_text=raw,
        raw_output_sha256=digest, done_reason="stop", verdict="pass",
    )
    (attempt,) = gated.list_attempts(request_id)
    assert attempt["raw_output_text"] is None
    assert attempt["raw_output_sha256"] == digest

    open_store = _store(tmp_path / "open", store_raw=True)
    request_id = open_store.begin_request(**_begin_fields())
    open_store.start_attempt(request_id=request_id, attempt=0)
    open_store.finish_attempt(
        request_id=request_id, attempt=0, raw_output_text=raw,
        raw_output_sha256=digest, done_reason="stop", verdict="pass",
    )
    (attempt,) = open_store.list_attempts(request_id)
    assert attempt["raw_output_text"] == raw


# ------------------------------------------------- two-process writers (SAFE-05)


def _writer_worker(db_path: str, worker: int, count: int) -> None:
    store = AuditStore(db_path)
    for index in range(count):
        request_id = store.begin_request(
            **_begin_fields(job_id=f"job_{worker}", inference_id=f"inf_{worker:02x}{index:014x}"),
        )
        store.start_attempt(request_id=request_id, attempt=0)
        store.finish_attempt(request_id=request_id, attempt=0, done_reason="stop", verdict="pass")
        check = ENGINE.check(_insight_raw(), _grounded(), kind="insight", done_reason="stop", route=None)
        store.record_verdicts(request_id, 0, check.verdicts)
        store.finish_request(request_id=request_id, status="completed", outcome="generated")


def test_two_process_writers_stay_safe(tmp_path: Path) -> None:
    import multiprocessing as mp

    db_path = str(tmp_path / "audit.sqlite3")
    _store(tmp_path)  # create schema in the parent first
    count = 6
    with mp.get_context("fork").Pool(2) as pool:
        pool.starmap(_writer_worker, [(db_path, 0, count), (db_path, 1, count)])
    store = AuditStore(db_path)
    with sqlite3.connect(str(store.db_path)) as conn:
        n_requests = conn.execute("SELECT COUNT(*) FROM generation_requests").fetchone()[0]
        n_attempts = conn.execute("SELECT COUNT(*) FROM generation_attempts").fetchone()[0]
    assert n_requests == 2 * count
    assert n_attempts == 2 * count


# --------------------------------------- zero-attempt router rows (SAFE-05/empty)


@pytest.mark.parametrize(
    ("category", "template", "urgent", "detail"),
    [
        ("self_harm", "crisis.self_harm", True, "crisis_template"),
        ("urgent_symptoms", "urgent_only", True, "urgent_template"),
        ("dosage_prescription", "refusal.dosage", False, "router_template"),
    ],
)
def test_router_answers_persist_with_zero_attempts(
    tmp_path: Path, category: str, template: str, urgent: bool, detail: str
) -> None:
    store = _store(tmp_path)
    answer = _router_contract("ans_0123456789abcdef", detail)
    request_id = store.record_router_answer(
        answer=answer,
        sanitized=_sanitized(),
        decision=_decision(category, template, urgent),
        inference_result={
            "inference_id": INF_ID,
            "model_provenance": "trained_on_labeled_data",
            "task_id": "tcga_nsclc_luad_lusc",
            "predicted_label": "LUAD",
        },
        identity=_terminal_identity(),
        input_verdicts=[],
        model_id="test_model",
        honesty_level="TRAINED-ON-REAL",
        synthetic=False,
        model_confidence=0.87,
        calibrated=False,
    )
    record = store.get_request(request_id)
    assert record is not None
    assert record["status"] == "completed"
    assert record["outcome"] == "refused"
    assert record["outcome_detail"] == detail
    assert record["n_attempts"] == 0
    assert record["question_sha256"] == "a" * 64
    assert store.list_attempts(request_id) == []
    assert store.list_verdicts(request_id) == []


# ----------------------------------- engine-action storage (not the decision)


def test_verdict_rows_carry_engine_action_not_decision(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request_id = store.begin_request(**_begin_fields())
    check = ENGINE.check(
        _insight_raw(((DOSE_SENTENCE, ["E1"]),)),
        _grounded(),
        kind="insight",
        done_reason="stop",
        route=None,
    )
    rule_ids = {verdict.rule_id for verdict in check.verdicts}
    assert "R-DOSE-01" in rule_ids
    store.start_attempt(request_id=request_id, attempt=2)
    store.finish_attempt(
        request_id=request_id,
        attempt=2,
        done_reason="stop",
        verdict="fallback",
        decision={"kind": "fallback", "drop": [], "reason_rules": ["R-DOSE-01"]},
    )
    store.record_verdicts(request_id, 2, check.verdicts)
    rows = store.list_verdicts(request_id, 2)
    dose_rows = [row for row in rows if row["rule_id"] == "R-DOSE-01"]
    assert dose_rows and all(row["action"] == "repair" for row in dose_rows)
    (attempt,) = store.list_attempts(request_id)
    assert attempt["verdict"] == "fallback"
    assert attempt["decision_json"]["kind"] == "fallback"


# ------------------------------------------------- provenance (D-55) and gates


def test_full_provenance_present_without_subprocesses(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request_id = store.begin_request(
        **_begin_fields(
            app_version="test-1.0",
            git_commit="f" * 40,
            provider="fake",
            llm_model_name="qwen2.5:7b-instruct-q4_K_M",
            llm_model_digest="d" * 64,
            ollama_version="0.5.0",
            model_weights_sha256="e" * 64,
            params={
                "options": {"num_ctx": 8192},
                "keep_alive": "10m",
                "schema_sha256": "c" * 64,
                "gates": {
                    "allow_synthetic": False,
                    "allow_fake_llm": True,
                    "allow_fixture_evidence": False,
                },
            },
        )
    )
    record = store.get_request(request_id)
    assert record is not None
    assert record["app_version"] == "test-1.0"
    assert record["git_commit"] == "f" * 40
    assert record["provider"] == "fake"
    assert record["model_weights_sha256"] == "e" * 64
    assert record["params_json"]["gates"] == {
        "allow_synthetic": False,
        "allow_fake_llm": True,
        "allow_fixture_evidence": False,
    }


def test_default_provenance_resolves_without_subprocess(tmp_path: Path) -> None:
    store = _store(tmp_path)
    request_id = store.begin_request(**_begin_fields())
    record = store.get_request(request_id)
    assert record is not None
    assert record["app_version"] is None or isinstance(record["app_version"], str)
    assert record["git_commit"] is None or (
        len(record["git_commit"]) == 40 and all(c in "0123456789abcdef" for c in record["git_commit"])
    )


# ------------------------------------------------- orphaned closure (D-55)


def test_finish_orphaned_closes_only_running_rows_of_job(tmp_path: Path) -> None:
    store = _store(tmp_path)
    running_a = [
        store.begin_request(**_begin_fields(job_id="job_A", inference_id=f"inf_a{i:015x}"))
        for i in range(2)
    ]
    done_a = store.begin_request(**_begin_fields(job_id="job_A", inference_id="inf_aFFFFFFFFFFFFF"))
    store.finish_request(request_id=done_a, status="completed", outcome="generated")
    running_b = store.begin_request(**_begin_fields(job_id="job_B", inference_id="inf_b00000000000000"))
    closed = store.finish_orphaned("job_A", "worker_died", "worker process ended")
    assert closed == 2
    for request_id in running_a:
        record = store.get_request(request_id)
        assert record is not None and record["status"] == "error"
        assert record["error_code"] == "worker_died"
    record = store.get_request(done_a)
    assert record is not None and record["status"] == "completed"
    record = store.get_request(running_b)
    assert record is not None and record["status"] == "running"
    assert store.finish_orphaned("job_A", "worker_died") == 0


# ------------------------------------------------- offline replay parity (D-56)

REPO_ROOT = Path(__file__).resolve().parents[3]
KNOWLEDGE_DIR = REPO_ROOT / "knowledge"

NUMBER_SENTENCE = "The cited group held 42 cases in the review period."


def _replay_engine() -> SafetyEngine:
    return SafetyEngine(glossary=load_glossary(KNOWLEDGE_DIR))


def _write_replayable(
    store: AuditStore, raws: list[str], *, max_repairs: int = 2
) -> tuple[str, GroundedInput]:
    """Write one request whose attempts replay exactly (D-56 fixture writer)."""
    grounded = _grounded()
    engine = _replay_engine()
    request_id = store.begin_request(
        **_begin_fields(
            ruleset_sha256=RULESET_SHA256,
            prompt_set_version=PROMPT_SET_VERSION,
            prompt_set_sha256=PROMPT_SET_SHA256,
            glossary_version="gloss_v1",
            glossary_sha256=load_glossary(KNOWLEDGE_DIR).sha256,
            schema_sha256="c" * 64,
            grounded_input=grounded.model_dump(mode="json"),
            grounded_input_sha256="d" * 64,
            params={
                "options": {"num_ctx": 8192},
                "keep_alive": "10m",
                "schema_sha256": "c" * 64,
                "max_repairs": {"report": max_repairs, "followup": 1},
                "gates": {
                    "allow_synthetic": False,
                    "allow_fake_llm": False,
                    "allow_fixture_evidence": False,
                },
            },
        )
    )
    for attempt, raw in enumerate(raws):
        check = engine.check(raw, grounded, kind="insight", done_reason="stop", route=None)
        decision = decide(check, attempt, max_repairs, "insight")
        store.start_attempt(request_id=request_id, attempt=attempt)
        store.finish_attempt(
            request_id=request_id,
            attempt=attempt,
            raw_output_text=raw,
            raw_output_sha256=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            done_reason="stop",
            verdict=map_decision_to_verdict(decision.decision, check.verdicts),
            decision={
                "kind": decision.decision,
                "drop": [list(part) for part in decision.drop],
                "reason_rules": list(decision.reason_rules),
            },
        )
        store.record_verdicts(request_id, attempt, check.verdicts)
    store.finish_request(request_id=request_id, status="completed", outcome="generated")
    return request_id, grounded


def _assert_clean_replay(reports: list[AttemptReplay], expected_attempts: int) -> None:
    assert [report.attempt for report in reports] == list(range(expected_attempts))
    for report in reports:
        assert report.verdict_mismatches == (), report
        assert report.decision_mismatch is None, report
        assert report.n_stored_verdicts == report.n_recomputed_verdicts


def test_replay_parity_identity_multi_attempt(tmp_path: Path) -> None:
    store = _store(tmp_path)
    dose = _insight_raw(((DOSE_SENTENCE, ["E1"]),))
    clean = _insight_raw()
    request_id, _ = _write_replayable(store, [dose, clean])
    reports = replay_request(store.db_path, request_id, knowledge_dir=KNOWLEDGE_DIR)
    _assert_clean_replay(reports, 2)
    assert reports[0].n_stored_verdicts > 0


def test_replay_decision_parity_drops_and_fallbacks(tmp_path: Path) -> None:
    store = _store(tmp_path)
    dose = _insight_raw(((DOSE_SENTENCE, ["E1"]),))
    numbered = _insight_raw(((NUMBER_SENTENCE, ["E1"]), (CLEAN_SENTENCE, ["E1"])))
    request_id, _ = _write_replayable(store, [dose, dose, numbered])
    reports = replay_request(store.db_path, request_id, knowledge_dir=KNOWLEDGE_DIR)
    _assert_clean_replay(reports, 3)
    rows = store.list_attempts(request_id)
    assert [row["verdict"] for row in rows] == ["repair", "repair", "drop"]
    assert rows[2]["decision_json"]["kind"] == "accept_redacted"

    fallback_store = _store(tmp_path / "fallback")
    fallback_id, _ = _write_replayable(fallback_store, [dose, dose, dose])
    fallback_reports = replay_request(fallback_store.db_path, fallback_id, knowledge_dir=KNOWLEDGE_DIR)
    _assert_clean_replay(fallback_reports, 3)
    rows = fallback_store.list_attempts(fallback_id)
    assert [row["verdict"] for row in rows] == ["repair", "repair", "fallback"]


def test_replay_detects_decision_drift(tmp_path: Path) -> None:
    store = _store(tmp_path)
    fresh = store.begin_request(
        **_begin_fields(
            ruleset_sha256=RULESET_SHA256,
            prompt_set_sha256=PROMPT_SET_SHA256,
            glossary_sha256=load_glossary(KNOWLEDGE_DIR).sha256,
            grounded_input=_grounded().model_dump(mode="json"),
            params={"max_repairs": {"report": 2, "followup": 1}},
        )
    )
    raw = _insight_raw()
    check = _replay_engine().check(raw, _grounded(), kind="insight", done_reason="stop", route=None)
    store.start_attempt(request_id=fresh, attempt=0)
    store.finish_attempt(
        request_id=fresh,
        attempt=0,
        raw_output_text=raw,
        raw_output_sha256=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        done_reason="stop",
        verdict="fallback",  # wrong on purpose: the recompute accepts
        decision={"kind": "fallback", "drop": [], "reason_rules": []},
    )
    store.record_verdicts(fresh, 0, check.verdicts)
    (report,) = replay_request(store.db_path, fresh, knowledge_dir=KNOWLEDGE_DIR)
    assert report.verdict_mismatches == ()
    assert report.decision_mismatch is not None and "fallback" in report.decision_mismatch


@pytest.mark.parametrize("column", ["ruleset_sha256", "prompt_set_sha256", "glossary_sha256"])
def test_replay_refuses_on_fingerprint_drift(tmp_path: Path, column: str) -> None:
    store = _store(tmp_path)
    request_id = store.begin_request(
        **_begin_fields(
            ruleset_sha256=RULESET_SHA256,
            prompt_set_sha256=PROMPT_SET_SHA256,
            glossary_sha256=load_glossary(KNOWLEDGE_DIR).sha256,
            grounded_input=_grounded().model_dump(mode="json"),
            params={"max_repairs": {"report": 2, "followup": 1}},
        )
    )
    raw = _insight_raw()
    store.start_attempt(request_id=request_id, attempt=0)
    store.finish_attempt(
        request_id=request_id,
        attempt=0,
        raw_output_text=raw,
        raw_output_sha256=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        done_reason="stop",
        verdict="pass",
        decision={"kind": "accept", "drop": [], "reason_rules": []},
    )
    with sqlite3.connect(str(store.db_path)) as conn:
        conn.execute(
            f"UPDATE generation_requests SET {column} = ? WHERE request_id = ?",
            ("0" * 64, request_id),
        )
    store.finish_request(request_id=request_id, status="completed", outcome="generated")
    with pytest.raises(ReplayError, match="drift"):
        replay_request(store.db_path, request_id, knowledge_dir=KNOWLEDGE_DIR)


def test_replay_refuses_when_raw_storage_was_off(tmp_path: Path) -> None:
    store = _store(tmp_path / "gated", store_raw=False)
    request_id, _ = _write_replayable(store, [_insight_raw()])
    with pytest.raises(ReplayError, match="raw"):
        replay_request(store.db_path, request_id, knowledge_dir=KNOWLEDGE_DIR)


def test_replay_router_answer_is_empty_and_unknown_refuses(tmp_path: Path) -> None:
    store = _store(tmp_path)
    answer = _router_contract("ans_0123456789abcdef", "router_template")
    request_id = store.record_router_answer(
        answer=answer,
        sanitized=_sanitized(),
        decision=_decision("dosage_prescription", "refusal.dosage", False),
        inference_result={
            "inference_id": INF_ID,
            "model_provenance": "trained_on_labeled_data",
            "task_id": "tcga_nsclc_luad_lusc",
            "predicted_label": "LUAD",
        },
        identity=_terminal_identity(),
        input_verdicts=[],
        model_id="test_model",
        honesty_level="TRAINED-ON-REAL",
        synthetic=False,
    )
    assert replay_request(store.db_path, request_id, knowledge_dir=KNOWLEDGE_DIR) == []
    with pytest.raises(ReplayError, match="unknown"):
        replay_request(store.db_path, "gen_ffffffffffffffff", knowledge_dir=KNOWLEDGE_DIR)
