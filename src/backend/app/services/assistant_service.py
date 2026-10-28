"""Assistant service: insights, follow-ups, conversations, evidence (14-02 Task 3, D-27..D-32).

Only ``assistant_service.py`` (plus ``assistant_status.py`` in 14-03) calls
Phase 13 helpers on the API side (D-01). The API never imports
``wsi_ai.retrieval`` (D-03): production ``ins_``/``ans_`` identities are
derived from the index manifest plus the query templates with the Phase 12
facts mirrored below (constants cite their owner lines; the backend parity
test recomputes them against the real objects). Fixture-mode identities use
the ``FixtureRetriever`` markers with no index reads and no Ollama calls.

Every generation/QA/evidence entry point gates on ``assistant_enabled``
(503 ``assistant_disabled``); status plus texts still answer.
"""

from __future__ import annotations

import json
import logging
import time
import unicodedata
import urllib.request
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Mapping

import yaml
from wsi_ai.evidence_io import canonical_json_bytes
from wsi_ai.generation.attribution import (
    RegistrySnapshotResolver,
    select_snippet,
)
from wsi_ai.generation.audit import AuditStore
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.glossary import load_glossary
from wsi_ai.generation.identity import (
    IdentityComponents,
    components_for,
    compute_answer_id,
    compute_insight_id,
)
from wsi_ai.generation.pipeline import answer_router_terminal
from wsi_ai.generation.render import render_urgent_block
from wsi_ai.generation.router import route_question
from wsi_ai.generation.sanitize import InvalidQuestionError, sanitize_question
from wsi_ai.generation.safety_texts import (
    check_text_sets_disjoint,
    load_suggested_questions,
    load_text_set,
    load_texts,
)
from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever
from wsi_ai.inference.results import INFERENCE_ID_PATTERN, INFERENCE_PIPELINE_VERSION
from wsi_ai.knowledge import index_files
from wsi_ai.knowledge.ids import CHUNK_ID_PATTERN
from wsi_ai.knowledge.registry import is_fixture_source
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, PROVENANCE_TRAINED
from wsi_ai.models.model_registry import (
    MODEL_UNAVAILABLE_MESSAGE,
    ModelNotFoundError,
    ModelRegistry,
)
from wsi_ai.workers.answer_cache import FileAnswerCache, answer_cache_root
from wsi_ai.workers.assistant_store import AssistantStore
from wsi_ai.workers.errors import InferencePipelineStaleError
from wsi_ai.workers.job_store import JobRecord
from wsi_ai.workers.pipeline_gate import require_current_pipeline

from app.core.config import Settings
from app.errors import (
    AssistantDisabledError,
    ConversationLimitError,
    ConversationNotFoundError,
    EvidenceNotFoundError,
    IndexIncompatibleHttpError,
    IndexUnavailableHttpError,
    InsightNotFoundError,
    InferenceNotFoundError,
    InferencePipelineStaleHttpError,
    LlmUnavailableError,
    ModelUnavailableError,
    QaTurnNotFoundError,
    QuestionEmptyError,
    QuestionTooLongError,
    SyntheticModelRefusedError,
    TurnInProgressError,
)
from app.schemas.analysis import JobInfo
from app.schemas.assistant import (
    CitationResponse,
    ConversationResponse,
    EvidenceChunkResponse,
    InsightResponse,
    LicenceResponse,
    AttributionResponse,
    ConversationLimits,
    QATurnResponse,
    SuggestedQuestion,
)

logger = logging.getLogger(__name__)

#: Merged text sets for the safety-texts route (D-32; Phase 15 D-05b appends
#: ``report_ui`` so its version, sha and review status travel in ``sets``).
TEXT_SETS = ("safety_texts", "assistant_ui", "report_ui")

#: Fields where citation/attribution URLs may appear (D-33 privacy scan).
EVIDENCE_URL_FIELDS = frozenset({"url", "citation", "locator", "attribution"})

#: Fixed public messages (no interpolation, no paths, no PIDs).
PUBLIC_MESSAGES: dict[str, str] = {
    "assistant_disabled": "AI Insight is disabled on this server.",
    "synthetic_model_refused": "This result is a synthetic test fixture, not a real prediction.",
}

# ---------------------------------------------------------------------------
# Phase 12 identity facts mirrored without importing wsi_ai.retrieval (D-03).
#
# Each constant cites its owner; the backend parity test recomputes every
# value against the real objects over a real index, so any Phase 12 change
# fails that test loudly instead of silently forking ins_/ans_.
# ---------------------------------------------------------------------------
#: wsi_ai/retrieval/__init__.py: RETRIEVER_VERSION.
_MIRRORED_RETRIEVER_VERSION = "graphrag-rrf-1.0.1"
#: wsi_ai/retrieval/config.py: RetrieverConfig defaults (asdict, sorted keys).
_MIRRORED_RETRIEVER_CONFIG: dict[str, Any] = {
    "mode": "hybrid",
    "k_vec": 20,
    "k_vec_overfetch": 5,
    "similarity_floor": 0.40,
    "rrf_k": 60,
    "w_question": 1.0,
    "w_kg": 0.7,
    "max_items": 6,
    "max_tokens_est": 1800,
    "per_source_cap": 3,
    "dedup_span_overlap": 0.5,
    "dedup_cosine": 0.95,
    "kg_terms_cap": 8,
    "max_facts": 16,
    "question_max_chars": 1000,
    "reranker": "none",
}


def _mirrored_config_sha256() -> str:
    """``RetrieverConfig().config_sha256`` without the import (D-03)."""
    import hashlib

    return hashlib.sha256(canonical_json_bytes(_MIRRORED_RETRIEVER_CONFIG)).hexdigest()


