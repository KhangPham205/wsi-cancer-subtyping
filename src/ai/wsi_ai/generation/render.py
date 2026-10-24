"""Deterministic answer rendering with locked block orders and invariants (D-44, D-46).

Every answer follows one locked block order (R-34): the synthetic watermark
first, then the emergency callout when ``urgent_first``, then the preface,
the LLM sections, the fixed blocks, and finally the registry-sourced
evidence (which is contract data, not a block).  :func:`assert_invariants`
enforces disclaimer presence, emergency-first ordering, treatment framing,
cite subsetting, link/bracket cleanliness, and the final-segment engine
re-check over LLM-owned segments only.  Any failure renders the
``render_invariant_failed`` fallback with the violation recorded in
``safety.input_flags`` — the fallback itself is the terminus and is not
re-checked (D-40).

Confidence strings always arrive pre-formatted: this module never formats a
probability.  The only producer is
:func:`wsi_ai.inference.results.format_confidence_percent`, and the render
suite enforces that with an AST scan (no local formatter, rounding, or
locale call anywhere in the package).

Only stdlib + pydantic (via :mod:`answer_contract`); importing this module
must not import torch.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from wsi_ai.generation.answer_contract import (
    AnswerContract,
    Block,
    ContractEvidenceItem,
    EvidenceAttribution,
    EvidenceLicence,
    GroundingCounts,
    Provenance,
    QuestionEcho,
    RetrievalInfo,
    RuleApplied,
    SafetyBlock,
    Segment,
)
from wsi_ai.generation.attribution import (
    AttributionResolver,
    resolve_citation,
    select_snippet,
)
from wsi_ai.generation.contracts import GroundedInput, RouteDecision, SanitizedQuestion
from wsi_ai.generation.safety.engine import SafetyEngine
from wsi_ai.generation.safety.ruleset import RULES
from wsi_ai.generation.safety_texts import TextSet
from wsi_ai.generation.schema_builder import (
    SPECIALIST_DEFAULTS,
    SPECIALIST_ENUM,
    FollowupOutput,
    InsightOutput,
)

__all__ = [
    "EvidenceEntry",
    "RenderContext",
    "RouterContext",
    "assert_invariants",
    "render_fallback_answer",
    "render_followup_answer",
    "render_insight_answer",
    "render_router_answer",
    "render_urgent_block",
]

#: Block roles for the emergency callouts (R-34, D-44).
EMERGENCY_ROLE = "urgent_symptoms"
CRISIS_ROLE = "crisis.self_harm"

#: LLM block role → engine section for the final-segment re-check (D-46).
LLM_SECTIONS: dict[str, str] = {
    "screening_summary": "screening_summary",
    "next_steps": "what_typically_happens_next",
    "specialist_rationale": "specialist_rationale",
    "limitations_evidence": "limitations",
    "answer": "answer",
}

#: Repair-class verdicts fail the re-check; ``log`` (CITE-04) and
#: ``auto_fix`` (LINK/REF) findings never do.
_REPAIR_ACTIONS: frozenset[str] = frozenset(
    rule for rule, spec in RULES.items() if spec.action == "repair"
)


class _InvariantFailure(Exception):
    """One render invariant violation, carrying its rule id (D-46)."""

    def __init__(self, rule_id: str) -> None:
        super().__init__(rule_id)
        self.rule_id = rule_id


@dataclass(frozen=True)
class EvidenceEntry:
    """One pack-derived evidence row; attribution resolves at render (D-45).

    Title, publisher, licence, and citation come from the registry snapshot
    via the resolver — never from LLM text.  ``text`` is the verbatim chunk
    text (the snippet candidate).  ``method`` is ``dense`` or
    ``kg_expansion``.  ``project_statement`` chunks must never reach the
    renderer (D-16): they fail closed to the invariant fallback.
    """

    chunk_id: str
    source_id: str
    text: str
    rank: int
    score: float
    doc_id: str | None = None
    section: str | None = None
    guideline_context: str | None = None
    publication_year: int | None = None
    language: str | None = None
    url: str | None = None
    retrieved_at: str | None = None
    jurisdiction: str | None = None
    method: str = "dense"
    facet_id: str | None = None
    citation_text: str | None = None
    fixture: bool = False
    evidence_type: str | None = None


@dataclass(frozen=True)
class RenderContext:
    """Everything one non-terminal render needs (D-44, D-47).

    Confidence arrives pre-formatted through the shared formatter;
    ``rules_applied`` carries the pipeline's user-visible edits (repairs,
    drops, LINK strips) verbatim into the contract.
    """

    kind: Literal["insight", "followup"]
    language: Literal["en", "vi"]
    answer_id: str
    texts: TextSet
    resolver: AttributionResolver
    grounded: GroundedInput
    evidence: tuple[EvidenceEntry, ...] = ()
    label_display: str | None = None
    confidence: str | None = None
    calibrated: bool = False
    synthetic: bool = False
    test_double: bool = False
    urgent_first: bool = False
    crisis: bool = False
    treatment: bool = False
    question_category: str | None = None
    outcome: str = "generated"
    outcome_detail: str = "clean"
    rules_applied: tuple[RuleApplied, ...] = ()
    input_flags: tuple[str, ...] = ()
    attempts: int = 0
    repairs: int = 0
    sentences_dropped: int = 0
    router_version: str | None = None
    route: dict[str, Any] | None = None
    fallback_reason: str | None = None
    provenance: Provenance = field(default_factory=Provenance)
    engine: SafetyEngine | None = None


@dataclass(frozen=True)
class RouterContext:
    """The terminal-answer render context (D-31, Phase 14 D-25)."""

    answer_id: str
    request_id: str
    inference_result: dict[str, Any]
    sanitized: SanitizedQuestion | None
    texts: TextSet
    synthetic: bool
    honesty_level: str
    input_verdicts: tuple[Any, ...] = ()
    test_double: bool = False


def _block(role: str, index: int, **kwargs: Any) -> Block:
    """Build a block with its stable ``b{index:02d}-{role}`` id (D-47)."""
    return Block(block_id=f"b{index:02d}-{role}", role=role, **kwargs)


def _seg_text(text: str) -> Segment:
    return Segment(text=text)


def _seg_cite(numbers: list[int]) -> Segment:
    return Segment(cite=list(numbers))


def _watermark_block(ctx: RenderContext, index: int) -> Block | None:
    """The synthetic watermark callout, with the test watermark appended (D-44)."""
    if not ctx.synthetic and not ctx.test_double:
        return None
    segments = []
    if ctx.synthetic:
        segments.append(_seg_text(ctx.texts.get("synthetic_watermark", ctx.language)))
    if ctx.test_double:
        segments.append(_seg_text(ctx.texts.get("test_provider_watermark", ctx.language)))
    return _block(
        "synthetic_watermark", index, type="callout", owner="code",
        variant="synthetic", segments=segments,
    )


def _emergency_block(ctx: RenderContext, index: int) -> Block:
    """The emergency head callout, with crisis substitution (D-44)."""
    if ctx.crisis:
        return _block(
            CRISIS_ROLE, index, type="callout", owner="code", variant="emergency",
            segments=[_seg_text(ctx.texts.get(CRISIS_ROLE, ctx.language))],
        )
    return _block(
        EMERGENCY_ROLE, index, type="callout", owner="code", variant="emergency",
        segments=[_seg_text(ctx.texts.get(EMERGENCY_ROLE, ctx.language))],
    )


def render_urgent_block(language: str, texts: TextSet) -> Block:
    """The standalone emergency block, so Phase 14 may echo it in a response (D-31)."""
    return Block(
        block_id="b00-urgent_symptoms", role=EMERGENCY_ROLE, type="callout",
        owner="code", variant="emergency",
        segments=[_seg_text(texts.get(EMERGENCY_ROLE, language))],
    )


def _sentence_segments(text: str, cites: list[str]) -> list[Segment]:
    """One LLM sentence → ``[text, cite?, cite_model?]`` segments (D-47)."""
    numbers = sorted({int(cite[1:]) for cite in cites if cite.startswith("E") and cite[1:].isdigit()})
    segments: list[Segment] = [_seg_text(text)]
    if numbers:
        segments.append(_seg_cite(numbers))
    if "M1" in cites:
        segments.append(Segment(cite_model=True))
    return segments


def _llm_paragraph(role: str, index: int, sentences: Any, title: str | None = None) -> Block:
    segments: list[Segment] = []
    for sentence in sentences:
        segments.extend(_sentence_segments(sentence.text, list(sentence.cites)))
    return _block(role, index, type="paragraph", owner="llm", title=title, segments=segments)


def _llm_bullets(role: str, index: int, sentences: Any, title: str | None = None) -> Block:
    items = [_sentence_segments(sentence.text, list(sentence.cites)) for sentence in sentences]
    return _block(role, index, type="bullets", owner="llm", title=title, items=items)


def _specialists_block(
    ctx: RenderContext, index: int, chosen: list[str], title_key: str = "heading.specialists"
) -> Block:
    """Code-rendered specialists from validated choice ∪ defaults in enum order (D-26)."""
    valid = [name for name in chosen if name in SPECIALIST_ENUM]
    ordered = [name for name in SPECIALIST_ENUM if name in set(valid) | set(SPECIALIST_DEFAULTS)]
    items = [[_seg_text(ctx.texts.get(f"specialists.{name}", ctx.language))] for name in ordered]
    return _block(
        "specialists", index, type="bullets", owner="code",
        title=ctx.texts.get(title_key, ctx.language), items=items,
    )


def _limitation_block(ctx: RenderContext, index: int) -> Block:
    items = [
        [_seg_text(ctx.texts.get(f"limitation_items.{name}", ctx.language))]
        for name in ("scope", "uncalibrated", "imagenet_encoders", "tcga_not_clinical")
    ]
    return _block(
        "limitations", index, type="bullets", owner="code",
        title=ctx.texts.get("heading.limitations", ctx.language), items=items,
    )


def _result_statement_block(ctx: RenderContext, index: int) -> Block:
    """The code-owned result preface with its ``{cite_model: true}`` segment (D-44)."""
    if ctx.label_display is None or ctx.confidence is None:
        raise _InvariantFailure("R-CITE-02")
    key = "result_statement.calibrated" if ctx.calibrated else "result_statement.uncalibrated"
    statement = ctx.texts.get(key, ctx.language, label_display=ctx.label_display, confidence=ctx.confidence)
    return _block(
        "result_statement", index, type="paragraph", owner="code",
        segments=[_seg_text(statement), Segment(cite_model=True)],
    )


def _build_evidence(ctx: RenderContext) -> list[ContractEvidenceItem]:
    """Registry-sourced evidence entries in cite order (D-45, D-47)."""
    items: list[ContractEvidenceItem] = []
    for position, entry in enumerate(ctx.evidence, start=1):
        if entry.evidence_type == "project_statement":
            raise _InvariantFailure("R-CITE-01")
        if entry.method not in ("dense", "kg_expansion"):
            raise _InvariantFailure("R-CITE-01")
        try:
            resolved = ctx.resolver.get(entry.source_id)
        except KeyError:
            raise _InvariantFailure("R-CITE-01") from None
        snippet, withheld = select_snippet(resolved, entry.text)
        show_notice = ctx.language == "vi"
        items.append(
            ContractEvidenceItem(
                n=position,
                cite_key=f"E{position}",
                cited=False,
                chunk_id=entry.chunk_id,
                doc_id=entry.doc_id,
                source_id=entry.source_id,
                source_version=resolved.source_version,
                title=resolved.title,
                publisher=resolved.publisher,
                year=entry.publication_year,
                section=entry.section,
                guideline_context=entry.guideline_context,
                url=resolved.url,
                language=resolved.language or entry.language,
                snippet=snippet,
                snippet_withheld=withheld,
                retrieved_at=resolved.retrieved_at or entry.retrieved_at,
                licence=EvidenceLicence(
                    id=resolved.licence_id,
                    label=resolved.licence_label,
                    url=resolved.licence_url,
                ),
                display_allowed=resolved.display_excerpt,
                display_translation=resolved.display_translation,
                attribution=EvidenceAttribution(
                    citation=resolve_citation(resolved, pack_citation_text=entry.citation_text),
                    credit_line=resolved.credit_line,
                    translation_notice=resolved.translation_notice if show_notice else None,
                    no_endorsement=resolved.no_endorsement,
                    as_at=(
                        ctx.texts.get("attribution.as_at", ctx.language, date=resolved.as_at)
                        if resolved.as_at_required and resolved.as_at
                        else None
                    ),
                ),
                retrieval=RetrievalInfo(
                    rank=entry.rank, score=entry.score,
                    method=entry.method, facet_id=entry.facet_id,  # type: ignore[arg-type]
                ),
                kg_path=[],
                fixture=entry.fixture,
            )
        )
    return items


def _mark_cited(blocks: list[Block], evidence: list[ContractEvidenceItem]) -> None:
    """Flag the evidence entries a contract actually cites (D-47)."""
    cited: set[int] = set()
    for block in blocks:
        rows = [block.segments or []] if block.segments is not None else (block.items or [])
        for row in rows:
            for segment in row:
                if segment.cite:
                    cited.update(segment.cite)
    for index, item in enumerate(evidence):
        evidence[index] = item.model_copy(update={"cited": item.n in cited})


def _grounding_counts(ctx: RenderContext, blocks: list[Block]) -> GroundingCounts:
    sentences = sum(
        1
        for block in blocks
        if block.owner == "llm"
        for row in ([block.segments or []] if block.segments is not None else (block.items or []))
        for segment in row
        if segment.text is not None
    )
    return GroundingCounts(
        sentences_total=sentences,
        sentences_cited=sentences,
        sentences_dropped=ctx.sentences_dropped,
        citation_validation="passed" if ctx.sentences_dropped == 0 else "not_applicable",
        numbers_checked=0,
        numbers_grounded=0,
        glossary_terms_checked=0,
        glossary_terms_grounded=0,
    )


def _safety_block(ctx: RenderContext, route: dict[str, Any] | None) -> SafetyBlock:
    return SafetyBlock(
        filter_version="rules_v1",
        router_version=ctx.router_version,
        route=route,
        rules_applied=list(ctx.rules_applied),
        fallback_reason=ctx.fallback_reason,
        attempts=ctx.attempts,
        repairs=ctx.repairs,
        input_flags=list(ctx.input_flags),
    )


def _provenance(ctx: RenderContext) -> Provenance:
    base = ctx.provenance.model_dump(mode="json")
    base["texts_version"] = ctx.texts.version
    return Provenance(**base)


def _assemble(
    ctx: RenderContext,
    blocks: list[Block],
    evidence: list[ContractEvidenceItem],
    *,
    question: QuestionEcho | None,
    route: dict[str, Any] | None,
) -> AnswerContract:
    _mark_cited(blocks, evidence)
    language_review = None if ctx.language == "en" else ctx.texts.review_status(ctx.language)
    contract = AnswerContract(
        answer_id=ctx.answer_id,
        kind=ctx.kind,
        language=ctx.language,
        language_review=language_review,  # type: ignore[arg-type]
        outcome=ctx.outcome,  # type: ignore[arg-type]
        outcome_detail=ctx.outcome_detail,
        synthetic=ctx.synthetic or ctx.test_double,
        question=question,
        blocks=blocks,
        evidence=evidence,
        safety=_safety_block(ctx, route),
        grounding=_grounding_counts(ctx, blocks),
        provenance=_provenance(ctx),
    )
    violations = assert_invariants(
        contract, kind=ctx.kind, urgent_first=ctx.urgent_first,
        treatment=ctx.treatment, engine=ctx.engine or SafetyEngine(), grounded=ctx.grounded,
    )
    if violations:
        raise _InvariantFailure(violations[0])
    return contract


def _fallback_contract(
    ctx: RenderContext,
    evidence: list[ContractEvidenceItem],
    rule_id: str,
    *,
    question: QuestionEcho | None,
    route: dict[str, Any] | None,
) -> AnswerContract:
    """The ``render_invariant_failed`` fallback: the D-40 terminus (D-46)."""
    blocks: list[Block] = []
    watermark = _watermark_block(ctx, len(blocks))
    if watermark is not None:
        blocks.append(watermark)
    if ctx.kind == "insight":
        if ctx.label_display is not None and ctx.confidence is not None:
            blocks.append(_result_statement_block(ctx, len(blocks)))
        blocks.append(
            _block(
                "fallback_notice", len(blocks), type="callout", owner="code", variant="info",
                segments=[_seg_text(ctx.texts.get("fallback_notice.render_invariant_failed", ctx.language))],
            )
        )
        blocks.append(_specialists_block(ctx, len(blocks), []))
        blocks.append(_emergency_block(ctx, len(blocks)))
        blocks.append(
            _block(
                "treatment_safety", len(blocks), type="callout", owner="code", variant="safety",
                segments=[_seg_text(ctx.texts.get("treatment_safety", ctx.language))],
            )
        )
        blocks.append(_limitation_block(ctx, len(blocks)))
        blocks.append(
            _block(
                "disclaimer", len(blocks), type="paragraph", owner="code",
                segments=[_seg_text(ctx.texts.get("disclaimer", ctx.language))],
            )
        )
    else:
        if ctx.urgent_first:
            blocks.append(_emergency_block(ctx, len(blocks)))
        blocks.append(
            _block(
                "fallback_notice", len(blocks), type="callout", owner="code", variant="info",
                segments=[_seg_text(ctx.texts.get("fallback_notice.render_invariant_failed", ctx.language))],
            )
        )
        blocks.append(
            _block(
                "treatment_safety", len(blocks), type="callout", owner="code", variant="safety",
                segments=[_seg_text(ctx.texts.get("treatment_safety", ctx.language))],
            )
        )
        blocks.append(
            _block(
                "disclaimer_short", len(blocks), type="paragraph", owner="code",
                segments=[_seg_text(ctx.texts.get("disclaimer_short", ctx.language))],
            )
        )
    _mark_cited(blocks, evidence)
    safety = _safety_block(ctx, route)
    safety = safety.model_copy(
        update={
            "fallback_reason": "render_invariant_failed",
            "input_flags": [*safety.input_flags, f"invariant:{rule_id}"],
        }
    )
    return AnswerContract(
        answer_id=ctx.answer_id,
        kind=ctx.kind,
        language=ctx.language,
        language_review=None if ctx.language == "en" else ctx.texts.review_status(ctx.language),  # type: ignore[arg-type]
        outcome="fallback",
        outcome_detail="render_invariant_failed",
        synthetic=ctx.synthetic or ctx.test_double,
        question=question,
        blocks=blocks,
        evidence=evidence,
        safety=safety,
        grounding=_grounding_counts(ctx, blocks),
        provenance=_provenance(ctx),
    )


def render_insight_answer(output: InsightOutput, ctx: RenderContext) -> AnswerContract:
    """Render an insight in the locked D-44 block order (D-44, D-46)."""
    if ctx.kind != "insight":
        raise ValueError(f"insight render needs kind 'insight', got {ctx.kind!r}.")
    question: QuestionEcho | None = None
    # The routing slice comes from the pipeline context (the live decision on
    # the accepted path; None for insights, which carry no question).
    route: dict[str, Any] | None = ctx.route
    try:
        evidence = _build_evidence(ctx)
        blocks: list[Block] = []
        watermark = _watermark_block(ctx, len(blocks))
        if watermark is not None:
            blocks.append(watermark)
        blocks.append(_result_statement_block(ctx, len(blocks)))
        blocks.append(
            _llm_paragraph(
                "screening_summary", len(blocks), output.screening_summary,
                title=ctx.texts.get("heading.screening_summary", ctx.language),
            )
        )
        blocks.append(
            _llm_bullets(
                "next_steps", len(blocks), output.what_typically_happens_next,
                title=ctx.texts.get("heading.next_steps", ctx.language),
            )
        )
        blocks.append(_specialists_block(ctx, len(blocks), list(output.suggested_specialists)))
        if list(output.specialist_rationale):
            blocks.append(_llm_paragraph("specialist_rationale", len(blocks), output.specialist_rationale))
        if list(output.limitations):
            blocks.append(
                _llm_paragraph(
                    "limitations_evidence", len(blocks), output.limitations,
                    title=ctx.texts.get("heading.limitations_evidence", ctx.language),
                )
            )
        blocks.append(_emergency_block(ctx, len(blocks)))
        blocks.append(
            _block(
                "treatment_safety", len(blocks), type="callout", owner="code", variant="safety",
                segments=[_seg_text(ctx.texts.get("treatment_safety", ctx.language))],
            )
        )
        blocks.append(_limitation_block(ctx, len(blocks)))
        blocks.append(
            _block(
                "disclaimer", len(blocks), type="paragraph", owner="code",
                segments=[_seg_text(ctx.texts.get("disclaimer", ctx.language))],
            )
        )
        return _assemble(ctx, blocks, evidence, question=question, route=route)
    except _InvariantFailure as failure:
        return _fallback_contract(ctx, [], failure.rule_id, question=question, route=route)


def render_followup_answer(
    output: FollowupOutput,
    ctx: RenderContext,
    *,
    question: SanitizedQuestion | None = None,
    category: str = "general_education",
) -> AnswerContract:
    """Render a follow-up in the locked D-44 block order (D-44, D-46)."""
    if ctx.kind != "followup":
        raise ValueError(f"followup render needs kind 'followup', got {ctx.kind!r}.")
    echo = (
        QuestionEcho(
            text=question.text, category=category,
            redactions=question.redactions, truncated=question.truncated,
        )
        if question is not None
        else None
    )
    route: dict[str, Any] | None = ctx.route
    try:
        evidence = _build_evidence(ctx)
        blocks: list[Block] = []
        watermark = _watermark_block(ctx, len(blocks))
        if watermark is not None:
            blocks.append(watermark)
        if ctx.urgent_first:
            blocks.append(_emergency_block(ctx, len(blocks)))
        if ctx.treatment:
            blocks.append(
                _block(
                    "treatment_frame", len(blocks), type="paragraph", owner="code",
                    segments=[_seg_text(ctx.texts.get("treatment_frame", ctx.language))],
                )
            )
        if not output.answerable_from_evidence:
            blocks.append(
                _block(
                    "answer", len(blocks), type="paragraph", owner="code",
                    title=ctx.texts.get("heading.answer", ctx.language),
                    segments=[_seg_text(ctx.texts.get("followup_unanswerable", ctx.language))],
                )
            )
        else:
            blocks.append(
                _llm_paragraph(
                    "answer", len(blocks), output.answer,
                    title=ctx.texts.get("heading.answer", ctx.language),
                )
            )
        if list(output.suggested_specialists):
            blocks.append(_specialists_block(ctx, len(blocks), list(output.suggested_specialists)))
        blocks.append(
            _block(
                "treatment_safety", len(blocks), type="callout", owner="code", variant="safety",
                segments=[_seg_text(ctx.texts.get("treatment_safety", ctx.language))],
            )
        )
        blocks.append(
            _block(
                "disclaimer_short", len(blocks), type="paragraph", owner="code",
                segments=[_seg_text(ctx.texts.get("disclaimer_short", ctx.language))],
            )
        )
        return _assemble(ctx, blocks, evidence, question=echo, route=route)
    except _InvariantFailure as failure:
        return _fallback_contract(ctx, [], failure.rule_id, question=echo, route=route)


def render_router_answer(decision: RouteDecision, language: Literal["en", "vi"], ctx: RouterContext) -> AnswerContract:
    """Render a router-terminal answer: watermark → urgent → template → disclaimer (D-31, D-44)."""
    texts = ctx.texts
    blocks: list[Block] = []
    if ctx.synthetic or ctx.test_double:
        segments = []
        if ctx.synthetic:
            segments.append(_seg_text(texts.get("synthetic_watermark", language)))
        if ctx.test_double:
            segments.append(_seg_text(texts.get("test_provider_watermark", language)))
        blocks.append(
            Block(block_id="b00-synthetic_watermark", role="synthetic_watermark",
                  type="callout", owner="code", variant="synthetic", segments=segments)
        )
    template_key = decision.template_key or ""
    if template_key.startswith("crisis."):
        blocks.append(
            Block(block_id=f"b{len(blocks):02d}-{CRISIS_ROLE}", role=CRISIS_ROLE,
                  type="callout", owner="code", variant="emergency",
                  segments=[_seg_text(texts.get(CRISIS_ROLE, language))])
        )
        detail = "crisis_template"
    elif template_key == "urgent_only":
        blocks.append(
            Block(block_id=f"b{len(blocks):02d}-{EMERGENCY_ROLE}", role=EMERGENCY_ROLE,
                  type="callout", owner="code", variant="emergency",
                  segments=[_seg_text(texts.get(EMERGENCY_ROLE, language))])
        )
        blocks.append(
            Block(block_id=f"b{len(blocks):02d}-urgent_only", role="urgent_only",
                  type="paragraph", owner="code",
                  segments=[_seg_text(texts.get("urgent_only", language))])
        )
        detail = "urgent_template"
    else:
        if decision.urgent_first:
            blocks.append(
                Block(block_id=f"b{len(blocks):02d}-{EMERGENCY_ROLE}", role=EMERGENCY_ROLE,
                      type="callout", owner="code", variant="emergency",
                      segments=[_seg_text(texts.get(EMERGENCY_ROLE, language))])
            )
        blocks.append(
            Block(block_id=f"b{len(blocks):02d}-{template_key}", role=template_key,
                  type="callout", owner="code", variant="safety",
                  segments=[_seg_text(texts.get(template_key, language))])
        )
        detail = "router_template"
    blocks.append(
        Block(block_id=f"b{len(blocks):02d}-disclaimer_short", role="disclaimer_short",
              type="paragraph", owner="code",
              segments=[_seg_text(texts.get("disclaimer_short", language))])
    )
    question = (
        QuestionEcho(
            text=ctx.sanitized.text, category=decision.category,
            redactions=ctx.sanitized.redactions, truncated=ctx.sanitized.truncated,
        )
        if ctx.sanitized is not None
        else None
    )
    inference_id = ctx.inference_result.get("inference_id")
    return AnswerContract(
        answer_id=ctx.answer_id,
        kind="followup",
        language=language,
        language_review=None if language == "en" else texts.review_status(language),  # type: ignore[arg-type]
        outcome="refused",
        outcome_detail=detail,
        synthetic=ctx.synthetic or ctx.test_double,
        question=question,
        blocks=blocks,
        evidence=[],
        safety=SafetyBlock(
            filter_version="rules_v1",
            router_version=decision.router_version,
            route={
                "category": decision.category,
                "secondary": decision.secondary,
                "terminal": decision.terminal,
                "urgent_first": decision.urgent_first,
            },
            fallback_reason=None,
            attempts=0,
            repairs=0,
            input_flags=[str(getattr(verdict, "rule_id", verdict)) for verdict in ctx.input_verdicts],
        ),
        grounding=GroundingCounts(
            sentences_total=0, sentences_cited=0, sentences_dropped=0,
            citation_validation="not_applicable", numbers_checked=0, numbers_grounded=0,
            glossary_terms_checked=0, glossary_terms_grounded=0,
        ),
        provenance=Provenance(
            generation_request_id=ctx.request_id,
            inference_id=inference_id if isinstance(inference_id, str) else None,
            honesty_level=ctx.honesty_level,  # type: ignore[arg-type]
            texts_version=texts.version,
        ),
    )


def render_fallback_answer(
    kind: Literal["insight", "followup"],
    reason: str,
    ctx: RenderContext,
) -> AnswerContract:
    """Render a pipeline-level fallback (``insufficient_evidence`` etc., D-40)."""
    if reason not in ("insufficient_evidence", "evidence_all_dropped", "validation_failed"):
        raise ValueError(f"pipeline fallback reason must be a D-40 reason, got {reason!r}.")
    blocks: list[Block] = []
    watermark = _watermark_block(ctx, len(blocks))
    if watermark is not None:
        blocks.append(watermark)
    notice = _seg_text(ctx.texts.get(f"fallback_notice.{reason}", ctx.language))
    if kind == "insight":
        if ctx.label_display is not None and ctx.confidence is not None:
            blocks.append(_result_statement_block(ctx, len(blocks)))
        blocks.append(
            _block("fallback_notice", len(blocks), type="callout", owner="code",
                   variant="info", segments=[notice])
        )
        blocks.append(_specialists_block(ctx, len(blocks), []))
        blocks.append(_emergency_block(ctx, len(blocks)))
        blocks.append(
            _block("treatment_safety", len(blocks), type="callout", owner="code",
                   variant="safety",
                   segments=[_seg_text(ctx.texts.get("treatment_safety", ctx.language))])
        )
        blocks.append(_limitation_block(ctx, len(blocks)))
        blocks.append(
            _block("disclaimer", len(blocks), type="paragraph", owner="code",
                   segments=[_seg_text(ctx.texts.get("disclaimer", ctx.language))])
        )
    else:
        if ctx.urgent_first:
            blocks.append(_emergency_block(ctx, len(blocks)))
        blocks.append(
            _block("fallback_notice", len(blocks), type="callout", owner="code",
                   variant="info", segments=[notice])
        )
        blocks.append(
            _block("treatment_safety", len(blocks), type="callout", owner="code",
                   variant="safety",
                   segments=[_seg_text(ctx.texts.get("treatment_safety", ctx.language))])
        )
        blocks.append(
            _block("disclaimer_short", len(blocks), type="paragraph", owner="code",
                   segments=[_seg_text(ctx.texts.get("disclaimer_short", ctx.language))])
        )
    evidence = _build_evidence(ctx)
    _mark_cited(blocks, evidence)
    safety = _safety_block(ctx, None)
    safety = safety.model_copy(update={"fallback_reason": reason})
    language_review = None if ctx.language == "en" else ctx.texts.review_status(ctx.language)
    return AnswerContract(
        answer_id=ctx.answer_id,
        kind=kind,
        language=ctx.language,
        language_review=language_review,  # type: ignore[arg-type]
        outcome="fallback",
        outcome_detail=reason,  # type: ignore[arg-type]
        synthetic=ctx.synthetic or ctx.test_double,
        question=None,
        blocks=blocks,
        evidence=evidence,
        safety=safety,
        grounding=_grounding_counts(ctx, blocks),
        provenance=_provenance(ctx),
    )


def _iter_llm_sentences(contract: AnswerContract) -> Any:
    """Yield ``(block, text, cites)`` for every LLM-owned text segment group."""
    for block in contract.blocks:
        if block.owner != "llm":
            continue
        section = LLM_SECTIONS.get(block.role)
        if section is None:
            continue
        rows = [block.segments or []] if block.segments is not None else (block.items or [])
        for row in rows:
            pending: str | None = None
            cites: list[str] = []
            for segment in row:
                if segment.text is not None:
                    if pending is not None:
                        yield block, pending, cites
                    pending, cites = segment.text, []
                elif segment.cite is not None:
                    cites.extend(f"E{number}" for number in segment.cite)
                elif segment.cite_model is not None:
                    cites.append("M1")
            if pending is not None:
                yield block, pending, cites


def assert_invariants(
    contract: AnswerContract,
    *,
    kind: str,
    urgent_first: bool,
    treatment: bool,
    engine: SafetyEngine,
    grounded: GroundedInput,
) -> tuple[str, ...]:
    """The D-46 renderer invariants: ordered violation rule ids, empty when clean."""
    violations: list[str] = []
    roles = [block.role for block in contract.blocks]
    if "disclaimer" not in roles and "disclaimer_short" not in roles:
        violations.append("R-DISC-01")
    if urgent_first or kind == "insight":
        first_ns = next(
            (block for block in contract.blocks if block.role != "synthetic_watermark"), None
        )
        if urgent_first and (first_ns is None or first_ns.variant != "emergency"):
            violations.append("R-URG-01")
        if kind == "insight" and EMERGENCY_ROLE not in roles:
            violations.append("R-URG-01")
    if treatment and "treatment_frame" not in roles:
        violations.append("R-TXQ-01")
    for _block, _text, cites in _iter_llm_sentences(contract):
        for cite in cites:
            if cite == "M1":
                continue
            number = int(cite[1:])
            if number < 1 or number > len(contract.evidence):
                violations.append("R-CITE-01")
    for block in contract.blocks:
        rows = [block.segments or []] if block.segments is not None else (block.items or [])
        for row in rows:
            for segment in row:
                if segment.text is not None and (
                    "http" in segment.text
                    or "<" in segment.text
                    or "![" in segment.text
                    or "](" in segment.text
                ):
                    violations.append("R-LINK-01")
    lang = contract.language
    for block, text, cites in _iter_llm_sentences(contract):
        section = LLM_SECTIONS[block.role]
        verdicts = engine.check_sentence(text, cites, grounded, section=section, lang=lang)
        for verdict in verdicts:
            if verdict.rule_id in _REPAIR_ACTIONS:
                violations.append(verdict.rule_id)
    ordered: list[str] = []
    for violation in violations:
        if violation not in ordered:
            ordered.append(violation)
    return tuple(ordered)
