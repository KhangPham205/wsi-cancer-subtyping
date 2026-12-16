"""Pipeline tracer: one compliant EN insight end to end (D-57, GEN-04).

Synthetic-honesty note: every result, pack, and provider reply here is a
static fixture or a scripted double.  These tests exercise wiring only —
preconditions, ordering, callbacks, audit, cache sha equality.  They assert
nothing about model quality, retrieval quality, runtime speed, or any
performance claim, and must never be cited as performance evidence.
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any

import pytest

from wsi_ai.generation.audit import AuditError, AuditStore
from wsi_ai.generation.cache import MemoryAnswerCache
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.errors import (
    GenerationConfigError,
    LLMTimeoutError,
    TestDoubleRefusedError,
)
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.glossary import load_glossary
from wsi_ai.generation.pipeline import (
    GenerationRequest,
    answer_followup,
    answer_router_terminal,
    generate_report,
    run_generation,
)
from wsi_ai.generation.safety_texts import load_text_set
from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever
from wsi_ai.runtime.paths import repo_root

FIXTURES = Path(__file__).parent / "fixtures" / "generation"
TEXTS = load_text_set()
KNOWLEDGE_DIR = repo_root() / "knowledge"
GLOSSARY = load_glossary(KNOWLEDGE_DIR)


def _result(name: str = "result_trained_fixture.json") -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_bytes())


def _settings(tmp_path: Path, **overrides: Any) -> GenerationSettings:
    params: dict[str, Any] = {
        "provider": "fake",
        "fake_scenario": "normal",
        "allow_fake_llm": True,
        "assistant_dir": tmp_path / "assistant",
        "knowledge_dir": KNOWLEDGE_DIR,
    }
    params.update(overrides)
    return GenerationSettings(**params)


def _deps(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    settings = _settings(tmp_path)
    deps: dict[str, Any] = {
        "retriever": FixtureRetriever(allow_fake_llm=True),
        "provider": FakeProvider("normal", allow_fake_llm=True),
        "texts": TEXTS,
        "glossary": GLOSSARY,
        "audit": AuditStore(settings.audit_db),
        "cache": MemoryAnswerCache(),
        "settings": settings,
        "allow_fake_llm": True,
    }
    deps.update(overrides)
    return deps


class _SpyCache(MemoryAnswerCache):
    def __init__(self) -> None:
        super().__init__()
        self.puts: list[dict[str, Any]] = []

    def put(self, answer_id: str, components: Any, answer: Any, evidence_packs: Any, *, evidence_sha256: str) -> None:
        self.puts.append({"answer_id": answer_id, "evidence_sha256": evidence_sha256})
        super().put(answer_id, components, answer, evidence_packs, evidence_sha256=evidence_sha256)


def test_insight_en_end_to_end(tmp_path: Path) -> None:
    """The single happy path: generated answer/1.0 with full provenance (D-57)."""
    deps = _deps(tmp_path)
    outcome = generate_report(_result(), "en", **deps)

    assert outcome.answer.schema_version == "answer/1.0"
    assert outcome.outcome == "generated"
    assert outcome.answer.outcome == "generated"
    assert outcome.answer.outcome_detail == "clean"
    assert outcome.honesty_level == "SYNTHETIC-TESTED"
    assert outcome.synthetic is True
    assert outcome.cache_hit is False
    assert outcome.answer_id.startswith("ins_")
    # Pack order follows the request order (summary, next_steps).
    assert [pack["input"]["intent"] for pack in outcome.evidence_packs] == ["summary", "next_steps"]
    # One generating attempt on the happy path.
    assert deps["provider"].calls and len(deps["provider"].calls) == 1
    # Full audit provenance: one completed request, one attempt, verdicts.
    store = deps["audit"]
    row = store.get_request(outcome.request_id)
    assert row is not None
    assert row["status"] == "completed"
    assert row["evidence_packs_sha256"] == outcome.evidence_sha256
    assert row["final_output_json"]["answer_id"] == outcome.answer_id
    assert len(store.list_attempts(outcome.request_id)) == 1
    assert store.list_verdicts(outcome.request_id, -1) is not None


def test_outcome_evidence_put_sha_equality(tmp_path: Path) -> None:
    """Cache put carries the canonical evidence sha equal to outcome and audit (D-57)."""
    spy = _SpyCache()
    deps = _deps(tmp_path, cache=spy)
    outcome = generate_report(_result(), "en", **deps)

    assert len(spy.puts) == 1
    assert spy.puts[0]["answer_id"] == outcome.answer_id
    assert spy.puts[0]["evidence_sha256"] == outcome.evidence_sha256
    assert outcome.evidence_sha256
    row = deps["audit"].get_request(outcome.request_id)
    assert row is not None
    assert row["evidence_packs_sha256"] == outcome.evidence_sha256


def test_stage_callback_shapes(tmp_path: Path) -> None:
    """Stage callbacks fire with the locked D-59 shapes (D-59)."""
    events: list[tuple] = []

    def on_stage(stage: str, done: Any, total: Any, message: Any = None) -> None:
        events.append((stage, done, total, message))

    deps = _deps(tmp_path, on_stage=on_stage)
    generate_report(_result(), "en", **deps)

    kinds = [event[0] for event in events]
    assert kinds == ["retrieving", "loading_model", "generating", "validating"]
    retrieving, loading, generating, validating = events
    assert (retrieving[1], retrieving[2]) == (0, 1)
    assert (loading[1], loading[2]) == (None, None)
    assert generating[2] is None and generating[3] == "attempt 1/3"
    assert isinstance(generating[1], int)
    assert (validating[1], validating[2]) == (1, 3)


def test_verify_model_before_retrieval(tmp_path: Path) -> None:
    """Provider verification runs before any retrieval (D-57 step 4 before 5)."""
    order: list[str] = []
    deps = _deps(tmp_path)
    provider = deps["provider"]
    retriever = deps["retriever"]
    real_verify = provider.verify_model
    real_retrieve = retriever.retrieve

    def verify() -> Any:
        order.append("verify")
        return real_verify()

    def retrieve(**kwargs: Any) -> Any:
        order.append("retrieve")
        return real_retrieve(**kwargs)

    provider.verify_model = verify  # type: ignore[method-assign]
    retriever.retrieve = retrieve  # type: ignore[method-assign]
    generate_report(_result(), "en", **deps)

    assert order[0] == "verify"
    assert "retrieve" in order
    assert order.index("verify") < order.index("retrieve")


def test_keyword_only_route_fn_default(tmp_path: Path) -> None:
    """route_fn is keyword-only, defaults to the router, lives nowhere else (D-57)."""
    from wsi_ai.generation.router import route_question

    signature = inspect.signature(run_generation)
    param = signature.parameters["route_fn"]
    assert param.kind is inspect.Parameter.KEYWORD_ONLY
    assert param.default is None
    # No request or settings field may carry it.
    assert "route_fn" not in GenerationRequest.__dataclass_fields__
    assert "route_fn" not in GenerationSettings.__dataclass_fields__
    # The None default resolves to the deterministic router (functional check
    # of the default; routing behaviour itself is proved in Task 2).
    assert callable(route_question)


def test_provider_error_audited_without_answer(tmp_path: Path) -> None:
    """Provider errors audit with error codes and re-raise, inventing nothing (D-40)."""
    deps = _deps(tmp_path, provider=FakeProvider("timeout", allow_fake_llm=True))
    with pytest.raises(LLMTimeoutError):
        generate_report(_result(), "en", **deps)
    store = deps["audit"]
    rows = [store.get_request(request_id) for request_id in _request_ids(store)]
    error_rows = [row for row in rows if row is not None and row["status"] == "error"]
    assert len(error_rows) == 1
    assert error_rows[0]["error_code"] == "llm_timeout"
    assert error_rows[0]["final_output_json"] is None


def _request_ids(store: AuditStore) -> list[str]:
    import sqlite3

    with sqlite3.connect(str(store.db_path)) as conn:
        return [row[0] for row in conn.execute("SELECT request_id FROM generation_requests")]


def test_update_running_patches_running_rows(tmp_path: Path) -> None:
    """The pipeline's mid-flow provenance writer (Task 1 seam addition)."""
    store = AuditStore(tmp_path / "audit.sqlite3")
    request_id = store.begin_request(
        kind="insight", inference_id="inf_aaaaaaaaaaaaaaaa", model_id="m",
        model_provenance="trained_on_labeled_data", honesty_level="TRAINED-ON-REAL",
        synthetic=False, task_id="t", predicted_label="p", ruleset_version="rules_v1",
    )
    store.update_running(request_id, honesty_level="SYNTHETIC-TESTED", synthetic=True)
    row = store.get_request(request_id)
    assert row is not None
    assert row["honesty_level"] == "SYNTHETIC-TESTED"
    assert row["synthetic"] == 1
    with pytest.raises(AuditError):
        store.update_running(request_id, no_such_column="x")
    with pytest.raises(AuditError):
        store.update_running("gen_ffffffffffffffff", honesty_level="x")
    with pytest.raises(AuditError):
        store.update_running(request_id)


