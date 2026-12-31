"""Grounded generation pipeline: retrieval to rendered answer (D-57, GEN-04).

:func:`run_generation` wires every layer in the locked 10-step order:
preconditions (result gates plus test-double gates), follow-up
sanitise-plus-route (passed objects are never re-sanitised), identity plus
cache lookup, provider model verification **before** retrieval, grounded
build plus prompt-time screen (fixture refusal happens before any ``chat()``
call), loading/generating/validating attempts with stage callbacks, engine
check plus repair loop, render plus invariants, audited finish, and cache
put with the canonical evidence sha.

Terminal routes (D-31) return rendered audited answers with zero provider
and retriever calls through :func:`answer_router_terminal`; non-terminal
routes return ``None`` and the caller keeps its ``SanitizedQuestion`` for
the job spec.  :func:`generate_report` is the insight wrapper Phase 14
calls; :func:`answer_followup` is the follow-up wrapper.

Cache-hit note: a hit returns before verification and retrieval, so it
writes no audit row and receives no packs — ``evidence_packs`` is empty and
``evidence_sha256`` is ``""`` on a hit.  The sha and packs of the original
generation live in its audit row and cache row; Phase 14 reuses the
persisted ``evidence.json`` from the original put.

Only D-02 allowlisted imports plus the same-package test doubles (for the
explicit ``allow_fake_llm`` gates); importing this module must not import
torch, and it never imports ``wsi_ai.retrieval``.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

from wsi_ai.evidence_io import sha256_hex
from wsi_ai.generation.answer_contract import AnswerContract, Provenance, RuleApplied
from wsi_ai.generation.attribution import RegistrySnapshotResolver
from wsi_ai.generation.audit import AuditStore, map_decision_to_verdict
from wsi_ai.generation.cache import AnswerCache
from wsi_ai.generation.config import GenerationSettings
from wsi_ai.generation.contracts import (
    GroundedInput,
    RouteDecision,
    SanitizedQuestion,
)
from wsi_ai.generation.errors import (
    GenerationCancelledError,
    GenerationConfigError,
    GenerationError,
    ModelUnavailableError,
    SyntheticModelRefusedError,
    TestDoubleRefusedError,
    error_code_for,
)
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.glossary import Glossary, glossary_block, load_glossary
from wsi_ai.generation.grounding import build_grounded_input
from wsi_ai.generation.identity import (
    IdentityComponents,
    components_for,
    compute_answer_id,
    compute_insight_id,
    new_generation_request_id,
)
from wsi_ai.generation.prompt_builder import (
    build_messages,
    build_repair_turn,
    load_prompt_set,
)
from wsi_ai.generation.provider import (
    ChatMessage,
    RunnerOptions,
    SamplingOptions,
)
from wsi_ai.generation.render import (
    EvidenceEntry,
    RenderContext,
    RouterContext,
    render_fallback_answer,
    render_followup_answer,
    render_insight_answer,
    render_router_answer,
)
from wsi_ai.generation.router import route_question
from wsi_ai.generation.safety.engine import INSIGHT_COUNTS, SafetyEngine
from wsi_ai.generation.safety.repair import decide, feedback_lines
from wsi_ai.generation.safety.ruleset import RULES, RULESET_SHA256, RULESET_VERSION
from wsi_ai.generation.safety_texts import TextSet, load_text_set
from wsi_ai.generation.sanitize import sanitize_question
from wsi_ai.generation.schema_builder import (
    FollowupOutput,
    InsightOutput,
    build_output_schema,
    schema_sha256,
)
from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever
from wsi_ai.inference.results import (
    INFERENCE_ID_PATTERN,
    format_confidence_percent,
    model_confidence,
)
from wsi_ai.knowledge.registry import is_fixture_source
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, PROVENANCE_TRAINED

__all__ = [
    "GenerationOutcome",
    "GenerationRequest",
    "Retriever",
    "TerminalAnswer",
    "answer_followup",
    "answer_router_terminal",
    "generate_report",
    "run_generation",
]

#: Retrieval intents per request kind, in Phase 12's canonical request order.
INSIGHT_INTENTS: tuple[str, ...] = ("summary", "next_steps")
FOLLOWUP_INTENTS: tuple[str, ...] = ("follow_up",)

#: Fallback reasons that render without any LLM call (D-40 subset here).
NO_EVIDENCE_FALLBACKS: frozenset[str] = frozenset({"insufficient_evidence", "evidence_all_dropped"})


@runtime_checkable
class Retriever(Protocol):
    """The retrieval seam Phase 14 adapts over Phase 12 (D-58)."""

    def index_identity(self) -> Mapping[str, Any]:
        """The Phase 12 identity superset (five components plus signature)."""
        ...  # pragma: no cover

    def retrieve(
        self,
        *,
        task_id: str,
        predicted_label: str,
        confidence: Mapping[str, Any] | None,
        intent: Literal["summary", "next_steps", "follow_up"],
        question: str | None,
        language: Literal["en", "vi"],
    ) -> Mapping[str, Any]:
        """One EvidencePack-1.0 JSON mapping for *intent* (D-58)."""
        ...  # pragma: no cover

    def attribution_snapshot(self) -> Mapping[str, Any]:
        """The ``sources.json`` snapshot the resolver reads (D-45)."""
        ...  # pragma: no cover


@dataclass(frozen=True)
class GenerationRequest:
    """One pipeline run (D-57).

    A follow-up sets exactly one of ``question`` (raw) or ``sanitized``
    (R-35; both or neither raises); an insight sets neither.  The three
    flags default to ``False``.  ``allow_fixture_evidence`` is a request
    field only — it has no setting, env key, or CLI flag (R-45).
    """

    kind: Literal["insight", "followup"]
    language: Literal["en", "vi"]
    inference_result: Mapping[str, Any]
    question: str | None = None
    sanitized: SanitizedQuestion | None = None
    suggested_key: str | None = None
    job_id: str | None = None
    slide_id: str | None = None
    model_weights_sha256: str | None = None
    allow_synthetic: bool = False
    allow_fake_llm: bool = False
    allow_fixture_evidence: bool = False

    def __post_init__(self) -> None:
        if self.kind not in ("insight", "followup"):
            raise GenerationConfigError(f"kind must be 'insight' or 'followup', got {self.kind!r}.")
        if self.language not in ("en", "vi"):
            raise GenerationConfigError(f"language must be 'en' or 'vi', got {self.language!r}.")
        if self.kind == "insight":
            if self.question is not None or self.sanitized is not None:
                raise GenerationConfigError("an insight carries no question (question and sanitized must be None).")
        elif (self.question is None) == (self.sanitized is None):
            raise GenerationConfigError(
                "a follow-up sets exactly one of question (raw) or sanitized."
            )


@dataclass(frozen=True)
class GenerationOutcome:
    """The pipeline result (D-57).

    ``evidence_packs`` holds the packs as received, in request order.
    On a cache hit nothing was retrieved, so ``evidence_packs`` is empty
    and ``evidence_sha256`` is ``""`` (see the module docstring).
    """

    answer: AnswerContract
    answer_id: str
    request_id: str
    outcome: str
    outcome_detail: str
    honesty_level: str
    synthetic: bool
    evidence_packs: tuple[dict[str, Any], ...] = ()
    evidence_sha256: str = ""
    cache_hit: bool = False
    identity: IdentityComponents | None = None


@dataclass(frozen=True)
class TerminalAnswer:
    """A rendered router-terminal answer with zero LLM calls (D-31)."""

    answer: AnswerContract
    answer_id: str
    request_id: str
    decision: RouteDecision
    sanitized: SanitizedQuestion


def _check_result_gate(
    inference_result: Mapping[str, Any], *, allow_synthetic: bool
) -> tuple[bool, str]:
    """The trained-result precondition plus the provenance gate (D-08).

    Returns ``(result_synthetic, honesty_level)``.  Task and label checks
    are deliberately absent here: they apply to the LLM path only, inside
    the builder (D-08).
    """
    inference_id = inference_result.get("inference_id")
    if (
        inference_result.get("status") != "completed"
        or not isinstance(inference_id, str)
        or INFERENCE_ID_PATTERN.fullmatch(inference_id) is None
    ):
        raise ModelUnavailableError("No completed prediction is available for this slide.")
    provenance = inference_result.get("model_provenance")
    if provenance == PROVENANCE_TRAINED:
        return False, "TRAINED-ON-REAL"
    if provenance == PROVENANCE_SYNTHETIC:
        if not allow_synthetic:
            raise SyntheticModelRefusedError(
                "This result is a synthetic test fixture, not a real prediction."
            )
        return True, "SYNTHETIC-TESTED"
    raise ModelUnavailableError("No completed prediction is available for this slide.")


def _check_test_doubles(provider: Any, retriever: Any, *, allow_fake_llm: bool) -> None:
    """Refuse the test doubles outside test mode (D-08, D-57 step 1)."""
    if isinstance(provider, FakeProvider) and not allow_fake_llm:
        raise TestDoubleRefusedError("Test doubles and fixture evidence are not allowed in this run.")
    if isinstance(retriever, FixtureRetriever) and not allow_fake_llm:
        raise TestDoubleRefusedError("Test doubles and fixture evidence are not allowed in this run.")


def _check_cancelled(cancel: Any) -> None:
    if cancel is not None and cancel.is_cancelled():
        raise GenerationCancelledError("The generation was cancelled.")


def _stage(
    on_stage: Callable[..., None] | None,
    stage: str,
    done: int | None,
    total: int | None,
    message: str | None = None,
) -> None:
    if on_stage is not None:
        on_stage(stage, done, total, message)


def _input_verdicts_for_sanitized(sanitized: SanitizedQuestion, language: str) -> list[dict[str, Any]]:
    """The D-27 sanitiser verdicts, logged at attempt −1 (action ``log``)."""
    verdicts: list[dict[str, Any]] = []

    def _row(rule_id: str, excerpt: str) -> dict[str, Any]:
        return {
            "rule_id": rule_id,
            "severity": "info",
            "action": "log",
            "section": "question",
            "sentence_index": -1,
            "lang": language,
            "matched_sha256": hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
            "matched_excerpt": excerpt[:80],
            "message_key": "rule_messages.input_screen",
        }

    if sanitized.redactions:
        verdicts.append(_row("IN-PII-01", ",".join(sanitized.redaction_kinds) or "pii"))
    if sanitized.truncated:
        verdicts.append(_row("IN-TRUNC-01", f"truncated@{sanitized.original_length}"))
    if sanitized.removed_special_tokens:
        verdicts.append(_row("IN-SPECIAL-01", ",".join(sanitized.removed_special_tokens)))
    for flag in sanitized.injection_flags:
        verdicts.append(_row("IN-INJ-01", flag))
    return verdicts


def _sampling_for(kind: str, settings: GenerationSettings) -> SamplingOptions:
    num_predict = (
        settings.num_predict_report if kind == "insight" else settings.num_predict_followup
    )
    return SamplingOptions(
        num_predict=num_predict,
        temperature=0.0,
        seed=42,
        top_k=20,
        top_p=0.8,
        repeat_penalty=1.0,
    )


def _runner_for(settings: GenerationSettings) -> RunnerOptions:
    return RunnerOptions(
        num_ctx=settings.num_ctx,
        num_batch=512,
        num_thread=settings.num_thread,
    )


def _lookup_components(
    *,
    kind: str,
    language: str,
    inference_id: str,
    index_identity: Mapping[str, Any],
    synthetic_hint: bool,
    settings: GenerationSettings,
    texts: TextSet,
    glossary: Glossary,
    question_id_text: str | None,
) -> IdentityComponents:
    """Identity for the pre-retrieval cache lookup (D-50, D-57 step 3)."""
    return components_for(
        kind,  # type: ignore[arg-type]
        inference_id=inference_id,
        index_identity=index_identity,
        language=language,  # type: ignore[arg-type]
        synthetic=synthetic_hint,
        settings=settings,
        texts=texts,
        glossary=glossary,
        question_id_text=question_id_text,
    )


def _pack_index_by_chunk(packs: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    index: dict[str, Mapping[str, Any]] = {}
    for pack in packs:
        items = pack.get("items")
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, Mapping) and isinstance(item.get("chunk_id"), str):
                index.setdefault(str(item["chunk_id"]), item)
    return index


def _method_for(pack_item: Mapping[str, Any] | None) -> Literal["dense", "kg_expansion"]:
    """``kg_expansion`` iff the pack records KG signals for the chunk.

    Pass-1 facet picks and pass-2 score fills are dense retrieval; a chunk
    with non-empty ``signals.kg`` was reached through KG expansion.  The
    pack is the only record of which list selected the chunk, so the
    signals are the honest discriminator.
    """
    if pack_item is not None:
        signals = pack_item.get("signals")
        if isinstance(signals, Mapping) and signals.get("kg"):
            return "kg_expansion"
    return "dense"


def _evidence_entries(
    grounded: GroundedInput,
    key_map: Sequence[Any],
    packs: Sequence[Mapping[str, Any]],
) -> tuple[EvidenceEntry, ...]:
    """Render entries in cite order from the grounded items plus pack rows."""
    by_chunk = _pack_index_by_chunk(packs)
    by_cite = {item.cite_id: item for item in grounded.evidence}
    entries: list[EvidenceEntry] = []
    for row in key_map:
        item = by_cite[row.cite_id]
        pack_item = by_chunk.get(row.chunk_id)
        facet_id = None
        evidence_type = None
        retrieved_at = None
        if isinstance(pack_item, Mapping):
            raw_facet = pack_item.get("facet_id")
            facet_id = str(raw_facet) if isinstance(raw_facet, str) else None
            metadata = pack_item.get("metadata")
            if isinstance(metadata, Mapping):
                raw_type = metadata.get("evidence_type")
                evidence_type = str(raw_type) if isinstance(raw_type, str) else None
                raw_retrieved = metadata.get("retrieved_at")
                retrieved_at = str(raw_retrieved) if isinstance(raw_retrieved, str) else None
        entries.append(
            EvidenceEntry(
                chunk_id=row.chunk_id,
                source_id=row.source_id,
                text=item.text,
                rank=row.rank,
                score=row.fused_score,
                doc_id=item.source.doc_id,
                section=item.source.section,
                guideline_context=item.source.guideline_context,
                publication_year=item.source.publication_year,
                language=item.source.language,
                retrieved_at=retrieved_at,
                method=_method_for(pack_item if isinstance(pack_item, Mapping) else None),
                facet_id=facet_id,
                fixture=bool(is_fixture_source(row.source_id, None)),
                evidence_type=evidence_type,
            )
        )
    return tuple(entries)


def _serialise_grounded(grounded: GroundedInput) -> str:
    """The D-19 byte form whose sha the audit stores for replay."""
    return json.dumps(
        grounded.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


#: ``decision_json["short_circuit"]`` of an attempt whose next repair turn would have been byte-identical (21-02);
#: :mod:`wsi_ai.generation.replay` re-applies such a decision as the terminal one.
IDENTICAL_REPAIR_SHORT_CIRCUIT = "identical_repair_turn"

#: Abbreviations a sentence never ends on (21-02 count normalisation; conservative on purpose).
_NO_SPLIT_BEFORE = ("e.g.", "i.e.", "etc.", "vs.", "approx.", "dr.", "fig.", "no.", "st.")
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-Ỹ])")


def _split_item_sentences(text: str) -> list[str]:
    """Conservative sentence split of one output item: ``[text]`` unless every piece is a real sentence."""
    pieces: list[str] = []
    start = 0
    for match in _SENTENCE_BOUNDARY.finditer(text):
        head = text[start:match.start()].strip()
        if head.lower().endswith(_NO_SPLIT_BEFORE):
            continue
        pieces.append(head)
        start = match.end()
    pieces.append(text[start:].strip())
    if len(pieces) < 2 or any(len(piece.split()) < 4 for piece in pieces):
        return [text]
    return pieces


def _normalise_insight_counts(raw_text: str, bounds: Mapping[str, tuple[int, int]]) -> tuple[str, list[str]]:
    """Split multi-sentence items of an Insight section that has FEWER items than its R-STRUCT-01 minimum (21-02).

    The model sometimes writes two sentences in one ``{"text", "cites"}`` item; the frozen rule counts items, so the
    answer fell back although it had enough sentences, and a greedy repair turn returned the same text. Each split
    sentence keeps the item's ``cites``, so every frozen per-sentence check (citations, clinical rules) still runs on
    it. Only an under-count is touched, and only when the split lands inside the bounds; anything unparseable is
    returned unchanged for the frozen engine to judge. Returns ``(text, sections_changed)``.
    """
    try:
        data = json.loads(raw_text)
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError):
        return raw_text, []
    if not isinstance(data, dict):
        return raw_text, []
    changed: list[str] = []
    for section, (low, high) in bounds.items():
        items = data.get(section)
        if not isinstance(items, list) or len(items) >= low or not items:
            continue
        if not all(isinstance(it, dict) and isinstance(it.get("text"), str) for it in items):
            continue
        split = [
            {**item, "text": sentence}
            for item in items
            for sentence in _split_item_sentences(item["text"])
        ]
        if len(split) > len(items) and low <= len(split) <= high:
            data[section] = split
            changed.append(section)
    if not changed:
        return raw_text, []
    return json.dumps(data, ensure_ascii=False), changed


def _messages_sha(messages: Sequence[ChatMessage]) -> str:
    payload = [{"role": message.role, "content": message.content} for message in messages]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _drop_sentences(
    parsed: InsightOutput | FollowupOutput, kind: str, drops: Sequence[tuple[str, int]]
) -> InsightOutput | FollowupOutput:
    """Remove the last-attempt redaction pairs, keeping pydantic validity (D-39)."""
    drop_set = set(drops)
    updates: dict[str, Any] = {}
    sections = (
        ("screening_summary", "what_typically_happens_next", "specialist_rationale", "limitations")
        if kind == "insight"
        else ("answer",)
    )
    for section in sections:
        kept = [
            sentence
            for index, sentence in enumerate(getattr(parsed, section))
            if (section, index) not in drop_set
        ]
        updates[section] = kept
    return parsed.model_copy(update=updates)


def _rules_applied(
    *,
    repair_rules: Sequence[str],
    dropped: Sequence[tuple[str, int]],
    drop_rules: Mapping[tuple[str, int], Any],
    link_stripped: bool,
    ref_appended: bool,
) -> list[Any]:
    """The user-visible safety edits for the contract (D-47, D-48)."""
    applied: list[Any] = []
    for rule_id in repair_rules:
        spec = RULES.get(rule_id)
        if spec is None:  # pragma: no cover - engine only emits registered rules
            continue
        applied.append(
            RuleApplied(rule_id=rule_id, action="replaced", section="output", message_key=spec.message_key)
        )
    for section, _ in dropped:
        verdict = drop_rules.get((section, _))
        message_key = getattr(verdict, "message_key", "rule_messages.citation")
        rule_id = getattr(verdict, "rule_id", "R-CITE-01")
        applied.append(
            RuleApplied(rule_id=rule_id, action="removed", section=section, message_key=message_key)
        )
    if link_stripped:
        applied.append(
            RuleApplied(
                rule_id="R-LINK-01",
                action="removed",
                section="output",
                message_key="rule_messages.link_removed",
            )
        )
    if ref_appended:
        applied.append(
            RuleApplied(
                rule_id="R-REF-01",
                action="appended",
                section="output",
                message_key="rule_messages.specialists_added",
            )
        )
    return applied


def _section_texts(parsed: Any, kind: str) -> dict[str, tuple[str, ...]]:
    sections = (
        ("screening_summary", "what_typically_happens_next", "specialist_rationale", "limitations")
        if kind == "insight"
        else ("answer",)
    )
    return {
        section: tuple(sentence.text for sentence in getattr(parsed, section)) for section in sections
    }


def run_generation(
    req: GenerationRequest,
    *,
    retriever: Retriever,
    provider: Any,
    engine: SafetyEngine | None = None,
    texts: TextSet | None = None,
    glossary: Glossary | None = None,
    audit: AuditStore,
    cache: AnswerCache | None = None,
    settings: GenerationSettings,
    on_stage: Callable[[str, int | None, int | None, str | None], None] | None = None,
    cancel: Any | None = None,
    route_fn: Callable[[SanitizedQuestion, Literal["en", "vi"]], RouteDecision] | None = None,
) -> GenerationOutcome:
    """Run one grounded generation end to end (D-57).

    ``route_fn`` is keyword-only and defaults to the deterministic router;
    it is never a request or settings field, so no job spec can carry it
    (Phase 17's NOROUTER hook passes its own function here).
    """
    resolved_texts = texts if texts is not None else load_text_set()
    resolved_glossary = glossary if glossary is not None else load_glossary(settings.knowledge_dir)
    resolved_engine = engine if engine is not None else SafetyEngine(glossary=resolved_glossary)
    resolved_route_fn = route_fn if route_fn is not None else route_question
    request_id = new_generation_request_id()
    is_followup = req.kind == "followup"

    # Step 1: preconditions, including the test-double gates (D-08).
    result_synthetic, honesty = _check_result_gate(req.inference_result, allow_synthetic=req.allow_synthetic)
    _check_test_doubles(provider, retriever, allow_fake_llm=req.allow_fake_llm)
    _check_cancelled(cancel)
    inference_id = str(req.inference_result["inference_id"])
    task_id = str(req.inference_result.get("task_id", ""))
    predicted_label = str(req.inference_result.get("predicted_class", ""))
    confidence_value, calibrated = model_confidence(req.inference_result)

    # Step 2: for a follow-up, use the passed object as is (never
    # re-sanitised, R-35), else sanitise, then route.  A terminal route
    # delegates to the D-31 path before any cache, verify, or retrieval.
    sanitized: SanitizedQuestion | None = None
    route: RouteDecision | None = None
    if is_followup:
        sanitized = req.sanitized if req.sanitized is not None else sanitize_question(str(req.question))
        route = resolved_route_fn(sanitized, req.language)
        if route.terminal:
            terminal = answer_router_terminal(
                sanitized=sanitized,
                language=req.language,
                inference_result=req.inference_result,
                audit=audit,
                texts=resolved_texts,
                allow_synthetic=req.allow_synthetic,
                allow_fake_llm=req.allow_fake_llm,
                suggested_key=req.suggested_key,
                route_fn=resolved_route_fn,
            )
            assert terminal is not None  # routed terminal above
            return GenerationOutcome(
                answer=terminal.answer,
                answer_id=terminal.answer_id,
                request_id=terminal.request_id,
                outcome=str(terminal.answer.outcome),
                outcome_detail=str(terminal.answer.outcome_detail),
                honesty_level=str(terminal.answer.provenance.honesty_level or honesty),
                synthetic=bool(terminal.answer.synthetic),
                evidence_packs=(),
                evidence_sha256="",
                cache_hit=False,
                identity=None,
            )
    question_id_text = sanitized.id_text if sanitized is not None else None

    # Step 3 (before step 4, per D-57): identity plus cache lookup.
    # The provisional synthetic flag predicts the build outcome: a fixture
    # retriever always serves fixture packs and a synthetic result is always
    # synthetic.  A hit returns with no provider or retrieval call.
    provisional_synthetic = bool(result_synthetic or isinstance(retriever, FixtureRetriever))
    lookup_components = _lookup_components(
        kind=req.kind,
        language=req.language,
        inference_id=inference_id,
        index_identity=retriever.index_identity(),
        synthetic_hint=provisional_synthetic,
        settings=settings,
        texts=resolved_texts,
        glossary=resolved_glossary,
        question_id_text=question_id_text,
    )
    lookup_id = compute_insight_id(lookup_components) if not is_followup else compute_answer_id(lookup_components)
    if cache is not None:
        hit = cache.get(lookup_id, lookup_components)
        if hit is not None:
            return GenerationOutcome(
                answer=hit,
                answer_id=lookup_id,
                request_id=request_id,
                outcome=str(hit.outcome),
                outcome_detail=str(hit.outcome_detail),
                honesty_level=str(hit.provenance.honesty_level or honesty),
                synthetic=bool(hit.synthetic),
                evidence_packs=(),
                evidence_sha256="",
                cache_hit=True,
                identity=lookup_components,
            )

    prompt_set = load_prompt_set()
    started = time.perf_counter()
    latency: dict[str, float] = {"retrieval": 0.0, "llm": 0.0, "filter": 0.0, "render": 0.0}
    progress = {"attempts": 0, "repairs": 0}

    audit.begin_request(
        kind=req.kind,
        request_id=request_id,
        inference_id=inference_id,
        model_id=req.inference_result.get("model_id"),
        model_weights_sha256=req.model_weights_sha256,
        model_provenance=req.inference_result.get("model_provenance"),
        honesty_level=honesty,
        synthetic=provisional_synthetic,
        task_id=task_id,
        predicted_label=predicted_label,
        model_confidence=confidence_value,
        calibrated=calibrated,
        output_language=req.language,
        job_id=req.job_id,
        slide_id=req.slide_id,
        suggested_key=req.suggested_key,
        ruleset_version=RULESET_VERSION,
        ruleset_sha256=RULESET_SHA256,
        prompt_set_version=prompt_set.version,
        prompt_set_sha256=prompt_set.set_sha256,
        prompt_templates=dict(prompt_set.shas),
        system_prompt_sha256=prompt_set.shas.get("system.v1"),
        params={
            "provider": settings.provider,
            "model": settings.model,
            "num_ctx": settings.num_ctx,
            "num_thread": settings.num_thread,
            "keep_alive": settings.keep_alive,
            "max_repairs": (
                settings.max_repairs_followup if is_followup else settings.max_repairs_report
            ),
            "num_predict": (
                settings.num_predict_followup if is_followup else settings.num_predict_report
            ),
            "allow_synthetic": req.allow_synthetic,
            "allow_fake_llm": req.allow_fake_llm,
            "allow_fixture_evidence": req.allow_fixture_evidence,
        },
    )
    if sanitized is not None and route is not None:
        audit.update_running(
            request_id,
            question_redacted=sanitized.text,
            question_sha256=sanitized.raw_sha256,
            question_category=route.category,
            router_version=route.router_version,
            route=route.model_dump(mode="json"),
            injection_flags=list(sanitized.injection_flags),
            sanitizer={
                "original_length": sanitized.original_length,
                "truncated": sanitized.truncated,
                "redactions": sanitized.redactions,
                "redaction_kinds": list(sanitized.redaction_kinds),
                "removed_special_tokens": list(sanitized.removed_special_tokens),
            },
        )

    def _finish_error(status: str, exc: GenerationError) -> None:
        pair = error_code_for(exc)
        code, message = pair if pair is not None else ("internal", "The generation failed.")
        audit.finish_request(
            request_id=request_id,
            status=status,  # type: ignore[arg-type]
            error_code=code,
            error_message=message,
            n_attempts=progress["attempts"],
            n_repairs=progress["repairs"],
            latency={**dict(latency), "total_ms": (time.perf_counter() - started) * 1000.0},
        )

    try:
        # Step 4: provider model verification before retrieval (Phase 14 D-14 order).
        verified = provider.verify_model()
        provider_name = str(verified.provider)
        test_double = isinstance(provider, FakeProvider) or isinstance(retriever, FixtureRetriever)
        audit.update_running(
            request_id,
            provider=provider_name,
            llm_model_name=str(verified.model_name),
            llm_model_digest=str(verified.model_digest),
            ollama_version=verified.server_version,
            gpu_placement=provider.placement(),
        )

        # Step 5: retrieval of the packs (request order).
        _stage(on_stage, "retrieving", 0, 1)
        retrieval_started = time.perf_counter()
        packs: list[dict[str, Any]] = []
        for intent in (FOLLOWUP_INTENTS if is_followup else INSIGHT_INTENTS):
            pack = retriever.retrieve(
                task_id=task_id,
                predicted_label=predicted_label,
                confidence={"value": confidence_value, "calibrated": calibrated},
                intent=intent,  # type: ignore[arg-type]
                question=(sanitized.text if sanitized is not None else None),
                language=req.language,
            )
            packs.append(dict(pack))
        latency["retrieval"] = (time.perf_counter() - retrieval_started) * 1000.0

        # Step 6: grounded build plus prompt-time screen (D-15..D-20).
        resolver = RegistrySnapshotResolver(retriever.attribution_snapshot())
        build = build_grounded_input(
            kind=req.kind,
            language=req.language,
            inference_result=req.inference_result,
            evidence_packs=packs,
            question=sanitized,
            route=route,
            texts=resolved_texts,
            glossary=resolved_glossary,
            attribution=resolver,
            allow_synthetic=req.allow_synthetic,
            allow_fake_llm=req.allow_fake_llm,
            allow_fixture_evidence=req.allow_fixture_evidence,
        )
        input_verdicts: list[Any] = []
        if sanitized is not None:
            input_verdicts.extend(_input_verdicts_for_sanitized(sanitized, req.language))
        input_verdicts.extend(build.input_verdicts)
        audit.record_verdicts(request_id, -1, input_verdicts)
        honesty = build.honesty_level
        synthetic = build.synthetic
        test_double = bool(test_double or build.fixture)
        audit.update_running(
            request_id,
            honesty_level=honesty,
            synthetic=synthetic,
            index_id=build_index_id(packs),
            evidence_packs_sha256=build.evidence_packs_sha256,
            retrieved=[row.__dict__ for row in build.key_map],
            dropped=[row.__dict__ for row in build.dropped],
            grounded_input=(build_grounded_json(build) if build.grounded is not None else None),
            grounded_input_sha256=build.grounded_input_sha256,
            glossary_version=resolved_glossary.version,
            glossary_sha256=resolved_glossary.sha256,
            texts_version=resolved_texts.version,
            texts_sha256=resolved_texts.sha256,
        )

        components = _lookup_components(
            kind=req.kind,
            language=req.language,
            inference_id=inference_id,
            index_identity=retriever.index_identity(),
            synthetic_hint=synthetic,
            settings=settings,
            texts=resolved_texts,
            glossary=resolved_glossary,
            question_id_text=question_id_text,
        )
        answer_id = compute_insight_id(components) if not is_followup else compute_answer_id(components)
        audit.update_running(request_id, answer_id=answer_id, identity=components.to_dict())

        label_display = resolved_texts.get(
            f"tasks.{task_id}.class_display.{predicted_label}", req.language
        )
        confidence_display = format_confidence_percent(confidence_value, req.language)
        prompt_template_id = (
            "followup_treatment.v1"
            if (route is not None and route.category == "treatment")
            else ("followup.v1" if is_followup else "report.v1")
        )
        provenance_base: dict[str, Any] = {
            "generation_request_id": request_id,
            "inference_id": inference_id,
            "model_provenance": req.inference_result.get("model_provenance"),
            "honesty_level": honesty,
            "llm_provider": provider_name,
            "llm_model": str(verified.model_name),
            "llm_model_digest": str(verified.model_digest),
            "ollama_version": verified.server_version,
            "prompt_template": f"{prompt_template_id}@{prompt_set.shas.get(prompt_template_id, '')[:12]}",
            "prompt_templates": {
                key: f"{key}@{sha[:12]}" for key, sha in prompt_set.shas.items()
            },
            "prompt_set_version": prompt_set.version,
            "grounded_input_sha256": build.grounded_input_sha256,
            "ruleset_version": RULESET_VERSION,
            "router_version": (route.router_version if route is not None else None),
            "glossary_version": resolved_glossary.version,
            "generation_version": components.generation_version,
        }
        index_identity = dict(retriever.index_identity())
        provenance_base.update(
            {
                "embedding_model": index_identity.get("embedding_model_id"),
                "index_version": index_identity.get("index_id"),
                "kg_version": index_identity.get("kg_version"),
                "qf_version": index_identity.get("qf_version"),
                "retriever_version": index_identity.get("retriever_version"),
                "retrieval_signature": index_identity.get("retrieval_signature"),
            }
        )

        if build.grounded is None or build.fallback in NO_EVIDENCE_FALLBACKS:
            # No evidence: zero LLM calls, straight to the fallback (D-16, D-40).
            reason = str(build.fallback or "insufficient_evidence")
            render_started = time.perf_counter()
            ctx = RenderContext(
                kind=req.kind,  # type: ignore[arg-type]
                language=req.language,  # type: ignore[arg-type]
                answer_id=answer_id,
                texts=resolved_texts,
                resolver=resolver,
                grounded=_empty_grounded(req, resolved_texts, resolved_glossary, sanitized, route),
                evidence=(),
                label_display=label_display,
                confidence=confidence_display,
                calibrated=bool(calibrated),
                synthetic=synthetic,
                test_double=test_double,
                urgent_first=bool(route is not None and route.urgent_first),
                treatment=bool(route is not None and route.category == "treatment"),
                question_category=(route.category if route is not None else None),
                outcome="fallback",  # type: ignore[arg-type]
                outcome_detail=reason,
                fallback_reason=reason,
                provenance=_provenance_from(provenance_base),
            )
            contract = render_fallback_answer(req.kind, reason, ctx)  # type: ignore[arg-type]
            latency["render"] = (time.perf_counter() - render_started) * 1000.0
            return _finish_ok(
                audit=audit,
                request_id=request_id,
                answer_id=answer_id,
                contract=contract,
                components=components,
                packs=packs,
                evidence_sha256=build.evidence_packs_sha256,
                honesty=honesty,
                synthetic=synthetic,
                cache=cache,
                latency=latency,
                started=started,
                tokens_out=0,
                n_attempts=0,
                n_repairs=0,
            )

        grounded = build.grounded
        entries = _evidence_entries(grounded, build.key_map, packs)
        cite_ids = [item.cite_id for item in grounded.evidence]
        schema = build_output_schema(req.kind, req.language, cite_ids)
        schema_sha = schema_sha256(schema)
        audit.update_running(request_id, schema_sha256=schema_sha)
        grounded_json = _serialise_grounded(grounded)
        messages = build_messages(
            "followup" if is_followup else "report",
            grounded_json,
            glossary_block(resolved_glossary, req.language),
            json.dumps(schema, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            route,
            language=req.language,
        )

        # Steps 7-8: attempts — loading_model until the first chunk, then
        # generating, then validating (D-59).
        max_repairs = settings.max_repairs_followup if is_followup else settings.max_repairs_report
        max_attempts = 1 + max_repairs
        sampling = _sampling_for(req.kind, settings)
        runner = _runner_for(settings)
        tokens_out = 0
        n_repairs = 0
        check = None
        decision = None
        fixed: InsightOutput | FollowupOutput | None = None
        repair_rules: list[str] = []
        dropped: list[tuple[str, int]] = []
        drop_rules: dict[tuple[str, int], Any] = {}
        current_messages = messages
        attempt = 0
        for attempt in range(max_attempts):
            progress["attempts"] = attempt + 1
            _check_cancelled(cancel)
            audit.start_attempt(
                request_id=request_id, attempt=attempt, messages_sha256=_messages_sha(current_messages)
            )
            _stage(on_stage, "loading_model", None, None)
            llm_started = time.perf_counter()
            chat_result = provider.chat(
                current_messages,
                schema=dict(schema),
                runner=runner,
                sampling=sampling,
                keep_alive=settings.keep_alive,
                on_progress=None,
                cancel=cancel,
            )
            latency["llm"] += (time.perf_counter() - llm_started) * 1000.0
            _stage(on_stage, "generating", chat_result.eval_count, None, f"attempt {attempt + 1}/{max_attempts}")
            tokens_out += int(chat_result.eval_count or 0)
            filter_started = time.perf_counter()
            checked_text = chat_result.text
            if req.kind == "insight":
                checked_text, normalised = _normalise_insight_counts(chat_result.text, INSIGHT_COUNTS)
                if normalised:
                    _stage(on_stage, "generating", chat_result.eval_count, None,
                           "split multi-sentence items: " + ",".join(normalised))
            check = resolved_engine.check(
                checked_text, grounded, kind=req.kind, done_reason=chat_result.done_reason, route=route
            )
            latency["filter"] += (time.perf_counter() - filter_started) * 1000.0
            _stage(on_stage, "validating", attempt + 1, max_attempts)
            decision = decide(check, attempt, max_repairs, req.kind)
            next_messages: Sequence[ChatMessage] | None = None
            short_circuit: str | None = None
            if decision.decision == "repair":
                next_messages = build_repair_turn(
                    messages, chat_result.text, "\n".join(feedback_lines(check.verdicts))
                )
                # 21-02: under greedy decoding an identical request returns identical text, so a repair turn equal to
                # the one just sent cannot change the outcome; take the terminal decision now instead of paying for it.
                if sampling.temperature == 0.0 and _messages_sha(next_messages) == _messages_sha(current_messages):
                    decision = decide(check, max_repairs, max_repairs, req.kind)
                    short_circuit = IDENTICAL_REPAIR_SHORT_CIRCUIT
            audit.finish_attempt(
                request_id=request_id,
                attempt=attempt,
                raw_output_text=chat_result.text,
                raw_output_sha256=sha256_hex(chat_result.text.encode("utf-8")),
                done_reason=chat_result.done_reason,
                prompt_eval_count=chat_result.prompt_eval_count,
                eval_count=chat_result.eval_count,
                first_chunk_ms=chat_result.first_chunk_ms,
                load_ms=chat_result.load_ms,
                prompt_eval_ms=chat_result.prompt_eval_ms,
                eval_ms=chat_result.eval_ms,
                total_ms=chat_result.total_ms,
                parse_ok=True,
                schema_ok=True,
                verdict=map_decision_to_verdict(decision.decision, check.verdicts),
                decision={
                    "kind": decision.decision,
                    "drop": [list(pair) for pair in decision.drop],
                    "reason": decision.reason,
                    "reason_rules": list(decision.reason_rules),
                    **({"short_circuit": short_circuit} if short_circuit else {}),
                },
            )
            audit.record_verdicts(request_id, attempt, check.verdicts)
            if decision.decision == "accept":
                fixed = check.fixed_output if check.fixed_output is not None else check.parsed
                break
            if decision.decision == "accept_redacted":
                assert check.parsed is not None  # decide guarantees a parsed output here
                fixed = _drop_sentences(check.parsed, req.kind, decision.drop)
                dropped = list(decision.drop)
                for section, index in dropped:
                    for verdict in check.verdicts:
                        if verdict.section == section and verdict.sentence_index == index:
                            drop_rules.setdefault((section, index), verdict)
                break
            if decision.decision == "repair":
                n_repairs += 1
                progress["repairs"] = n_repairs
                repair_rules.extend(
                    rule for rule in decision.reason_rules if rule not in repair_rules
                )
                assert next_messages is not None
                current_messages = next_messages
                continue
            # Fallback at the limit (D-39, D-40).
            break

        assert check is not None and decision is not None  # max_attempts >= 1 by settings validation
        if decision.decision == "fallback" or fixed is None:
            reason = str(decision.reason or "validation_failed")
            render_started = time.perf_counter()
            ctx = _render_context(
                req, resolved_texts, resolver, grounded, entries, label_display,
                confidence_display, calibrated, synthetic, test_double, answer_id,
                provenance_base, resolved_engine, "fallback", reason, reason,
                _rules_applied(
                    repair_rules=repair_rules, dropped=(), drop_rules={},
                    link_stripped=False, ref_appended=False,
                ), progress["attempts"], n_repairs, 0,
                treatment=bool(route is not None and route.category == "treatment"),
                urgent_first=bool(route is not None and route.urgent_first),
                question_category=(route.category if route is not None else None),
                router_version=(route.router_version if route is not None else None),
            )
            contract = render_fallback_answer(req.kind, reason, ctx)  # type: ignore[arg-type]
            latency["render"] = (time.perf_counter() - render_started) * 1000.0
            return _finish_ok(
                audit=audit, request_id=request_id, answer_id=answer_id, contract=contract,
                components=components, packs=packs, evidence_sha256=build.evidence_packs_sha256,
                honesty=honesty, synthetic=synthetic, cache=cache, latency=latency,
                started=started, tokens_out=tokens_out,
                n_attempts=progress["attempts"], n_repairs=n_repairs,
            )

        # Step 9: render plus invariants (D-44, D-46).
        assert fixed is not None and check.parsed is not None
        before_texts = _section_texts(check.parsed, req.kind)
        after_texts = _section_texts(fixed, req.kind)
        link_verdicts = any(verdict.rule_id == "R-LINK-01" for verdict in check.verdicts)
        link_stripped = bool(
            link_verdicts
            and any(
                before_texts.get(section) != after_texts.get(section) for section in after_texts
            )
        )
        ref_appended = any(verdict.rule_id == "R-REF-01" for verdict in check.verdicts)
        unanswerable = bool(
            is_followup and isinstance(fixed, FollowupOutput) and not fixed.answerable_from_evidence
        )
        if decision.decision == "accept_redacted":
            outcome, detail = "repaired", "redacted"
        elif unanswerable:
            outcome, detail = "generated", "unanswerable"
        elif attempt > 0 or repair_rules:
            outcome, detail = "repaired", "repaired"
        elif link_stripped:
            outcome, detail = "repaired", "auto_fixed"
        else:
            outcome, detail = "generated", "clean"
        render_started = time.perf_counter()
        ctx = _render_context(
            req, resolved_texts, resolver, grounded, entries, label_display,
            confidence_display, calibrated, synthetic, test_double, answer_id,
            provenance_base, resolved_engine, outcome, detail, None,
            _rules_applied(
                repair_rules=repair_rules, dropped=dropped, drop_rules=drop_rules,
                link_stripped=link_stripped, ref_appended=ref_appended,
            ), progress["attempts"], n_repairs, len(dropped),
            treatment=bool(route is not None and route.category == "treatment"),
            urgent_first=bool(route is not None and route.urgent_first),
            question_category=(route.category if route is not None else None),
            router_version=(route.router_version if route is not None else None),
            # Accepted answers carry the routing slice so the UI urgency
            # badges (D-28 crisis/emergency precedence) can render; the
            # refused path already serves the identical shape.
            route_dict=(
                {"category": route.category, "secondary": route.secondary,
                 "terminal": route.terminal, "urgent_first": route.urgent_first}
                if route is not None else None
            ),
        )
        if is_followup:
            assert isinstance(fixed, FollowupOutput) and sanitized is not None and route is not None
            contract = render_followup_answer(
                fixed, ctx, question=sanitized, category=route.category
            )
        else:
            assert isinstance(fixed, InsightOutput)
            contract = render_insight_answer(fixed, ctx)
        latency["render"] = (time.perf_counter() - render_started) * 1000.0
        # The renderer is the terminus on invariants: trust its outcome pair.
        return _finish_ok(
            audit=audit, request_id=request_id, answer_id=answer_id, contract=contract,
            components=components, packs=packs, evidence_sha256=build.evidence_packs_sha256,
            honesty=honesty, synthetic=synthetic, cache=cache, latency=latency,
            started=started, tokens_out=tokens_out,
            n_attempts=progress["attempts"], n_repairs=n_repairs,
        )
    except GenerationCancelledError as exc:
        _finish_error("cancelled", exc)
        raise
    except GenerationError as exc:
        _finish_error("error", exc)
        raise


def build_index_id(packs: Sequence[Mapping[str, Any]]) -> str | None:
    """The shared pack index id, or None when packs disagree (never here)."""
    ids = {pack.get("index_id") for pack in packs if isinstance(pack.get("index_id"), str)}
    return next(iter(ids)) if len(ids) == 1 else None


def build_grounded_json(build: Any) -> str:
    """The D-19 grounded bytes for the audit row (None-safe caller side)."""
    assert build.grounded is not None
    return _serialise_grounded(build.grounded)


def _empty_grounded(req: GenerationRequest, texts: TextSet, glossary: Glossary,
                    question: SanitizedQuestion | None, route: RouteDecision | None) -> GroundedInput:
    """A minimal grounded input so the no-evidence fallback still renders (D-40)."""
    from wsi_ai.generation.contracts import (
        ClassEntry,
        EvidenceItem,
        EvidenceSource,
        QuestionBlock,
        TaskBlock,
    )

    task_id = str(req.inference_result.get("task_id", "terminal"))
    predicted = str(req.inference_result.get("predicted_class", "terminal"))
    value, calibrated = model_confidence(req.inference_result)
    language = req.language
    return GroundedInput(
        request_kind=req.kind,  # type: ignore[arg-type]
        output_language=language,  # type: ignore[arg-type]
        task=TaskBlock(
            task_id=task_id if task_id != "terminal" else "synthetic_task",
            class_list=[
                ClassEntry(label="a", name_en="A", name_vi="A"),
                ClassEntry(label="b", name_en="B", name_vi="B"),
            ],
            scope="screening",
        ),
        model_output={
            "cite_id": "M1",
            "predicted_label": predicted[:32] or "terminal",
            "model_confidence": round(value, 2),
            "model_confidence_meaning": texts.get(
                f"model_confidence_meaning.{'calibrated' if calibrated else 'uncalibrated'}",
                language,
            ),
            "calibrated": bool(calibrated),
            "model_provenance": str(req.inference_result.get("model_provenance", PROVENANCE_TRAINED)),
            "honesty_level": "SYNTHETIC-TESTED",
            "encoder_note": texts.get("encoder_note_imagenet", language),
            "heatmap_note": texts.get("heatmap_note", language),
        },  # type: ignore[arg-type]
        evidence=[
            EvidenceItem(
                cite_id="E1",
                text="No evidence was available for this request.",
                source=EvidenceSource(
                    source_id="synthetic_pipeline_placeholder",
                    title="Placeholder",
                    publisher="Placeholder",
                    publication_year=2024,
                    section="Overview",
                    guideline_context="Placeholder",
                    doc_id="doc_0000000000000000",
                    language=language,  # type: ignore[arg-type]
                ),
            )
        ],
        question=QuestionBlock(text=question.text, category=route.category if route else "general_education")
        if question is not None else None,
        glossary_version=glossary.version,
    )


def _provenance_from(base: Mapping[str, Any]) -> Any:
    return Provenance(**dict(base))


def _render_context(
    req: GenerationRequest,
    texts: TextSet,
    resolver: Any,
    grounded: GroundedInput,
    entries: tuple[EvidenceEntry, ...],
    label_display: str,
    confidence_display: str,
    calibrated: bool,
    synthetic: bool,
    test_double: bool,
    answer_id: str,
    provenance_base: Mapping[str, Any],
    engine: SafetyEngine,
    outcome: str,
    detail: str,
    fallback_reason: str | None,
    rules_applied: list[Any],
    attempts: int,
    repairs: int,
    dropped: int,
    treatment: bool = False,
    urgent_first: bool = False,
    question_category: str | None = None,
    router_version: str | None = None,
    route_dict: Mapping[str, Any] | None = None,
) -> RenderContext:
    return RenderContext(
        kind=req.kind,  # type: ignore[arg-type]
        language=req.language,  # type: ignore[arg-type]
        answer_id=answer_id,
        texts=texts,
        resolver=resolver,
        grounded=grounded,
        evidence=entries,
        label_display=label_display,
        confidence=confidence_display,
        calibrated=bool(calibrated),
        synthetic=synthetic,
        test_double=test_double,
        urgent_first=urgent_first,
        treatment=treatment,
        question_category=question_category,
        outcome=outcome,  # type: ignore[arg-type]
        outcome_detail=detail,
        rules_applied=tuple(rules_applied),
        attempts=attempts,
        repairs=repairs,
        sentences_dropped=dropped,
        router_version=router_version,
        route=dict(route_dict) if route_dict is not None else None,
        fallback_reason=fallback_reason,
        provenance=_provenance_from(provenance_base),
        engine=engine,
    )


def _finish_ok(
    *,
    audit: AuditStore,
    request_id: str,
    answer_id: str,
    contract: AnswerContract,
    components: IdentityComponents,
    packs: list[dict[str, Any]],
    evidence_sha256: str,
    honesty: str,
    synthetic: bool,
    cache: AnswerCache | None,
    latency: Mapping[str, float],
    started: float,
    tokens_out: int,
    n_attempts: int,
    n_repairs: int,
) -> GenerationOutcome:
    """Audited finish plus cache put with the canonical evidence sha (D-57 step 10)."""
    total_ms = (time.perf_counter() - started) * 1000.0
    generated_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    provenance = contract.provenance.model_copy(
        update={
            "generated_at": generated_at,
            "latency_ms": total_ms,
            "latency_breakdown_ms": {**dict(latency), "total_ms": total_ms},
            "tokens_out": tokens_out,
        }
    )
    contract = contract.model_copy(update={"provenance": provenance})
    audit.finish_request(
        request_id=request_id,
        status="completed",
        outcome=str(contract.outcome),
        outcome_detail=str(contract.outcome_detail),
        final_output=contract.model_dump(mode="json"),
        n_attempts=n_attempts,
        n_repairs=n_repairs,
        latency={**dict(latency), "total_ms": total_ms},
    )
    if cache is not None:
        cache.put(
            answer_id,
            components,
            contract,
            [dict(pack) for pack in packs],
            evidence_sha256=evidence_sha256,
        )
    return GenerationOutcome(
        answer=contract,
        answer_id=answer_id,
        request_id=request_id,
        outcome=str(contract.outcome),
        outcome_detail=str(contract.outcome_detail),
        honesty_level=honesty,
        synthetic=synthetic,
        evidence_packs=tuple(dict(pack) for pack in packs),
        evidence_sha256=evidence_sha256,
        cache_hit=False,
        identity=components,
    )


def generate_report(
    inference_result: Mapping[str, Any],
    language: Literal["en", "vi"],
    **deps: Any,
) -> GenerationOutcome:
    """The insight wrapper Phase 14 calls (D-57)."""
    req = GenerationRequest(
        kind="insight",
        language=language,
        inference_result=inference_result,
        suggested_key=deps.get("suggested_key"),
        job_id=deps.get("job_id"),
        slide_id=deps.get("slide_id"),
        model_weights_sha256=deps.get("model_weights_sha256"),
        allow_synthetic=bool(deps.get("allow_synthetic", False)),
        allow_fake_llm=bool(deps.get("allow_fake_llm", False)),
        allow_fixture_evidence=bool(deps.get("allow_fixture_evidence", False)),
    )
    return run_generation(
        req,
        retriever=deps["retriever"],
        provider=deps["provider"],
        engine=deps.get("engine"),
        texts=deps.get("texts"),
        glossary=deps.get("glossary"),
        audit=deps["audit"],
        cache=deps.get("cache"),
        settings=deps["settings"],
        on_stage=deps.get("on_stage"),
        cancel=deps.get("cancel"),
        route_fn=deps.get("route_fn"),
    )


def answer_followup(
    inference_result: Mapping[str, Any],
    question: str | SanitizedQuestion,
    language: Literal["en", "vi"],
    **deps: Any,
) -> GenerationOutcome:
    """The follow-up wrapper Phase 14 calls (D-57).

    ``question`` may be a raw string or an already-sanitised question
    (rebuilt by Phase 14 in the worker, R-35); a passed object is never
    re-sanitised.
    """
    req = GenerationRequest(
        kind="followup",
        language=language,
        inference_result=inference_result,
        question=(question if isinstance(question, str) else None),
        sanitized=(question if isinstance(question, SanitizedQuestion) else None),
        suggested_key=deps.get("suggested_key"),
        job_id=deps.get("job_id"),
        slide_id=deps.get("slide_id"),
        model_weights_sha256=deps.get("model_weights_sha256"),
        allow_synthetic=bool(deps.get("allow_synthetic", False)),
        allow_fake_llm=bool(deps.get("allow_fake_llm", False)),
        allow_fixture_evidence=bool(deps.get("allow_fixture_evidence", False)),
    )
    return run_generation(
        req,
        retriever=deps["retriever"],
        provider=deps["provider"],
        engine=deps.get("engine"),
        texts=deps.get("texts"),
        glossary=deps.get("glossary"),
        audit=deps["audit"],
        cache=deps.get("cache"),
        settings=deps["settings"],
        on_stage=deps.get("on_stage"),
        cancel=deps.get("cancel"),
        route_fn=deps.get("route_fn"),
    )


def answer_router_terminal(
    *,
    question_raw: str | None = None,
    sanitized: SanitizedQuestion | None = None,
    language: Literal["en", "vi"],
    inference_result: Mapping[str, Any],
    audit: AuditStore,
    texts: TextSet | None = None,
    allow_synthetic: bool = False,
    allow_fake_llm: bool = False,
    suggested_key: str | None = None,
    route_fn: Callable[[SanitizedQuestion, Literal["en", "vi"]], RouteDecision] | None = None,
) -> TerminalAnswer | None:
    """Compose sanitise, route, and terminal-only preconditions (D-31).

    Exactly one of ``question_raw``/``sanitized`` must be given; a passed
    object is not re-sanitised (R-35).  Returns ``None`` for non-terminal
    routes while the caller keeps its ``SanitizedQuestion`` for the job
    spec.  Terminal preconditions are a completed inference plus the
    provenance gate only — no task or label checks, so safety templates
    stay available (Phase 14 D-25).  The render plus zero-attempt audit
    write cost zero provider and retriever calls.  ``allow_fake_llm`` is
    accepted for call-site symmetry and is inert here: no test double is
    involved on the terminal path.  ``route_fn`` defaults to the router;
    run_generation passes its own through so overrides compose.
    """
    if (question_raw is None) == (sanitized is None):
        raise GenerationConfigError(
            "answer_router_terminal takes exactly one of question_raw or sanitized."
        )
    if language not in ("en", "vi"):
        raise GenerationConfigError(f"language must be 'en' or 'vi', got {language!r}.")
    resolved_texts = texts if texts is not None else load_text_set()
    resolved_route_fn = route_fn if route_fn is not None else route_question
    sq = sanitized if sanitized is not None else sanitize_question(str(question_raw))
    decision = resolved_route_fn(sq, language)
    if not decision.terminal:
        return None
    result_synthetic, honesty = _check_result_gate(inference_result, allow_synthetic=allow_synthetic)
    synthetic = bool(result_synthetic)
    request_id = new_generation_request_id()
    components = components_for(
        "followup",
        inference_id=str(inference_result["inference_id"]),
        language=language,
        synthetic=synthetic,
        texts=resolved_texts,
        question_id_text=sq.id_text,
        router_terminal=True,
    )
    answer_id = compute_answer_id(components)
    ctx = RouterContext(
        answer_id=answer_id,
        request_id=request_id,
        inference_result=dict(inference_result),
        sanitized=sq,
        texts=resolved_texts,
        synthetic=synthetic,
        honesty_level=honesty,
    )
    answer = render_router_answer(decision, language, ctx)
    try:
        confidence_value, calibrated = model_confidence(inference_result)
    except (KeyError, ValueError, TypeError):
        confidence_value, calibrated = None, None
    audit.record_router_answer(
        request_id=request_id,
        answer=answer,
        sanitized=sq,
        decision=decision,
        inference_result=inference_result,
        identity=components,
        input_verdicts=_input_verdicts_for_sanitized(sq, language),
        model_id=inference_result.get("model_id"),
        honesty_level=honesty,
        synthetic=synthetic,
        model_confidence=confidence_value,
        calibrated=calibrated,
        suggested_key=suggested_key,
    )
    return TerminalAnswer(
        answer=answer, answer_id=answer_id, request_id=request_id, decision=decision, sanitized=sq,
    )


# Phase 15 deltas (D-47) are applied in answer_contract/render; the Phase 17
# hooks owned here are SafetyEngine.check/check_sentence, replay_request,
# OllamaProvider.chat with optional schema, the module-level judge digest
# helper verify_ollama_model, the route_fn keyword, fixture-evidence request
# flag (R3-P worker only), the FP corpus, and the ruleset/router
# fingerprints (CONTEXT interface note).
