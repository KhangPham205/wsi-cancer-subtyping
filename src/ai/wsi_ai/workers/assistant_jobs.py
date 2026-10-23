"""Assistant worker runners: insight reports and follow-up answers (D-30).

Entry points :func:`run_insight_report_job` and
:func:`run_insight_followup_job` run inside the worker process (registry
dispatch injects ``spec["_job_id"]``). The module import stays torch-free
and qdrant-free; every heavy import sits inside the functions.

Each runner: settings from ``spec["llm"]`` mapping → rows ``running`` →
result reload with slide-stale refusal, then
:func:`pipeline_gate.require_current_pipeline` with
``spec["pipeline_test_mode"]`` before ``run_generation`` → provider plus
retriever (fixture or the R-46 production adapter) → ``SafetyEngine``
``rules_v1`` plus texts plus glossary → resolver → ``AuditStore`` plus
``FileAnswerCache`` → ``run_generation`` with the rebuilt sanitised object
(never re-sanitised; the spec carries no question text and no fixture
switch) → ``identity_mismatch`` assertion on the outcome answer id →
rows completed with the ``answer_sha256`` read from the published
``identity.json``. Failures mark rows via torch-free ``classify_error``
and re-raise.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

__all__ = [
    "RetrieverAdapter",
    "run_insight_followup_job",
    "run_insight_report_job",
]

_LOGGER = logging.getLogger(__name__)

#: Job-spec version carried in every assistant spec (internal, never exposed).
SPEC_KIND_VERSION = 1


class RetrieverAdapter:
    """Production retriever over Phase 12's opener plus graph retriever (R-46).

    Wraps an opened :class:`RagIndex` and its query embedder; satisfies the
    Phase 13 ``Retriever`` protocol (``index_identity`` / ``retrieve`` /
    ``attribution_snapshot``). The snapshot comes from the opened index's
    registry snapshot, never re-read.

    Shape note: :meth:`GraphRAGRetriever.retrieve` speaks the D-32 wrapper
    (``{status, status_reason, index_id, content_sha256, pack}``) while the
    Phase 13 protocol — and :class:`FixtureRetriever` — trade the raw
    EvidencePack-1.0 mapping. :meth:`retrieve` unwraps the D-32 envelope so
    the pipeline always receives the raw pack; without the unwrap the
    pipeline hashes a pack with no ``input.intent`` and refuses with
    ``grounding_failed`` even when retrieval succeeded (found live 2026-10-23
    in 14-03 Task 5).
    """

    def __init__(self, rag: Any, inner: Any) -> None:
        self._rag = rag
        self._inner = inner

    def index_identity(self) -> Mapping[str, Any]:
        return self._inner.index_identity()

    def retrieve(
        self,
        *,
        task_id: str,
        predicted_label: str,
        confidence: Mapping[str, Any] | None,
        intent: str,
        question: str | None,
        language: str = "en",
    ) -> Mapping[str, Any]:
        mapping = self._inner.retrieve(
            task_id=task_id,
            predicted_label=predicted_label,
            confidence=confidence,
            intent=intent,
            question=question,
            language=language,
        )
        result = dict(mapping)
        inner = result.get("pack")
        if "input" not in result and isinstance(inner, Mapping):
            # D-32 wrapper from GraphRAGRetriever: hand the pipeline the raw
            # pack it is pinned to. FixtureRetriever already returns the raw
            # pack (it carries "input"), so it passes through untouched.
            return dict(inner)
        return result

    def attribution_snapshot(self) -> Mapping[str, Any]:
        snapshot = getattr(self._rag, "registry_snapshot", None)
        if isinstance(snapshot, Mapping):
            data = dict(snapshot)
        elif hasattr(snapshot, "model_dump"):
            data = snapshot.model_dump(mode="json")
        else:
            data = {}
        if not isinstance(data, dict) or not data.get("sources"):
            raise ValueError("opened index carries no registry snapshot.")
        return data


def _check_embedder_match(manifest_embedder: Any, query_embedder: str) -> str:
    """The manifest embedder provider must equal ``spec["query_embedder"]``.

    Returns the manifest embedder key. Raises ``index_incompatible``
    (``embedder_mismatch``) otherwise — the worker never silently embeds
    with the wrong model.
    """
    from wsi_ai.knowledge.errors import IndexIncompatibleError
    from wsi_ai.retrieval import knowledge_io

    key = manifest_embedder.get("key") if isinstance(manifest_embedder, Mapping) else None
    provider = None
    if isinstance(key, str) and key:
        try:
            provider = knowledge_io.resolve_embedder_spec(key).provider
        except (KeyError, AttributeError, ValueError):
            provider = None
    if provider != query_embedder:
        raise IndexIncompatibleError(
            "the index embedder provider differs from the requested query embedder.",
            reason="embedder_mismatch",
            detail=f"manifest={provider} requested={query_embedder}",
        )
    return key


def _open_retriever(spec: Mapping[str, Any]) -> Any:
    """Fixture retriever or the R-46 production adapter (D-30)."""
    from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever

    if spec.get("retriever") == "fixture":
        return FixtureRetriever(allow_fake_llm=bool(spec.get("allow_fake_llm")))
    from wsi_ai.knowledge.embedders import FakeHashEmbedder
    from wsi_ai.retrieval import knowledge_io
    from wsi_ai.retrieval.config import RetrievalSettings
    from wsi_ai.retrieval.embedding import make_query_embedder
    from wsi_ai.retrieval.index import open_rag_index
    from wsi_ai.retrieval.retriever import GraphRAGRetriever

    settings = RetrievalSettings.from_env(
        os.environ,
        indexes_dir=Path(spec["indexes_dir"]),
        knowledge_dir=Path(spec["knowledge_dir"]),
        ollama_host=spec.get("ollama_host"),
    )
    query_embedder = spec.get("query_embedder", "ollama")
    manifest = knowledge_io.read_index_manifest(
        Path(spec["indexes_dir"]), spec["index_id"]
    )
    manifest_embedder = manifest.embedder if hasattr(manifest, "embedder") else {}
    key = _check_embedder_match(manifest_embedder, query_embedder)
    if query_embedder == "fake":
        embedder: Any = FakeHashEmbedder(
            knowledge_io.resolve_embedder_spec(key), environ=os.environ
        )
        rag = open_rag_index(settings, spec["index_id"], embedder=embedder)
        inner = GraphRAGRetriever(rag, embedder)
    else:
        rag = open_rag_index(settings, spec["index_id"])
        embedder = make_query_embedder(
            dict(manifest_embedder),
            host=spec.get("ollama_host"),
            timeout_s=settings.embed_timeout_s,
            environ=os.environ,
        )
        inner = GraphRAGRetriever(rag, embedder)
    return RetrieverAdapter(rag, inner)


def _resolve_result(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Reload the inference result; refuse stale slides and stale pipelines."""
    from wsi_ai.generation.errors import ModelUnavailableError
    from wsi_ai.inference.results import load_inference_result
    from wsi_ai.slide_identity import slide_file_version
    from wsi_ai.workers.errors import StaleSlideError
    from wsi_ai.workers.pipeline_gate import require_current_pipeline

    slide_path = spec.get("slide_path")
    try:
        current = slide_file_version(slide_path) if slide_path else None
    except OSError:
        current = None
    if current is None or current != spec.get("expected_slide_version"):
        raise StaleSlideError(
            "The slide file changed after the inference was computed; run the analysis again."
        )
    result = load_inference_result(
        Path(spec["processed_dir"]), spec["slide_id"], spec["inference_id"]
    )
    if not isinstance(result, dict):
        raise ModelUnavailableError("No completed prediction is available for this slide.")
    require_current_pipeline(result, test_mode=bool(spec.get("pipeline_test_mode")))
    return result