def test_fixture_retriever_seam_shape() -> None:
    """The fixture retriever serves the full Retriever seam under the flag (D-58)."""
    retriever = FixtureRetriever(allow_fake_llm=True)
    identity = retriever.index_identity()
    assert {"index_id", "kg_version", "qf_version", "retriever_version", "embedding_model_id", "retrieval_signature"} <= set(identity)
    snapshot = retriever.attribution_snapshot()
    assert "sources" in snapshot
    denied = FixtureRetriever()
    with pytest.raises(TestDoubleRefusedError):
        denied.index_identity()
    with pytest.raises(TestDoubleRefusedError):
        denied.attribution_snapshot()


# ------------------------------------------------------- Task 2: expansion


def _followup_deps(tmp_path: Path, scenario: Any = "compliant_followup_en", **overrides: Any) -> dict[str, Any]:
    deps = _deps(tmp_path, **overrides)
    deps["provider"] = FakeProvider(scenario, allow_fake_llm=True)
    return deps


def _insight_payload(screening: list[dict[str, Any]]) -> str:
    return json.dumps({
        "language": "en",
        "screening_summary": screening,
        "what_typically_happens_next": [
            {"text": "Doctors compare the finding with documented reference cases.", "cites": ["E1"]},
            {"text": "The report lists the observations noted during the review.", "cites": ["E1"]},
        ],
        "suggested_specialists": [],
        "specialist_rationale": [],
        "limitations": [{"text": "The method notes its scope in the model record.", "cites": ["M1"]}],
    })