def _mirrored_templates_sha256(templates_mapping: Mapping[str, Any]) -> str:
    """``QueryTemplates.from_mapping(...).sha256`` without the import (D-03)."""
    import hashlib

    return hashlib.sha256(canonical_json_bytes(dict(templates_mapping))).hexdigest()


def _mirrored_embedding_model_id(provider: str, model: str, digest: str) -> str:
    """``retrieval.canonical.embedding_model_id`` without the import (D-03)."""
    return f"{provider}:{model}@sha256:{digest}"


def _mirrored_retrieval_signature(
    qf_version: str, retriever_version: str, templates_sha256: str, config_sha256: str
) -> str:
    """``retrieval.canonical.retrieval_signature`` without the import (D-03)."""
    return (
        f"{qf_version}|{retriever_version}"
        f"|tpl:{templates_sha256[:12]}|cfg:{config_sha256[:12]}"
    )


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _block_text(block: Any) -> str:
    """Plain text of a rendered block (segment texts joined)."""
    segments = getattr(block, "segments", None) or []
    return "".join(getattr(segment, "text", None) or "" for segment in segments)


def _job_info(job: JobRecord | None) -> JobInfo | None:
    """Public job view for assistant responses (mirrors analysis _job_info)."""
    if job is None:
        return None
    return JobInfo(
        job_id=job.job_id,
        job_type=job.job_type,
        slide_id=job.slide_id,
        status=job.status,  # type: ignore[arg-type]
        stage=job.stage,
        progress_done=job.progress_done,
        progress_total=job.progress_total,
        message=job.message,
        result=job.result,
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        updated_at=job.updated_at,
        priority=job.priority,
        lane=None,
    )


def _tokens_out(job: JobRecord | None) -> int | None:
    """Raw generating-stage token count from the job record (never a percentage)."""
    if job is not None and job.stage == "generating" and isinstance(job.progress_done, int):
        return job.progress_done
    return None


