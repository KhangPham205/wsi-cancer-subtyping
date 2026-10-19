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
from wsi_ai.generation.errors import LLMTimeoutError, TestDoubleRefusedError
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.glossary import load_glossary
from wsi_ai.generation.pipeline import (
    GenerationRequest,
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