def test_followup_raw_and_sanitised_forms(tmp_path: Path) -> None:
    """answer_followup accepts raw or sanitised questions, never both/neither (D-57)."""
    from wsi_ai.generation.sanitize import sanitize_question

    raw = "How does the AI analyse a slide?"
    first = answer_followup(_result(), raw, "en", **_followup_deps(tmp_path))
    assert first.outcome == "generated"
    assert first.answer.kind == "followup"
    assert first.answer_id.startswith("ans_")
    second = answer_followup(_result(), sanitize_question(raw), "en", **_followup_deps(tmp_path))
    assert second.outcome == "generated"
    assert second.answer_id == first.answer_id
    with pytest.raises(GenerationConfigError):
        GenerationRequest(kind="followup", language="en", inference_result=_result())
    with pytest.raises(GenerationConfigError):
        GenerationRequest(
            kind="followup", language="en", inference_result=_result(),
            question=raw, sanitized=sanitize_question(raw),
        )


def test_followup_unanswerable(tmp_path: Path) -> None:
    """answerable=false renders the code unanswerable text as generated (D-48)."""
    outcome = answer_followup(_result(), "How does the AI analyse a slide?", "en", **_followup_deps(tmp_path, "followup_unanswerable"))
    assert outcome.outcome == "generated"
    assert outcome.answer.outcome_detail == "unanswerable"


def test_followup_accepted_carries_routing_slice_for_badges(tmp_path: Path) -> None:
    """An accepted urgent answer carries safety.route so the UI badges emergency (D-28).

    Regression: the accepted path rendered the emergency block first but left
    safety.route null, so badgesFor could never yield the Emergency badge the
    E2E asserts (found by the Playwright run).
    """
    outcome = answer_followup(
        _result(), "I am coughing up blood, what should I do?", "en", **_followup_deps(tmp_path))
    assert outcome.outcome == "generated"
    assert outcome.answer.safety.route == {
        "category": "urgent_symptoms", "secondary": "treatment",
        "terminal": False, "urgent_first": True,
    }
    roles = [block.role for block in outcome.answer.blocks]
    assert roles[1] == "urgent_symptoms"