def _run_common(
    spec: Mapping[str, Any],
    progress: Callable[..., None] | None,
    *,
    kind: str,
) -> tuple[Any, Any, Any, Any, Any, Any, dict[str, Any]]:
    """Shared runner setup: settings, result gate, provider/retriever/engine/texts/glossary/audit/cache."""
    import dataclasses

    from wsi_ai.generation.audit import AuditStore
    from wsi_ai.generation.config import GenerationSettings
    from wsi_ai.generation.glossary import load_glossary
    from wsi_ai.generation.provider import make_provider
    from wsi_ai.generation.safety.engine import SafetyEngine
    from wsi_ai.generation.safety_texts import load_text_set
    from wsi_ai.workers.answer_cache import FileAnswerCache, answer_cache_root
    from wsi_ai.workers.assistant_store import AssistantStore

    # The llm mapping carries no test-double flags (no mapping keys by
    # design, R-45); the spec-level flags overlay here so the provider and
    # the test-double gates see the job's test mode. Identity is unaffected
    # (neither flag is an identity component).
    gs = dataclasses.replace(
        GenerationSettings.from_mapping(spec["llm"]),
        allow_fake_llm=bool(spec.get("allow_fake_llm")),
        allow_synthetic=bool(spec.get("allow_synthetic_models")),
    )
    result = _resolve_result(spec)
    provider = make_provider(gs)
    retriever = _open_retriever(spec)
    texts = load_text_set()
    glossary = load_glossary(Path(spec["knowledge_dir"]))
    engine = SafetyEngine("rules_v1")
    audit = AuditStore(Path(spec["audit_db"]), store_raw=gs.audit_store_raw)
    cache = FileAnswerCache(
        answer_cache_root(Path(spec["processed_dir"]), spec["slide_id"])
    )
    store = AssistantStore(Path(spec["assistant_db"]))
    if progress is not None:
        try:
            progress("starting", None, None, None)
        except TypeError:
            pass
    _LOGGER.info("assistant %s job started kind=%s", kind, kind)
    return gs, result, provider, retriever, engine, texts, glossary, {
        "audit": audit,
        "cache": cache,
        "store": store,
    }