class AssistantService:
    """Insight, Q&A, conversation, evidence and text serving (D-27..D-32)."""

    def __init__(
        self,
        settings: Settings,
        analysis_service: Any,
        job_service: Any,
        store: AssistantStore,
        status: Any = None,
    ) -> None:
        self.settings = settings
        self.analysis = analysis_service
        self.jobs = job_service
        self.store = store
        self.status = status  # 14-03 LLMStatusService; None until then (fallback preflight)
        self.processed_dir = settings.resolved_processed_dir
        self._generation_settings = GenerationSettings.from_env(settings.generation_env())
        self._texts = load_text_set()
        self._model_registry = ModelRegistry(
            settings.resolved_models_dir,
            allow_synthetic=settings.allow_synthetic_models,
        )
        self._glossary: Any | None = None
        self._audit: AuditStore | None = None

    # ------------------------------------------------------------ internals
    def _require_enabled(self) -> None:
        if not self.settings.assistant_enabled:
            raise AssistantDisabledError(PUBLIC_MESSAGES["assistant_disabled"])

    def _glossary_lazy(self) -> Any:
        if self._glossary is None:
            self._glossary = load_glossary(self.settings.resolved_knowledge_dir)
        return self._glossary

    def _audit_lazy(self) -> AuditStore:
        if self._audit is None:
            self._audit = AuditStore(
                self.settings.resolved_audit_db, store_raw=self.settings.audit_store_raw
            )
        return self._audit

    def _cache_for(self, slide_id: str) -> FileAnswerCache:
        return FileAnswerCache(answer_cache_root(self.processed_dir, slide_id))

    def _resolve_index_id(self) -> str | None:
        """Pin, else active.json, else None (file reads only, no Ollama calls)."""
        try:
            return index_files.read_active_index(
                self.settings.resolved_indexes_dir, self.settings.rag_index_id
            )
        except OSError:
            return None

    def _is_fixture_mode(self) -> bool:
        return self.settings.retriever == "fixture"

    def _https_or_null(self, url: Any) -> str | None:
        if isinstance(url, str) and url.startswith("https:"):
            return url
        return None

    def _production_index_identity(self, index_id: str) -> dict[str, Any]:
        """Retriever-equivalent identity from manifest plus templates (D-23).

        Raises the HTTP index errors (never a worker import, never Ollama).
        """
        try:
            manifest = index_files.read_index_manifest(
                self.settings.resolved_indexes_dir, index_id
            )
        except Exception as exc:
            if getattr(exc, "error_code", None) == "index_incompatible":
                raise IndexIncompatibleHttpError(str(exc)) from exc
            raise IndexUnavailableHttpError(
                f"Knowledge index '{index_id}' is unavailable."
            ) from exc
        templates_path = self.settings.resolved_knowledge_dir / "queries" / "templates.yaml"
        try:
            templates_mapping = yaml.safe_load(templates_path.read_bytes().decode("utf-8"))
        except OSError as exc:
            raise IndexUnavailableHttpError(
                f"Knowledge index '{index_id}' is unavailable."
            ) from exc
        except (ValueError, AttributeError) as exc:
            raise IndexIncompatibleHttpError(f"Knowledge templates are invalid: {exc}") from exc
        if not isinstance(templates_mapping, dict) or not templates_mapping.get("qf_version"):
            raise IndexIncompatibleHttpError("Knowledge templates carry no qf_version.")
        embedder = manifest.embedder if isinstance(manifest.embedder, dict) else {}
        try:
            model_id = _mirrored_embedding_model_id(
                str(embedder["provider"]), str(embedder["model"]), str(embedder["digest"])
            )
        except KeyError as exc:
            raise IndexIncompatibleHttpError(
                "Knowledge index manifest carries no usable embedder."
            ) from exc
        qf_version = str(templates_mapping["qf_version"])
        templates_sha = _mirrored_templates_sha256(templates_mapping)
        return {
            "index_id": manifest.index_id,
            "kg_version": manifest.kg_version,
            "qf_version": qf_version,
            "retriever_version": _MIRRORED_RETRIEVER_VERSION,
            "embedding_model_id": model_id,
            "retrieval_signature": _mirrored_retrieval_signature(
                qf_version, _MIRRORED_RETRIEVER_VERSION, templates_sha,
                _mirrored_config_sha256(),
            ),
        }

    def _index_identity(self) -> Mapping[str, Any]:
        """Fixture markers in fixture mode, else the production derivation."""
        if self._is_fixture_mode():
            return FixtureRetriever(allow_fake_llm=True).index_identity()
        index_id = self._resolve_index_id()
        if index_id is None:
            raise IndexUnavailableHttpError("No knowledge index is active.")
        return self._production_index_identity(index_id)

    def _synthetic_for(self, result: Mapping[str, Any]) -> bool:
        return bool(
            result.get("model_provenance") == PROVENANCE_SYNTHETIC or self._is_fixture_mode()
        )

    def _insight_components(
        self, inference_id: str, language: str, result: Mapping[str, Any]
    ) -> IdentityComponents:
        return components_for(
            "insight",
            inference_id=inference_id,
            index_identity=self._index_identity(),
            language=language,  # type: ignore[arg-type]
            synthetic=self._synthetic_for(result),
            settings=self._generation_settings,
            texts=self._texts,
            glossary=self._glossary_lazy(),
        )

    def _answer_components(
        self,
        inference_id: str,
        language: str,
        result: Mapping[str, Any],
        question_id_text: str,
        *,
        router_terminal: bool = False,
    ) -> IdentityComponents:
        return components_for(
            "followup",
            inference_id=inference_id,
            index_identity=None if router_terminal else self._index_identity(),
            language=language,  # type: ignore[arg-type]
            synthetic=self._synthetic_for(result),
            settings=None if router_terminal else self._generation_settings,
            texts=self._texts,
            glossary=None if router_terminal else self._glossary_lazy(),
            question_id_text=question_id_text,
            router_terminal=router_terminal,
        )

    # ------------------------------------------------------------ preflight
    def _preflight(self, language: str) -> None:
        """Refuse submission while a dependency is down (D-38 fallback).

        14-02 runs without the 14-03 status service: fake/test doubles pass
        (their failures surface as honest job codes), the real Ollama
        provider gets a single reachability probe, and the index resolve is
        manifest-level only. Router-terminal questions and valid cached
        artifacts skip preflight entirely. 14-03 replaces this body with the
        snapshot mapping and keeps the same error codes.
        """
        self._require_enabled()
        if self.status is not None:
            snapshot = self.status.snapshot(language)
            for reason in snapshot.get("reasons", []):
                self._raise_for_reason(reason)
            return
        if self._generation_settings.provider == "fake":
            return
        probe_url = self._generation_settings.host.rstrip("/") + "/api/version"
        try:
            with urllib.request.urlopen(probe_url, timeout=self.settings.ollama_probe_timeout_s):
                pass
        except Exception as exc:
            from app.errors import LlmUnavailableError as _LlmUnavailable

            raise _LlmUnavailable(
                "The local language model service is not running."
            ) from exc
        try:
            self._index_identity()
        except (IndexUnavailableHttpError, IndexIncompatibleHttpError):
            raise

    def _raise_for_reason(self, reason: str) -> None:
        from app import errors as _errors

        mapping = {
            "assistant_disabled": _errors.AssistantDisabledError,
            "llm_unavailable": _errors.LlmUnavailableError,
            "llm_unsupported_version": _errors.LlmUnsupportedVersionError,
            "llm_model_missing": _errors.LlmModelMissingError,
            "llm_digest_mismatch": _errors.LlmDigestMismatchError,
            "index_unavailable": _errors.IndexUnavailableHttpError,
            "index_incompatible": _errors.IndexIncompatibleHttpError,
        }
        cls = mapping.get(reason)
        if cls is not None:
            raise cls(reason)

    # ------------------------------------------------------------ reconcile
    def _reconcile_insight(self, row: dict[str, Any]) -> dict[str, Any]:
        """Reconcile one active insight row by dedup key (D-26)."""
        if row["status"] not in ("queued", "running"):
            return row
        job = self.jobs.latest(row["insight_id"])
        if job is None:
            if row["job_id"] is None and AssistantStore.is_young_null_job_row(row["created_at"]):
                return row
            return self.store.mark_insight(
                row["insight_id"], status="failed", error_code="internal_error",
                error_message="The insight job is missing.",
            )
        if job.status in ("queued", "running"):
            if row["job_id"] != job.job_id:
                return self.store.mark_insight(row["insight_id"], job_id=job.job_id)
            return row
        if job.status == "failed":
            try:
                self._audit_lazy().finish_orphaned(job.job_id, "interrupted")
            except Exception:  # audit gaps must not break reads
                logger.warning("finish_orphaned failed for %s", job.job_id, exc_info=True)
            return self.store.mark_insight(
                row["insight_id"], status="failed", error_code=job.error_code,
                error_message=job.error_message,
            )
        # Job completed but the row is not: complete from artifacts or mark missing.
        cache = self._cache_for(row["slide_id"])
        identity = cache.read_identity(row["insight_id"])
        answer_sha = (identity or {}).get("answer_sha256")
        if answer_sha and cache.read_answer(row["insight_id"], expected_sha256=answer_sha):
            result_pointers = job.result if isinstance(job.result, dict) else {}
            return self.store.mark_insight(
                row["insight_id"], status="completed",
                request_id=result_pointers.get("request_id"),
                outcome=result_pointers.get("outcome"),
                answer_sha256=answer_sha,
            )
        return self.store.mark_insight(
            row["insight_id"], status="failed", error_code="artifact_missing",
            error_message="A stored answer artifact is missing; please submit the request again.",
        )

    def reconcile_all(self) -> None:
        """Reconcile every queued/running row (lifespan, after job_service.start)."""
        try:
            active = self.store.active_rows()
        except Exception:
            logger.warning("assistant reconcile_all: store unreadable", exc_info=True)
            return
        for row in active.get("insights", []):
            try:
                self._reconcile_insight(row)
            except Exception:
                logger.warning("assistant reconcile insight %s failed", row.get("insight_id"), exc_info=True)

    # ------------------------------------------------------------ insight
    def _fresh_or_404(self, inference_id: str) -> Any:
        if not isinstance(inference_id, str) or not INFERENCE_ID_PATTERN.fullmatch(inference_id):
            raise InferenceNotFoundError(f"Inference '{inference_id}' not found.")
        return self.analysis.require_fresh_inference(inference_id)

    def _check_synthetic(self, result: Mapping[str, Any]) -> None:
        if (
            result.get("model_provenance") == PROVENANCE_SYNTHETIC
            and not self.settings.allow_synthetic_models
        ):
            raise SyntheticModelRefusedError(PUBLIC_MESSAGES["synthetic_model_refused"])

    def _load_contract_or_404(self, model_id: str) -> Any:
        try:
            return self._model_registry.load_contract(model_id)
        except ModelNotFoundError as exc:
            raise ModelUnavailableError(MODEL_UNAVAILABLE_MESSAGE) from exc

    def _spec_base(
        self, fresh: Any, result: Mapping[str, Any], language: str, index_id: str | None
    ) -> dict[str, Any]:
        record = fresh.record
        slide_version = str(self.analysis.registry.file_version(record.abs_path))
        return {
            "kind_version": 1,
            "inference_id": result["inference_id"],
            "slide_id": fresh.slide_id,
            "slide_path": str(record.abs_path),
            "expected_slide_version": slide_version,
            "language": language,
            "index_id": index_id,
            "model_id": result.get("model_id"),
            "processed_dir": str(self.processed_dir.resolve()),
            "models_dir": str(self.settings.resolved_models_dir.resolve()),
            "indexes_dir": str(self.settings.resolved_indexes_dir.resolve()),
            "knowledge_dir": str(self.settings.resolved_knowledge_dir.resolve()),
            "assistant_db": str(self.settings.assistant_db_path.resolve()),
            "audit_db": str(self.settings.resolved_audit_db.resolve()),
            "retriever": self.settings.retriever,
            "llm": self._generation_settings.to_mapping(),
            "allow_synthetic_models": self.settings.allow_synthetic_models,
            "allow_fake_llm": self.settings.allow_fake_llm,
            "pipeline_test_mode": self.settings.pipeline_test_mode,
            "query_embedder": self.settings.assistant_query_embedder,
            "ollama_host": self.settings.ollama_host,
            "gpu_lease_wait_s": self.settings.gpu_lease_wait_s,
        }

    def create_insight(self, inference_id: str, language: str) -> InsightResponse:
        """POST /inference/{id}/insight: 200 cached, else 202 queued/running (D-28)."""
        self._require_enabled()
        fresh = self._fresh_or_404(inference_id)
        result = fresh.result
        try:
            require_current_pipeline(
                result, test_mode=self.settings.pipeline_test_mode
            )
        except InferencePipelineStaleError as exc:
            raise InferencePipelineStaleHttpError(str(exc)) from exc
        self._check_synthetic(result)
        contract = self._load_contract_or_404(str(result.get("model_id")))
        weights_sha = getattr(contract, "weights_sha256", None)
        components = self._insight_components(inference_id, language, result)
        insight_id = compute_insight_id(components)
        index_identity = components.to_dict()
        index_id = index_identity.get("index_id")
        row = self.store.get_insight(insight_id)
        cache = self._cache_for(fresh.slide_id)
        if row is not None and row["status"] == "completed":
            answer = cache.get(insight_id, components)
            if answer is not None:
                job = self.jobs.latest(insight_id)
                return self._insight_response(
                    row, fresh, language, answer=answer, job=job, is_current=True)
            row = self.store.mark_insight(
                insight_id, status="failed", error_code="artifact_missing",
                error_message="A stored answer artifact is missing; please submit the request again.",
            )
        if row is not None and row["status"] in ("queued", "running"):
            row = self._reconcile_insight(row)
            if row["status"] in ("queued", "running"):
                job = self.jobs.latest(insight_id)
                return self._insight_response(
                    row, fresh, language, answer=None, job=job, is_current=True)
            if row["status"] == "completed":
                answer = cache.get(insight_id, components)
                job = self.jobs.latest(insight_id)
                return self._insight_response(
                    row, fresh, language, answer=answer, job=job, is_current=True)
        self._preflight(language)
        self.store.upsert_insight_queued(
            insight_id=insight_id, inference_id=inference_id, slide_id=fresh.slide_id,
            model_id=str(result.get("model_id")), language=language, index_id=index_id,
            identity_json=json.dumps(components.to_dict(), sort_keys=True),
            honesty_level=(
                "SYNTHETIC-TESTED" if components.synthetic else "TRAINED-ON-REAL"),
            synthetic=components.synthetic,
        )
        # A previously failed row restarts clean for the new attempt.
        self.store.mark_insight(
            insight_id, status="queued", job_id=None, request_id=None, outcome=None,
            error_code=None, error_message=None, answer_sha256=None,
        )
        spec = self._spec_base(fresh, result, language, index_id)
        spec.update({"insight_id": insight_id, "model_weights_sha256": weights_sha})
        _record, _created = self.jobs.submit("insight_report", fresh.slide_id, insight_id, spec)
        job = self.jobs.latest(insight_id)
        row = self.store.get_insight(insight_id)
        assert row is not None
        if row["job_id"] != (job.job_id if job else None):
            row = self.store.mark_insight(insight_id, job_id=job.job_id if job else None)
        return self._insight_response(row, fresh, language, answer=None, job=job, is_current=True)

    def get_insight(self, insight_id: str) -> InsightResponse:
        """GET /insights/{id}: polling target, never generates (D-27)."""
        self._require_enabled()
        from wsi_ai.workers.assistant_store import INSIGHT_ID_PATTERN

        if not isinstance(insight_id, str) or not INSIGHT_ID_PATTERN.fullmatch(insight_id):
            raise InsightNotFoundError(f"Insight '{insight_id}' not found.")
        row = self.store.get_insight(insight_id)
        if row is None:
            raise InsightNotFoundError(f"Insight '{insight_id}' not found.")
        row = self._reconcile_insight(row)
        fresh = self._fresh_or_404(row["inference_id"])
        language = row["language"]
        answer = None
        if row["status"] == "completed":
            components = self._insight_components(row["inference_id"], language, fresh.result)
            answer = self._cache_for(fresh.slide_id).get(insight_id, components)
            if answer is None:
                row = self.store.mark_insight(
                    insight_id, status="failed", error_code="artifact_missing",
                    error_message="A stored answer artifact is missing;"
                    " please submit the request again.",
                )
        job = self.jobs.latest(insight_id)
        return self._insight_response(row, fresh, language, answer=answer, job=job, is_current=True)

    def get_insight_for_inference(self, inference_id: str, language: str) -> InsightResponse:
        """GET /inference/{id}/insight: current row else latest (is_current:false), never generates."""
        self._require_enabled()
        fresh = self._fresh_or_404(inference_id)
        result = fresh.result
        try:
            require_current_pipeline(result, test_mode=self.settings.pipeline_test_mode)
        except InferencePipelineStaleError as exc:
            raise InferencePipelineStaleHttpError(str(exc)) from exc
        components = self._insight_components(inference_id, language, result)
        insight_id = compute_insight_id(components)
        row = self.store.get_insight(insight_id)
        if row is not None:
            row = self._reconcile_insight(row)
            answer = None
            if row["status"] == "completed":
                answer = self._cache_for(fresh.slide_id).get(insight_id, components)
            job = self.jobs.latest(insight_id)
            return self._insight_response(row, fresh, language, answer=answer, job=job, is_current=True)
        latest = self.store.latest_insight(inference_id, language)
        if latest is None:
            raise InsightNotFoundError(f"No insight for inference '{inference_id}'.")
        job = self.jobs.latest(latest["insight_id"])
        return self._insight_response(latest, fresh, language, answer=None, job=job, is_current=False)

    def _insight_response(
        self, row: dict[str, Any], fresh: Any, language: str,
        *, answer: Any, job: JobRecord | None, is_current: bool,
    ) -> InsightResponse:
        return InsightResponse(
            insight_id=row["insight_id"],
            inference_id=row["inference_id"],
            slide_id=row["slide_id"],
            language=language,  # type: ignore[arg-type]
            status=row["status"],
            stage=job.stage if job else None,
            tokens_out=_tokens_out(job),
            job=_job_info(job),
            outcome=row.get("outcome"),
            answer=answer,
            error_code=row.get("error_code"),
            error_message=row.get("error_message"),
            synthetic=bool(row.get("synthetic")),
            honesty_level=row.get("honesty_level"),
            index_id=row.get("index_id"),
            is_current=is_current,
            stale=False,
            created_at=row.get("created_at"),
            finished_at=row.get("finished_at"),
        )

    # ------------------------------------------------------------ follow-up
    def _served_suggested_key(self, suggested_key: str | None, language: str) -> str | None:
        if not suggested_key:
            return None
        served = {entry["key"] for entry in load_suggested_questions(language)}
        return suggested_key if suggested_key in served else None

    def ask(
        self, inference_id: str, question: str, language: str, suggested_key: str | None = None
    ) -> QATurnResponse:
        """POST /inference/{id}/followups: 200 terminal/cached, else 202 job (D-29)."""
        self._require_enabled()
        fresh = self._fresh_or_404(inference_id)
        result = fresh.result
        self._check_synthetic(result)
        self._load_contract_or_404(str(result.get("model_id")))
        nfc_len = len(unicodedata.normalize("NFC", question))
        if nfc_len > self.settings.qa_max_question_chars:
            raise QuestionTooLongError(
                f"The question is too long ({nfc_len} characters).")
        try:
            sq = sanitize_question(question)
        except InvalidQuestionError as exc:
            raise QuestionEmptyError("The question is empty.") from exc
        decision = route_question(sq, language)  # type: ignore[arg-type]
        served_key = self._served_suggested_key(suggested_key, language)
        conv = self.store.get_or_create_conversation(
            inference_id=inference_id, slide_id=fresh.slide_id, language=language)
        existing = self.store.turns(conv["conversation_id"])
        if len(existing) >= self.settings.qa_max_turns:
            raise ConversationLimitError("This conversation has reached its turn limit.")
        if self.store.active_turn(conv["conversation_id"]) is not None:
            raise TurnInProgressError("Another question in this conversation is still running.")
        audit = self._audit_lazy()
        allow_synthetic = self.settings.allow_synthetic_models
        allow_fake = self.settings.allow_fake_llm
        if decision.terminal:
            terminal = answer_router_terminal(
                sanitized=sq, language=language,  # type: ignore[arg-type]
                inference_result=result, audit=audit, texts=self._texts,
                allow_synthetic=allow_synthetic, allow_fake_llm=allow_fake,
                suggested_key=served_key,
            )
            assert terminal is not None
            return self._persist_terminal_turn(
                fresh, conv, sq, served_key, decision, terminal, language)
        try:
            require_current_pipeline(result, test_mode=self.settings.pipeline_test_mode)
        except InferencePipelineStaleError as exc:
            if decision.urgent_first:
                return self._answer_urgent_only(
                    fresh, conv, sq, served_key, decision, language, audit,
                    allow_synthetic, allow_fake)
            raise InferencePipelineStaleHttpError(str(exc)) from exc
        components = self._answer_components(
            inference_id, language, result, sq.id_text)
        answer_id = compute_answer_id(components)
        cache = self._cache_for(fresh.slide_id)
        cached = cache.get(answer_id, components)
        if cached is not None:
            turn = self._add_completed_turn(
                conv, sq, served_key, decision, answer_id, cached, cache, language, index_identity=components.to_dict())
            job = self.jobs.latest(answer_id)
            return self._turn_response(turn, fresh, job, language)
        self._preflight(language)
        turn = self.store.add_turn(
            qa_id="qa_" + uuid.uuid4().hex[:16],
            conversation_id=conv["conversation_id"],
            question_text=sq.text, question_id_text=sq.id_text,
            question_sha256=sq.raw_sha256, redactions=sq.redactions,
            truncated=sq.truncated, sanitized_json=sq.model_dump_json(),
            suggested_key=served_key, answer_id=answer_id,
            route_category=decision.category, route_urgent=decision.urgent_first,
            router_version=decision.router_version,
            injection_flags_json=json.dumps(list(sq.injection_flags)),
            index_id=components.to_dict().get("index_id"),
            status="queued", honesty_level=(
                "SYNTHETIC-TESTED" if components.synthetic else "TRAINED-ON-REAL"),
            synthetic=components.synthetic,
        )
        spec = self._spec_base(fresh, result, language, components.to_dict().get("index_id"))
        spec.update({
            "qa_id": turn["qa_id"], "answer_id": answer_id,
            "model_weights_sha256": getattr(
                self._load_contract_or_404(str(result.get("model_id"))), "weights_sha256", None),
        })
        self.jobs.submit("insight_followup", fresh.slide_id, answer_id, spec)
        job = self.jobs.latest(answer_id)
        turn = self.store.get_turn(turn["qa_id"])
        assert turn is not None
        if job is not None and turn["job_id"] != job.job_id:
            turn = self.store.mark_turn(turn["qa_id"], job_id=job.job_id)
            assert turn is not None
        urgent_notice = None
        if decision.urgent_first:
            urgent_notice = _block_text(render_urgent_block(language, self._texts))  # type: ignore[arg-type]
        response = self._turn_response(turn, fresh, job, language)
        response.urgent_notice = urgent_notice
        return response

    def _persist_terminal_turn(
        self, fresh: Any, conv: dict[str, Any], sq: Any, served_key: str | None,
        decision: Any, terminal: Any, language: str,
    ) -> QATurnResponse:
        cache = self._cache_for(fresh.slide_id)
        components = self._answer_components(
            fresh.result["inference_id"],
            language, fresh.result, sq.id_text, router_terminal=True)
        answer_id = terminal.answer_id
        # Terminal answers share one content-derived answer id per question
        # (D-29 dedup): reuse the published file when it is already there so
        # a repeated question cannot clobber an earlier turn's bytes with a
        # new request id and stale its recorded sha (report reads break).
        # Mirrors the non-terminal cache.get reuse above.
        if cache.get(answer_id, components) is None:
            cache.put(answer_id, components, terminal.answer, [], evidence_sha256="")
        identity = cache.read_identity(answer_id) or {}
        turn = self.store.add_turn(
            qa_id="qa_" + uuid.uuid4().hex[:16],
            conversation_id=conv["conversation_id"],
            question_text=sq.text, question_id_text=sq.id_text,
            question_sha256=sq.raw_sha256, redactions=sq.redactions,
            truncated=sq.truncated, sanitized_json=sq.model_dump_json(),
            suggested_key=served_key, answer_id=answer_id,
            route_category=decision.category, route_urgent=decision.urgent_first,
            router_version=decision.router_version,
            injection_flags_json=json.dumps(list(sq.injection_flags)),
            index_id=None, status="completed", request_id=terminal.request_id,
            outcome=terminal.answer.outcome,
            honesty_level=terminal.answer.provenance.honesty_level,
            synthetic=terminal.answer.synthetic,
            answer_sha256=identity.get("answer_sha256"),
        )
        return self._turn_response(turn, fresh, None, language)

    def _answer_urgent_only(
        self, fresh: Any, conv: dict[str, Any], sq: Any, served_key: str | None,
        decision: Any, language: str, audit: AuditStore,
        allow_synthetic: bool, allow_fake: bool,
    ) -> QATurnResponse:
        """Stale inference plus an urgent_first LLM route: urgent-only template, 200 (D-28)."""
        from wsi_ai.generation.contracts import RouteDecision

        forced = RouteDecision(
            category="urgent_symptoms", secondary=None, terminal=True,
            urgent_first=True, template_key="urgent_only",
            matched_rules=("urgent_symptoms",),
            router_version=decision.router_version,
        )
        terminal = answer_router_terminal(
            sanitized=sq, language=language,  # type: ignore[arg-type]
            inference_result=fresh.result, audit=audit, texts=self._texts,
            allow_synthetic=allow_synthetic, allow_fake_llm=allow_fake,
            suggested_key=served_key,
            route_fn=lambda _sq, _lang: forced,
        )
        assert terminal is not None
        return self._persist_terminal_turn(
            fresh, conv, sq, served_key, forced, terminal, language)

    def _add_completed_turn(
        self, conv: dict[str, Any], sq: Any, served_key: str | None, decision: Any,
        answer_id: str, answer: Any, cache: FileAnswerCache, language: str,
        *, index_identity: dict[str, Any],
    ) -> dict[str, Any]:
        identity = cache.read_identity(answer_id) or {}
        return self.store.add_turn(
            qa_id="qa_" + uuid.uuid4().hex[:16],
            conversation_id=conv["conversation_id"],
            question_text=sq.text, question_id_text=sq.id_text,
            question_sha256=sq.raw_sha256, redactions=sq.redactions,
            truncated=sq.truncated, sanitized_json=sq.model_dump_json(),
            suggested_key=served_key, answer_id=answer_id,
            route_category=decision.category, route_urgent=decision.urgent_first,
            router_version=decision.router_version,
            injection_flags_json=json.dumps(list(sq.injection_flags)),
            index_id=index_identity.get("index_id"),
            status="completed", request_id=None,
            outcome=getattr(answer, "outcome", None),
            honesty_level=getattr(getattr(answer, "provenance", None), "honesty_level", None),
            synthetic=bool(getattr(answer, "synthetic", False)),
            answer_sha256=identity.get("answer_sha256"),
        )

    def get_turn(self, qa_id: str) -> QATurnResponse:
        """GET /qa/{id}: polling target (D-27)."""
        self._require_enabled()
        from wsi_ai.workers.assistant_store import QA_ID_PATTERN

        if not isinstance(qa_id, str) or not QA_ID_PATTERN.fullmatch(qa_id):
            raise QaTurnNotFoundError(f"Q&A turn '{qa_id}' not found.")
        turn = self.store.get_turn(qa_id)
        if turn is None:
            raise QaTurnNotFoundError(f"Q&A turn '{qa_id}' not found.")
        conv = self.store.get_conversation(turn["conversation_id"])
        if conv is None:
            raise QaTurnNotFoundError(f"Q&A turn '{qa_id}' not found.")
        fresh = self._fresh_or_404(conv["inference_id"])
        answer = None
        if turn["status"] == "completed" and turn.get("answer_sha256"):
            answer = self._cache_for(fresh.slide_id).read_answer(
                turn["answer_id"], expected_sha256=turn["answer_sha256"])
        job = self.jobs.latest(turn["answer_id"])
        return self._turn_response(turn, fresh, job, conv["language"], answer=answer)

    def get_conversation(self, inference_id: str, language: str) -> ConversationResponse:
        """GET /inference/{id}/conversation: turns in order, empty when none (D-27)."""
        self._require_enabled()
        fresh = self._fresh_or_404(inference_id)
        conv = self.store.get_or_create_conversation(
            inference_id=inference_id, slide_id=fresh.slide_id, language=language)
        turns = [
            self._turn_response(turn, fresh, self.jobs.latest(turn["answer_id"]), language)
            for turn in self.store.turns(conv["conversation_id"])
        ]
        return ConversationResponse(
            conversation_id=conv["conversation_id"], inference_id=inference_id,
            language=language,  # type: ignore[arg-type]
            stale=False, turns=turns, limits=self._limits())

    def get_conversation_by_id(self, conversation_id: str) -> ConversationResponse:
        """GET /conversations/{id} (D-27)."""
        self._require_enabled()
        from wsi_ai.workers.assistant_store import CONVERSATION_ID_PATTERN

        if not isinstance(conversation_id, str) or not CONVERSATION_ID_PATTERN.fullmatch(
            conversation_id
        ):
            raise ConversationNotFoundError(f"Conversation '{conversation_id}' not found.")
        conv = self.store.get_conversation(conversation_id)
        if conv is None:
            raise ConversationNotFoundError(f"Conversation '{conversation_id}' not found.")
        fresh = self._fresh_or_404(conv["inference_id"])
        turns = [
            self._turn_response(
                turn, fresh, self.jobs.latest(turn["answer_id"]), conv["language"])
            for turn in self.store.turns(conv["conversation_id"])
        ]
        return ConversationResponse(
            conversation_id=conv["conversation_id"], inference_id=conv["inference_id"],
            language=conv["language"],  # type: ignore[arg-type]
            stale=False, turns=turns, limits=self._limits())

    def delete_conversation(self, conversation_id: str) -> list[str]:
        """DELETE /conversations/{id}: 409 while active, else cascade (D-25)."""
        self._require_enabled()
        from wsi_ai.workers.assistant_store import CONVERSATION_ID_PATTERN

        if not isinstance(conversation_id, str) or not CONVERSATION_ID_PATTERN.fullmatch(
            conversation_id
        ):
            raise ConversationNotFoundError(f"Conversation '{conversation_id}' not found.")
        conv = self.store.get_conversation(conversation_id)
        if conv is None:
            raise ConversationNotFoundError(f"Conversation '{conversation_id}' not found.")
        if self.store.active_turn(conversation_id) is not None:
            from app.errors import TurnInProgressError as _TurnInProgress

            raise _TurnInProgress("This conversation has a turn still running.")
        orphaned = self.store.delete_conversation(conversation_id)
        fresh_slide = conv["slide_id"]
        cache = self._cache_for(fresh_slide)
        for answer_id in orphaned:
            cache.delete(answer_id)
        return orphaned

    def _limits(self) -> ConversationLimits:
        return ConversationLimits(
            question_max_chars=self.settings.qa_max_question_chars,
            max_turns=self.settings.qa_max_turns,
        )

    def _turn_response(
        self, turn: dict[str, Any], fresh: Any, job: JobRecord | None, language: str, *,
        answer: Any = None,
    ) -> QATurnResponse:
        if answer is None and turn["status"] == "completed" and turn.get("answer_sha256"):
            answer = self._cache_for(fresh.slide_id).read_answer(
                turn["answer_id"], expected_sha256=turn["answer_sha256"])
        return QATurnResponse(
            qa_id=turn["qa_id"],
            conversation_id=turn["conversation_id"],
            inference_id=fresh.result["inference_id"],
            turn_index=turn["turn_index"],
            language=language,  # type: ignore[arg-type]
            question=turn["question_text"],
            suggested_key=turn.get("suggested_key"),
            router_category=turn.get("route_category"),
            urgent_notice=None,
            status=turn["status"],
            stage=job.stage if job else None,
            tokens_out=_tokens_out(job),
            job=_job_info(job),
            outcome=turn.get("outcome"),
            answer=answer,
            error_code=turn.get("error_code"),
            error_message=turn.get("error_message"),
            synthetic=bool(turn.get("synthetic")),
            honesty_level=turn.get("honesty_level"),
            created_at=turn.get("created_at"),
            finished_at=turn.get("finished_at"),
        )

    # ------------------------------------------------------------ evidence
    @lru_cache(maxsize=4)
    def _evidence_index(self, index_id: str) -> tuple[Any, Any]:
        """Cached (manifest, sources snapshot) per index (4-index LRU, D-31)."""
        manifest = index_files.read_index_manifest(
            self.settings.resolved_indexes_dir, index_id)
        snapshot = index_files.read_sources_snapshot(
            self.settings.resolved_indexes_dir / index_id)
        return manifest, snapshot

    def read_evidence(
        self, index_id: str, chunk_id: str, lang: Literal["en", "vi"]
    ) -> EvidenceChunkResponse:
        """GET /evidence/{index_id}/chunks/{chunk_id}: licence-aware chunk (D-31)."""
        self._require_enabled()
        if not isinstance(index_id, str) or not index_files.INDEX_ID_PATTERN.fullmatch(index_id):
            raise EvidenceNotFoundError(f"Evidence chunk '{chunk_id}' not found.")
        if not isinstance(chunk_id, str) or not CHUNK_ID_PATTERN.fullmatch(chunk_id):
            raise EvidenceNotFoundError(f"Evidence chunk '{chunk_id}' not found.")
        if self._is_fixture_mode():
            raise EvidenceNotFoundError(f"Evidence chunk '{chunk_id}' not found.")
        try:
            manifest, snapshot = self._evidence_index(index_id)
        except Exception as exc:
            raise EvidenceNotFoundError(f"Evidence chunk '{chunk_id}' not found.") from exc
        if getattr(manifest, "status", None) != "completed":
            raise EvidenceNotFoundError(f"Evidence chunk '{chunk_id}' not found.")
        if bool(getattr(manifest, "synthetic", False)) and not self.settings.allow_synthetic_corpus:
            raise EvidenceNotFoundError(f"Evidence chunk '{chunk_id}' not found.")
        chunk = index_files.read_chunk(
            self.settings.resolved_indexes_dir / index_id, chunk_id)
        if chunk is None:
            raise EvidenceNotFoundError(f"Evidence chunk '{chunk_id}' not found.")
        snapshot_mapping = snapshot.model_dump(mode="json")
        resolver = RegistrySnapshotResolver(snapshot_mapping)
        try:
            attribution = resolver.get(chunk.source_id)
        except KeyError as exc:
            raise EvidenceNotFoundError(f"Evidence chunk '{chunk_id}' not found.") from exc
        snippet, withheld = select_snippet(attribution, chunk.text)
        translation_notice = attribution.translation_notice if lang == "vi" else None
        return EvidenceChunkResponse(
            index_id=index_id,
            chunk_id=chunk.chunk_id,
            doc_id=chunk.doc_id,
            source_id=chunk.source_id,
            source_version=chunk.source_version,
            title=chunk.title,
            publisher=chunk.publisher,
            year=chunk.publication_year,
            section=chunk.section,
            guideline_context=chunk.guideline_context,
            citation=CitationResponse(
                text=chunk.citation.text, locator=chunk.citation.locator),
            url=self._https_or_null(attribution.url),
            licence=LicenceResponse(
                id=attribution.licence_id, display_excerpt=bool(attribution.display_excerpt)),
            language=chunk.language,
            snippet=snippet,
            snippet_withheld=withheld,
            attribution=AttributionResponse(
                credit_line=attribution.credit_line,
                translation_notice=translation_notice,
                as_at=attribution.as_at,
            ),
            retrieved_at=_utc_now(),
            source_status=self._source_status(chunk.source_id),
            fixture=bool(is_fixture_source(chunk.source_id, chunk.flags)),
        )

    def _source_status(self, source_id: str) -> str:
        """Live registry status of a source: active, revoked or unknown (D-31)."""
        try:
            data = yaml.safe_load(
                (self.settings.resolved_knowledge_dir / "sources.yaml").read_bytes().decode(
                    "utf-8"))
        except OSError:
            return "unknown"
        if not isinstance(data, dict):
            return "unknown"
        for entry in data.get("sources", []) or []:
            if isinstance(entry, dict) and entry.get("source_id") == source_id:
                return str(entry.get("status", "unknown"))
        return "unknown"

    # ------------------------------------------------------------ texts
    def merged_safety_texts(self, lang: Literal["en", "vi"]) -> tuple[list[dict[str, str]], dict[str, str], list[str]]:
        """Merged (sets, texts, unverified_keys) over TEXT_SETS (D-32)."""
        sets = check_text_sets_disjoint(*TEXT_SETS)
        merged = load_texts(lang, TEXT_SETS)
        unverified: list[str] = []
        infos: list[dict[str, str]] = []
        for text_set in sets:
            infos.append({
                "name": text_set.name,
                "version": text_set.version,
                "sha256": text_set.sha256,
                "review_status": text_set.review_status(lang),
            })
            unverified.extend(text_set.unverified_keys(lang))
        return infos, merged, sorted(set(unverified))

    def suggested_questions(self, lang: Literal["en", "vi"]) -> list[SuggestedQuestion]:
        """Suggested questions in the locked paper order (D-32)."""
        return [
            SuggestedQuestion(
                key=entry["key"], text=entry["text"], unverified=bool(entry["unverified"]))
            for entry in load_suggested_questions(lang)
        ]