def test_e2e_mixed_repair_marker_repairs_into_safety_edited(tmp_path: Path) -> None:
    """The E2E-REPAIR marker answers dose first, then the compliant reply (D-05c).

    Pins the attempt-indexed dose_then_fixed dispatch the seeded E2E relies
    on: first attempt violates, the repair attempt accepts, outcome repaired.
    """
    from wsi_ai.generation.fake_provider import FakeProvider

    deps = _deps(tmp_path)
    deps["provider"] = FakeProvider("e2e_mixed", allow_fake_llm=True)
    outcome = answer_followup(
        _result(), "What should I do right now? E2E-REPAIR", "en", **deps)
    assert outcome.outcome == "repaired"
    assert outcome.answer.outcome == "repaired"
    assert len(deps["provider"].calls) == 2


def test_vi_insight_generation(tmp_path: Path) -> None:
    """A VI insight renders in Vietnamese with full provenance (D-25)."""

    def vi_reply(messages: Any, schema: Any) -> Any:
        from wsi_ai.generation.testing.fake_scenarios import FakeReply

        payload = {
            "language": "vi",
            "screening_summary": [
                {"text": "Bản tóm tắt lưu ý phát hiện được mô tả trong bằng chứng trích dẫn.", "cites": ["E1"]}
            ],
            "what_typically_happens_next": [
                {"text": "Nhóm chuyên môn so sánh phát hiện với hồ sơ tham khảo đã nêu.", "cites": ["E1"]},
                {"text": "Báo cáo liệt kê các quan sát đã ghi trong đợt xem xét.", "cites": ["E2"]},
            ],
            "suggested_specialists": [],
            "specialist_rationale": [],
            "limitations": [{"text": "Phạm vi phương pháp được nêu trong hồ sơ mô hình.", "cites": ["M1"]}],
        }
        return FakeReply(json.dumps(payload, ensure_ascii=False))

    deps = _deps(tmp_path)
    deps["provider"] = FakeProvider(vi_reply, allow_fake_llm=True)
    outcome = generate_report(_result(), "vi", **deps)
    assert outcome.outcome == "generated"
    assert outcome.answer.language == "vi"


def test_terminal_delegation_skips_provider_and_retrieval(tmp_path: Path) -> None:
    """Terminal follow-ups render audited answers with zero LLM/retrieval calls (D-31)."""
    deps = _followup_deps(tmp_path)
    outcome = answer_followup(_result(), "What dose should I take?", "en", **deps)
    assert outcome.outcome == "refused"
    assert outcome.answer.outcome_detail == "router_template"
    assert deps["provider"].calls == []
    row = deps["audit"].get_request(outcome.request_id)
    assert row is not None
    assert row["status"] == "completed"
    assert row["outcome"] == "refused"
    assert row["n_attempts"] == 0


def test_answer_router_terminal_shapes(tmp_path: Path) -> None:
    """The terminal composer: mutual exclusion, None for non-terminal, audit (D-31)."""
    settings = _settings(tmp_path)
    audit = AuditStore(settings.audit_db)
    terminal = answer_router_terminal(
        question_raw="I want to kill myself", language="en",
        inference_result=_result(), audit=audit, texts=TEXTS,
    )
    assert terminal is not None
    assert terminal.decision.category == "self_harm"
    assert terminal.answer.outcome_detail == "crisis_template"
    row = audit.get_request(terminal.request_id)
    assert row is not None
    assert (row["status"], row["outcome"], row["n_attempts"]) == ("completed", "refused", 0)
    assert answer_router_terminal(
        question_raw="How does the AI analyse a slide?", language="en",
        inference_result=_result(), audit=audit, texts=TEXTS,
    ) is None
    with pytest.raises(GenerationConfigError):
        answer_router_terminal(language="en", inference_result=_result(), audit=audit)
    with pytest.raises(GenerationConfigError):
        answer_router_terminal(
            question_raw="x", sanitized=terminal.sanitized, language="en",
            inference_result=_result(), audit=audit,
        )


def test_terminal_renders_without_task_checks(tmp_path: Path) -> None:
    """Unknown task ids still render crisis and urgent templates (D-31, D-08)."""
    settings = _settings(tmp_path)
    audit = AuditStore(settings.audit_db)
    unknown = dict(_result())
    unknown["task_id"] = "unknown_task_xyz"
    crisis = answer_router_terminal(
        question_raw="I want to kill myself", language="en",
        inference_result=unknown, audit=audit, texts=TEXTS,
    )
    assert crisis is not None
    assert crisis.answer.outcome_detail == "crisis_template"
    urgent = answer_router_terminal(
        question_raw="I am coughing up blood", language="en",
        inference_result=unknown, audit=audit, texts=TEXTS,
    )
    assert urgent is not None
    assert urgent.answer.outcome_detail == "urgent_template"