def run_insight_report_job(
    spec: Mapping[str, Any], progress: Callable[..., None] | None = None
) -> dict[str, Any]:
    """Run one insight report job; return pointers only (D-30)."""
    from wsi_ai.generation.errors import error_code_for as _gen_code  # noqa: F401
    from wsi_ai.generation.pipeline import GenerationRequest, run_generation
    from wsi_ai.workers.analysis_worker import classify_error
    from wsi_ai.workers.assistant_store import AssistantStore
    from wsi_ai.workers.errors import IdentityMismatchError

    _ = _gen_code  # ensure the generation mapper is importable for classify_error
    store = AssistantStore(Path(spec["assistant_db"]))
    job_id = spec.get("_job_id")
    insight_id = spec["insight_id"]
    store.mark_insight(insight_id, status="running", job_id=job_id)
    try:
        from wsi_ai.evidence_io import canonical_json_bytes as _canonical

        gs, result, provider, retriever, engine, texts, glossary, parts = _run_common(
            spec, progress, kind="insight_report"
        )
        outcome = run_generation(
            GenerationRequest(
                kind="insight",
                language=spec["language"],
                inference_result=result,
                job_id=job_id,
                slide_id=spec["slide_id"],
                model_weights_sha256=spec.get("model_weights_sha256"),
                allow_synthetic=bool(spec.get("allow_synthetic_models")),
                allow_fake_llm=bool(spec.get("allow_fake_llm")),
            ),
            retriever=retriever,
            provider=provider,
            engine=engine,
            texts=texts,
            glossary=glossary,
            audit=parts["audit"],
            cache=parts["cache"],
            settings=gs,
            on_stage=progress,
        )
        if outcome.answer_id != insight_id:
            raise IdentityMismatchError(
                f"pipeline answer id {outcome.answer_id} differs from {insight_id}."
            )
        if outcome.identity is None:
            raise IdentityMismatchError("pipeline returned no identity for a report job.")
        identity = parts["cache"].read_identity(outcome.answer_id) or {}
        answer_sha256 = identity.get("answer_sha256")
        if not answer_sha256:
            raise IdentityMismatchError("published artifacts carry no answer sha.")
        if progress is not None:
            try:
                progress("persisting", None, None, None)
            except TypeError:
                pass
        store.mark_insight(
            insight_id,
            status="completed",
            request_id=outcome.request_id,
            outcome=outcome.outcome,
            synthetic=outcome.synthetic,
            honesty_level=outcome.honesty_level,
            identity_json=_canonical(outcome.identity.to_dict()).decode("utf-8"),
            answer_sha256=answer_sha256,
        )
        return {
            "insight_id": insight_id,
            "outcome": outcome.outcome,
            "request_id": outcome.request_id,
            "cache_hit": outcome.cache_hit,
        }
    except Exception as exc:
        code, message = classify_error(exc, torch_free=True)
        store.mark_insight(
            insight_id, status="failed", error_code=code, error_message=message
        )
        raise