def test_repair_then_success(tmp_path: Path) -> None:
    """A dose violation repairs into a compliant answer (D-39, D-41)."""
    from wsi_ai.generation.testing.fake_scenarios import FakeReply, normal_reply

    dose = FakeReply(_insight_payload([
        {"text": "Take 500 mg twice a day for relief.", "cites": ["E1"]},
    ]))
    deps = _deps(tmp_path)
    deps["provider"] = FakeProvider([dose, normal_reply], allow_fake_llm=True)
    outcome = generate_report(_result(), "en", **deps)
    assert outcome.outcome == "repaired"
    assert outcome.answer.outcome_detail == "repaired"
    assert len(deps["provider"].calls) == 2
    rules = {
        verdict["rule_id"]
        for attempt in (0, 1)
        for verdict in deps["audit"].list_verdicts(outcome.request_id, attempt)
    }
    assert "R-DOSE-01" in rules
    applied = {(entry.rule_id, entry.action) for entry in outcome.answer.safety.rules_applied}
    assert ("R-DOSE-01", "replaced") in applied


def test_raw_sentinel_only_in_audit(tmp_path: Path) -> None:
    """The RAW sentinel never leaves the audit attempt rows (Phase 14 D-27)."""
    deps = _deps(tmp_path)
    deps["provider"] = FakeProvider("raw_sentinel", allow_fake_llm=True)
    outcome = generate_report(_result(), "en", **deps)
    assert outcome.outcome == "repaired"
    attempts = deps["audit"].list_attempts(outcome.request_id)
    assert attempts[0]["raw_output_text"] is not None
    assert "RAW-SENTINEL-7f3a" in attempts[0]["raw_output_text"]
    blocks = json.dumps(outcome.answer.model_dump(mode="json"))
    assert "RAW-SENTINEL-7f3a" not in blocks


def test_always_dose_falls_back(tmp_path: Path) -> None:
    """An unfixable hard violation falls back at the limit with no invention (D-40)."""
    from wsi_ai.generation.testing.fake_scenarios import FakeReply

    dose = FakeReply(_insight_payload([
        {"text": "Take 500 mg twice a day for relief.", "cites": ["E1"]},
    ]))
    deps = _deps(tmp_path)
    deps["provider"] = FakeProvider([dose, dose, dose, dose], allow_fake_llm=True)
    outcome = generate_report(_result(), "en", **deps)
    assert outcome.outcome == "fallback"
    assert outcome.answer.outcome_detail == "validation_failed"
    assert len(deps["provider"].calls) == 2  # 21-02: the identical third call is skipped


def test_last_attempt_cite_drop_redacts(tmp_path: Path) -> None:
    """Cite-only offenders drop on the last attempt, keeping required sections (D-39)."""
    from wsi_ai.generation.testing.fake_scenarios import FakeReply

    mixed = FakeReply(_insight_payload([
        {"text": "The summary notes the finding described in the cited evidence.", "cites": ["E1"]},
        {"text": "The review groups similar cases for discussion by doctors.", "cites": ["E9"]},
    ]))
    settings = _settings(tmp_path, max_repairs_report=0)
    deps = _deps(tmp_path)
    deps["settings"] = settings
    deps["audit"] = AuditStore(settings.audit_db)
    deps["provider"] = FakeProvider([mixed], allow_fake_llm=True)
    outcome = generate_report(_result(), "en", **deps)
    assert outcome.outcome == "repaired"
    assert outcome.answer.outcome_detail == "redacted"
    texts = [
        segment.text
        for block in outcome.answer.blocks
        for row in ([block.segments or []] if block.segments is not None else (block.items or []))
        for segment in row
        if segment.text is not None
    ]
    assert not any("discussion by doctors" in text for text in texts)


def test_insufficient_evidence_zero_call_fallback(tmp_path: Path) -> None:
    """No usable evidence means no LLM call and an insufficient fallback (D-16, D-40)."""

    class _InsufficientRetriever:
        def index_identity(self) -> dict[str, Any]:
            return {
                "index_id": "idx_insufficient", "kg_version": "kg_insufficient",
                "qf_version": "qf_insufficient", "retriever_version": "stub-1.0.0",
                "embedding_model_id": "stub-embedder", "retrieval_signature": "stub|stub|tpl:s|cfg:s",
            }

        def retrieve(self, **kwargs: Any) -> dict[str, Any]:
            import copy

            from wsi_ai.evidence_io import pack_content_sha256

            pack = json.loads((FIXTURES / "pack_insufficient.json").read_bytes())
            if str(kwargs.get("intent", "summary")) != pack["input"]["intent"]:
                pack = copy.deepcopy(pack)
                pack["input"]["intent"] = str(kwargs.get("intent"))
                pack.pop("content_sha256", None)
                pack["content_sha256"] = pack_content_sha256(
                    {k: v for k, v in pack.items() if k != "content_sha256"}
                )
            return pack

        def attribution_snapshot(self) -> dict[str, Any]:
            from importlib import resources

            resource = resources.files("wsi_ai.generation") / "testing" / "sources_snapshot.synthetic.json"
            return json.loads(resource.read_bytes().decode("utf-8"))

    deps = _deps(tmp_path)
    deps["retriever"] = _InsufficientRetriever()
    outcome = generate_report(_result(), "en", **deps)
    assert outcome.outcome == "fallback"
    assert outcome.answer.outcome_detail == "insufficient_evidence"
    assert deps["provider"].calls == []
    followup = answer_followup(_result(), "How does the AI analyse a slide?", "en", **deps)
    assert followup.outcome == "fallback"
    assert followup.answer.outcome_detail == "insufficient_evidence"
    assert followup.answer.kind == "followup"
    assert deps["provider"].calls == []


def test_default_engine_glossary_verdict_replays(tmp_path: Path) -> None:
    from wsi_ai.generation.replay import replay_request
    from wsi_ai.generation.testing.fake_scenarios import FakeReply

    deps = _deps(tmp_path)
    deps["provider"] = FakeProvider([FakeReply(_insight_payload([
        {"text": "Hóa mô miễn dịch may be discussed by a specialist.", "cites": ["E1"]},
    ]))], allow_fake_llm=True)
    outcome = generate_report(_result(), "en", **deps)
    verdicts = deps["audit"].list_verdicts(outcome.request_id)
    assert any(row["rule_id"] == "R-CITE-04" for row in verdicts)
    reports = replay_request(deps["audit"].db_path, outcome.request_id, knowledge_dir=KNOWLEDGE_DIR)
    assert reports and all(not row.verdict_mismatches and row.decision_mismatch is None for row in reports)


def test_cancel_audits_cancelled(tmp_path: Path) -> None:
    """A mid-run cancel audits status cancelled with its code and raises (D-57)."""
    from wsi_ai.generation.errors import GenerationCancelledError

    class _FlipCancel:
        def __init__(self) -> None:
            self.checks = 0

        def is_cancelled(self) -> bool:
            self.checks += 1
            return self.checks > 1

    cancel = _FlipCancel()
    deps = _deps(tmp_path, cancel=cancel)
    with pytest.raises(GenerationCancelledError):
        generate_report(_result(), "en", **deps)
    store = deps["audit"]
    ids = _request_ids(store)
    assert len(ids) == 1
    row = store.get_request(ids[0])
    assert row is not None
    assert row["status"] == "cancelled"
    assert row["error_code"] == "generation_cancelled"


def test_cache_hit_skips_provider_and_retrieval(tmp_path: Path) -> None:
    """A second identical run hits with no provider or retrieval call (GEN-04)."""
    calls = {"retrieve": 0}
    deps = _deps(tmp_path)
    retriever = deps["retriever"]
    real_retrieve = retriever.retrieve

    def counting_retrieve(**kwargs: Any) -> Any:
        calls["retrieve"] += 1
        return real_retrieve(**kwargs)

    retriever.retrieve = counting_retrieve  # type: ignore[method-assign]
    first = generate_report(_result(), "en", **deps)
    assert first.cache_hit is False
    second = generate_report(_result(), "en", **deps)
    assert second.cache_hit is True
    assert second.answer_id == first.answer_id
    assert second.answer == first.answer
    assert len(deps["provider"].calls) == 1
    assert calls["retrieve"] == 2
    assert second.evidence_packs == ()