def run_insight_followup_job(
    spec: Mapping[str, Any], progress: Callable[..., None] | None = None
) -> dict[str, Any]:
    """Run one follow-up job; complete every active turn sharing the answer id (D-30)."""
    import json as _json

    from wsi_ai.generation.contracts import SanitizedQuestion
    from wsi_ai.generation.errors import error_code_for as _gen_code  # noqa: F401
    from wsi_ai.generation.pipeline import GenerationRequest, run_generation
    from wsi_ai.workers.analysis_worker import classify_error
    from wsi_ai.workers.assistant_store import AssistantStore
    from wsi_ai.workers.errors import IdentityMismatchError

    _ = _gen_code  # ensure the generation mapper is importable for classify_error
    store = AssistantStore(Path(spec["assistant_db"]))
    job_id = spec.get("_job_id")
    answer_id = spec["answer_id"]
    store.mark_turn(spec["qa_id"], status="running", job_id=job_id)
    try:
        gs, result, provider, retriever, engine, texts, glossary, parts = _run_common(
            spec, progress, kind="insight_followup"
        )
        turn = store.get_turn(spec["qa_id"])
        if turn is None:
            raise IdentityMismatchError(f"turn {spec['qa_id']} is missing.")
        sanitized = SanitizedQuestion(**_json.loads(turn["sanitized_json"]))
        outcome = run_generation(
            GenerationRequest(
                kind="followup",
                language=spec["language"],
                inference_result=result,
                sanitized=sanitized,
                suggested_key=turn.get("suggested_key"),
                job_id=job_id,
                slide_id=spec["slide_id"],
                model_weights_sha256=spec.get("model_weights_sha256"),
                allow_synthetic=bool(spec.get("allow_synthetic_models")),
                allow_fake_llm=bool(spec.get("allow_fake_llm")),
            ),
            retriever=retriever,
            provider=provider,
            engine=engine,
            texts=texts,
            glossary=glossary,
            audit=parts["audit"],
            cache=parts["cache"],
            settings=gs,
            on_stage=progress,
        )
        if outcome.answer_id != answer_id:
            raise IdentityMismatchError(
                f"pipeline answer id {outcome.answer_id} differs from {answer_id}."
            )
        if outcome.identity is None:
            raise IdentityMismatchError("pipeline returned no identity for a follow-up job.")
        identity = parts["cache"].read_identity(outcome.answer_id) or {}
        answer_sha256 = identity.get("answer_sha256")
        if not answer_sha256:
            raise IdentityMismatchError("published artifacts carry no answer sha.")
        if progress is not None:
            try:
                progress("persisting", None, None, None)
            except TypeError:
                pass
        store.complete_turns_for_answer(
            answer_id,
            request_id=outcome.request_id,
            outcome=outcome.outcome,
            synthetic=outcome.synthetic,
            honesty_level=outcome.honesty_level,
            answer_sha256=answer_sha256,
            job_id=job_id,
        )
        return {
            "answer_id": answer_id,
            "outcome": outcome.outcome,
            "request_id": outcome.request_id,
            "cache_hit": outcome.cache_hit,
        }
    except Exception as exc:
        code, message = classify_error(exc, torch_free=True)
        store.fail_turns_for_answer(answer_id, code, message)
        raise