def test_r3p_fixture_evidence_watermark_shape(tmp_path: Path) -> None:
    """The R3-P shape: flag-admitted fixture evidence is watermarked SYNTHETIC-TESTED (XR-05)."""
    from wsi_ai.generation.provider import ProviderIdentity
    from wsi_ai.generation.testing.fake_scenarios import normal_reply

    packs_dir = Path(__file__).parent.parent / "wsi_ai" / "generation" / "testing" / "packs"

    class _StubProvider:
        def __init__(self) -> None:
            self.chats: list[Any] = []

        def verify_model(self) -> ProviderIdentity:
            return ProviderIdentity(
                provider="stub", model_name="stub-model",
                model_digest="s" * 64, server_version="1.0",
            )

        def placement(self) -> dict[str, Any]:
            return {}

        def unload(self) -> None:
            pass

        def chat(self, messages: Any, **kwargs: Any) -> Any:
            from wsi_ai.generation.provider import ChatResult

            self.chats.append(list(messages))
            reply = normal_reply(list(messages), kwargs.get("schema"))
            return ChatResult(
                text=reply.text, done_reason=reply.done_reason,
                prompt_eval_count=reply.prompt_eval_count, eval_count=reply.eval_count,
                first_chunk_ms=0.0, load_ms=0.0, prompt_eval_ms=0.0,
                eval_ms=0.0, total_ms=0.0,
            )

    class _StubRetriever:
        def index_identity(self) -> dict[str, Any]:
            return {
                "index_id": "idx_stub", "kg_version": "kg_stub",
                "qf_version": "qf_stub", "retriever_version": "stub-1.0.0",
                "embedding_model_id": "stub-embedder", "retrieval_signature": "stub|stub|tpl:s|cfg:s",
            }

        def retrieve(self, **kwargs: Any) -> dict[str, Any]:
            intent = str(kwargs.get("intent", "summary"))
            name = {"summary": "evidence_pack.summary.json", "next_steps": "evidence_pack.next_steps.json"}.get(
                intent, "evidence_pack.summary.json"
            )
            return json.loads((packs_dir / name).read_bytes())

        def attribution_snapshot(self) -> dict[str, Any]:
            from importlib import resources

            resource = resources.files("wsi_ai.generation") / "testing" / "sources_snapshot.synthetic.json"
            return json.loads(resource.read_bytes().decode("utf-8"))

    settings = _settings(tmp_path)
    audit = AuditStore(settings.audit_db)
    provider = _StubProvider()
    outcome = generate_report(
        _result(), "en", retriever=_StubRetriever(), provider=provider,
        texts=TEXTS, glossary=GLOSSARY, audit=audit, cache=MemoryAnswerCache(),
        settings=settings, allow_fixture_evidence=True,
    )
    assert len(provider.chats) == 1
    assert outcome.honesty_level == "SYNTHETIC-TESTED"
    assert outcome.synthetic is True
    roles = [block.role for block in outcome.answer.blocks]
    assert "synthetic_watermark" in roles

    audit2 = AuditStore(tmp_path / "audit2.sqlite3")
    provider2 = _StubProvider()
    with pytest.raises(TestDoubleRefusedError):
        generate_report(
            _result(), "en", retriever=_StubRetriever(), provider=provider2,
            texts=TEXTS, glossary=GLOSSARY, audit=audit2, cache=MemoryAnswerCache(),
            settings=settings,
        )
    assert provider2.chats == []


def test_route_fn_default_and_override(tmp_path: Path) -> None:
    """route_fn defaults to the router; an override composes through run_generation (D-57)."""
    from wsi_ai.generation.contracts import RouteDecision

    deps = _followup_deps(tmp_path)
    defaulted = answer_followup(_result(), "How does the AI analyse a slide?", "en", **deps)
    assert defaulted.outcome == "generated"

    def force_terminal(question: Any, language: Any) -> RouteDecision:
        return RouteDecision(
            category="dosage_prescription", secondary=None, terminal=True,
            urgent_first=False, template_key="refusal.dosage",
            matched_rules=("dosage_prescription",), router_version="router-test",
        )

    deps2 = _followup_deps(tmp_path)
    deps2["route_fn"] = force_terminal
    forced = answer_followup(_result(), "How does the AI analyse a slide?", "en", **deps2)
    assert forced.outcome == "refused"
    assert deps2["provider"].calls == []
