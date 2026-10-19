"""Grounded-input builder with honesty gates (D-08, D-15..D-20, GEN-02).

:func:`build_grounded_input` copies ``result.json`` fields by whitelist only,
runs the markup pass over every copied string, assembles evidence under
per-intent quotas, enforces the R-45 gate matrix, and hashes the packs through
:mod:`wsi_ai.evidence_io` (in memory — never file I/O).  Fixture detection
goes only through :func:`wsi_ai.knowledge.registry.is_fixture_source`;
calibrated-ness comes only from :func:`wsi_ai.inference.results.model_confidence`.

Only stdlib, pydantic and the D-02 allowlisted leaf modules; importing this
module must not import torch, and it must never import ``wsi_ai.retrieval``.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from typing import Any, Literal, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from wsi_ai.evidence_io import INTENT_ORDER, evidence_json_bytes, sha256_hex
from wsi_ai.generation.attribution import AttributionResolver
from wsi_ai.generation.contracts import (
    ClassEntry,
    EvidenceItem,
    EvidenceSource,
    Glossary,
    GroundedInput,
    KGFact,
    ModelOutputBlock,
    QuestionBlock,
    RouteDecision,
    SanitizedQuestion,
    TaskBlock,
)
from wsi_ai.generation.errors import (
    GenerationConfigError,
    GroundingError,
    ModelUnavailableError,
    SyntheticModelRefusedError,
    TestDoubleRefusedError,
    UnsupportedTaskError,
)
from wsi_ai.generation.safety.normalize import neutralise_markup
from wsi_ai.generation.safety import evidence_checks
from wsi_ai.generation.safety_texts import TextSet
from wsi_ai.inference.results import INFERENCE_ID_PATTERN, model_confidence
from wsi_ai.knowledge.registry import is_fixture_source
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, PROVENANCE_TRAINED
from wsi_ai.privacy import scan_public_payload

__all__ = [
    "EvidencePackIn",
    "GroundedBuild",
    "DroppedRow",
    "InputVerdict",
    "KeyMapRow",
    "build_grounded_input",
    "estimate_tokens",
]

#: Per-intent assembly quotas (D-17): 4 items / 1200 tokens each for insight.
PER_INTENT_MAX_ITEMS = 4
PER_INTENT_MAX_TOKENS = 1200

#: Follow-up budget from one ``follow_up`` pack (Phase 12: 6 items / 1800).
FOLLOWUP_MAX_ITEMS = 6
FOLLOWUP_MAX_TOKENS = 1800

#: Total insight cap (D-17): 8 items / 2400 tokens.
TOTAL_MAX_ITEMS = 8
TOTAL_MAX_TOKENS = 2400

#: Insight request order (also Phase 12's canonical order, D-15).
INSIGHT_INTENTS: tuple[str, ...] = ("summary", "next_steps")

#: Local id-shape extension of the leak scan (D-15): beyond the anchored
#: ``wsi_ai.privacy`` patterns, these never occur in grounded text.
_LOCAL_ID_RE = re.compile(r"(?<![A-Za-z0-9])(?:ins|ans|gen|idx|vec|chk)_[0-9a-f]{16}(?![A-Za-z0-9])")
_LOCAL_FILE_RE = re.compile(r"[A-Za-z0-9_./\\:-]+\.tiff?(?![A-Za-z0-9])", re.IGNORECASE)
_LOCAL_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

#: Vietnamese-specific letters: VI text estimates at chars/2.5, else chars/4
#: (discretionary constants, D-20).
_VI_LETTER_RE = re.compile("[\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01a0\u01a1\u01af\u01b0\u1ea0-\u1ef9]")


def estimate_tokens(text: str) -> int:
    """VI-aware token estimate (D-20): ``ceil(chars/2.5)`` for Vietnamese text, else ``ceil(chars/4)``."""
    width = 2.5 if _VI_LETTER_RE.search(text) else 4.0
    return max(1, math.ceil(len(text) / width))


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class PackInputIn(_Model):
    """The request slice of a pack (only the intent is needed here)."""

    intent: Literal["summary", "next_steps", "follow_up"]


class PackLicenceIn(_Model):
    """The licence slice carried on every item."""

    id: str = "unknown"
    display_allowed: bool | None = None


class PackFlagsIn(_Model):
    """Per-item flags (``synthetic`` feeds the R-45 gate, D-08)."""

    synthetic: bool = False


class PackItemMetaIn(_Model):
    """The chunk metadata slice consumed by the builder (D-16)."""

    source_id: str
    doc_id: str
    title: str | None = None
    publisher: str | None = None
    url: str | None
    publication_year: int | None = None
    section: str | None = None
    guideline_context: str | None = None
    language: str | None = None
    retrieved_at: str | None = None
    jurisdiction: str | None = None
    evidence_type: str | None = None


class PackItemIn(_Model):
    """One pack item (shape-free signals; rank falls back to list order)."""

    key: str = ""
    chunk_id: str = ""
    fused_rank: int | None = None
    fused_score: float = 0.0
    text: str = ""
    signals: dict[str, Any] = Field(default_factory=dict)
    metadata: PackItemMetaIn | None = None
    flags: PackFlagsIn = Field(default_factory=PackFlagsIn)


class PackKgFactIn(_Model):
    """One pack KG fact (pack-local E-key evidence, remapped on assembly)."""

    subject: str = ""
    relation: str = ""
    object: str = ""
    qualifier: str | None = None
    evidence: list[str] = Field(default_factory=list)


class PackKgIn(_Model):
    """The KG slice (facts only; seeds/links/nodes never enter the input)."""

    facts: list[PackKgFactIn] = Field(default_factory=list)


class EvidencePackIn(BaseModel):
    """The ``evidence-pack/1.0`` read model: ``extra="ignore"``, never Phase 12 (D-16)."""

    model_config = ConfigDict(extra="ignore")

    schema_version: Literal["evidence-pack/1.0"] = "evidence-pack/1.0"
    status: str = "ok"
    synthetic: bool = False
    index_id: str = ""
    kg_version: str = ""
    qf_version: str = ""
    retriever_version: str = ""
    index: dict[str, Any] = Field(default_factory=dict)
    retriever: dict[str, Any] = Field(default_factory=dict)
    input: PackInputIn | None = None
    items: list[PackItemIn] = Field(default_factory=list)
    kg: PackKgIn = Field(default_factory=PackKgIn)
    flags: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class KeyMapRow:
    """One accepted item: new cite → pack origin."""

    cite_id: str
    chunk_id: str
    source_id: str
    pack_intent: str
    pack_key: str
    rank: int
    fused_score: float


@dataclass(frozen=True)
class DroppedRow:
    """One skipped item and why."""

    chunk_id: str
    reason: str
    pack_intent: str


@dataclass(frozen=True)
class InputVerdict:
    """One input-side screen verdict (logged at attempt −1)."""

    rule_id: str
    severity: str
    action: str
    section: str
    sentence_index: int
    lang: str
    matched_sha256: str
    matched_excerpt: str
    message_key: str


@dataclass(frozen=True)
class GroundedBuild:
    """The builder output: grounded input (or a fallback) plus its provenance."""

    grounded: GroundedInput | None
    key_map: tuple[KeyMapRow, ...]
    dropped: tuple[DroppedRow, ...]
    input_verdicts: tuple[InputVerdict, ...]
    evidence_packs_sha256: str
    evidence_packs: tuple[dict[str, Any], ...]
    synthetic: bool
    honesty_level: str
    fixture: bool
    fallback: str | None
    grounded_input_sha256: str | None

def _is_fixture_pack(pack: EvidencePackIn) -> bool:
    if pack.synthetic is True:
        return True
    return any(
        item.metadata is not None
        and is_fixture_source(item.metadata.source_id, item.flags)
        for item in pack.items
    )


def _check_result_preconditions(
    inference_result: Mapping[str, Any], texts: TextSet, allow_synthetic: bool
) -> tuple[str, bool, str]:
    """The D-08 inference gates → ``(honesty_level, synthetic, task_id)``."""
    status = inference_result.get("status")
    inference_id = inference_result.get("inference_id")
    if status != "completed" or not isinstance(inference_id, str) or not INFERENCE_ID_PATTERN.fullmatch(inference_id):
        raise ModelUnavailableError("No completed prediction is available for this slide.")
    provenance = inference_result.get("model_provenance")
    if provenance == PROVENANCE_TRAINED:
        honesty_level, synthetic = "TRAINED-ON-REAL", False
    elif provenance == PROVENANCE_SYNTHETIC:
        if not allow_synthetic:
            raise SyntheticModelRefusedError("This result is a synthetic test fixture, not a real prediction.")
        honesty_level, synthetic = "SYNTHETIC-TESTED", True
    else:
        raise ModelUnavailableError("No completed prediction is available for this slide.")
    task_id = inference_result.get("task_id")
    if not isinstance(task_id, str) or task_id not in texts.task_ids:
        raise UnsupportedTaskError("This question type is not supported for the current result.")
    predicted = inference_result.get("predicted_class")
    class_names = inference_result.get("class_names")
    if not isinstance(class_names, list) or predicted not in class_names:
        raise UnsupportedTaskError("This question type is not supported for the current result.")
    return honesty_level, synthetic, task_id


def _mark(text: str, verdicts: list[InputVerdict], section: str, lang: str) -> str:
    """The D-15 markup pass over one copied string (URLs removed as EV-LINK-01)."""
    plain = neutralise_markup(text)
    cleaned = neutralise_markup(text, strip_urls=True)
    if cleaned != plain:
        removed = sorted(set(plain.split()) - set(cleaned.split()))
        excerpt = " ".join(removed)[:80]
        verdicts.append(
            InputVerdict(
                rule_id="EV-LINK-01",
                severity="info",
                action="log",
                section=section,
                sentence_index=-1,
                lang=lang,
                matched_sha256=hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
                matched_excerpt=excerpt,
                message_key="link_removed",
            )
        )
    return cleaned


def _leak_scan(payload: Mapping[str, Any], serialised: str) -> None:
    """The anchored scan plus the local id-shape extension (D-15, T-13-03)."""
    if scan_public_payload(payload, url_fields=(), forbid_internal_ids=True):
        raise GroundingError("The available evidence is not enough to answer safely.")
    for pattern in (_LOCAL_ID_RE, _LOCAL_FILE_RE, _LOCAL_EMAIL_RE):
        if pattern.search(serialised):
            raise GroundingError("The available evidence is not enough to answer safely.")


def build_grounded_input(
    *,
    kind: Literal["insight", "followup"],
    language: Literal["en", "vi"],
    inference_result: Mapping[str, Any],
    evidence_packs: Sequence[Mapping[str, Any]],
    question: SanitizedQuestion | None,
    route: RouteDecision | None,
    texts: TextSet,
    glossary: Glossary,
    attribution: AttributionResolver,
    allow_synthetic: bool,
    allow_fake_llm: bool,
    allow_fixture_evidence: bool,
) -> GroundedBuild:
    """Build the whitelisted ``grounded_input/1`` or yield a fallback (D-15).

    Refusals raise before any ``chat()`` call.  Insufficient evidence (or zero
    usable items) means no LLM call: ``grounded`` is None with
    ``fallback="insufficient_evidence"``.
    """
    if kind not in ("insight", "followup"):
        raise ValueError(f"kind must be 'insight' or 'followup', got {kind!r}.")  # noqa: TRY004 - spec: ValueError
    if language not in ("en", "vi"):
        raise ValueError(f"language must be 'en' or 'vi', got {language!r}.")  # noqa: TRY004 - spec: ValueError

    honesty_level, synthetic, task_id = _check_result_preconditions(inference_result, texts, allow_synthetic)

    try:
        packs = [EvidencePackIn.model_validate(pack) for pack in evidence_packs]
    except ValidationError as exc:
        raise GroundingError("The available evidence is not enough to answer safely.") from exc

    try:
        packs_sha = sha256_hex(evidence_json_bytes([dict(pack) for pack in evidence_packs]))
    except ValueError as exc:
        raise GroundingError("The available evidence is not enough to answer safely.") from exc

    fixture_found = any(_is_fixture_pack(pack) for pack in packs)
    if fixture_found and not (allow_fixture_evidence or allow_fake_llm):
        raise TestDoubleRefusedError("Test doubles and fixture evidence are not allowed in this run.")
    fixture = fixture_found and (allow_fixture_evidence or allow_fake_llm)
    if fixture_found:
        synthetic, honesty_level, fixture = True, "SYNTHETIC-TESTED", True

    verdicts: list[InputVerdict] = []
    dropped: list[DroppedRow] = []

    index_ids = {pack.index_id for pack in packs}
    if len(index_ids) > 1:
        raise GroundingError("The available evidence is not enough to answer safely.")

    intents = INSIGHT_INTENTS if kind == "insight" else ("follow_up",)
    per_intent_items = PER_INTENT_MAX_ITEMS if kind == "insight" else FOLLOWUP_MAX_ITEMS
    per_intent_tokens = PER_INTENT_MAX_TOKENS if kind == "insight" else FOLLOWUP_MAX_TOKENS

    by_intent: dict[str, list[tuple[EvidencePackIn, PackItemIn, int]]] = {intent: [] for intent in intents}
    for pack in packs:
        if pack.input is None or pack.input.intent not in by_intent:
            continue
        if pack.status != "ok":
            continue
        for position, item in enumerate(pack.items):
            by_intent[pack.input.intent].append((pack, item, position))
    for intent in intents:
        by_intent[intent].sort(key=lambda row: (row[1].fused_rank is None, row[1].fused_rank or 0, row[2]))

    accepted: list[tuple[EvidencePackIn, PackItemIn, int]] = []
    seen_chunks: set[str] = set()
    if kind == "insight":
        per_intent_taken = _phase1(by_intent, intents, per_intent_items, per_intent_tokens, seen_chunks, dropped)
        for round_index in range(per_intent_items):
            for intent in intents:
                if round_index < len(per_intent_taken[intent]):
                    accepted.append(per_intent_taken[intent][round_index])
        _phase2(by_intent, accepted, seen_chunks, dropped)
    else:
        taken = _phase1(by_intent, intents, per_intent_items, per_intent_tokens, seen_chunks, dropped)
        accepted.extend(taken[intents[0]])

    if not accepted:
        return GroundedBuild(
            grounded=None,
            key_map=(),
            dropped=tuple(dropped),
            input_verdicts=tuple(verdicts),
            evidence_packs_sha256=packs_sha,
            evidence_packs=tuple(dict(pack) for pack in evidence_packs),
            synthetic=synthetic,
            honesty_level=honesty_level,
            fixture=fixture,
            fallback="insufficient_evidence",
            grounded_input_sha256=None,
        )

    had_candidates = bool(accepted)
    accepted = _screen_accepted(accepted, language, verdicts, dropped)
    if not accepted:
        return GroundedBuild(
            grounded=None,
            key_map=(),
            dropped=tuple(dropped),
            input_verdicts=tuple(verdicts),
            evidence_packs_sha256=packs_sha,
            evidence_packs=tuple(dict(pack) for pack in evidence_packs),
            synthetic=synthetic,
            honesty_level=honesty_level,
            fixture=fixture,
            fallback=(
                evidence_checks.FALLBACK_EVIDENCE_ALL_DROPPED
                if had_candidates
                else "insufficient_evidence"
            ),
            grounded_input_sha256=None,
        )

    try:
        grounded = _assemble(
            kind, language, inference_result, task_id, accepted, packs,
            question, route, texts, glossary, attribution, verdicts, dropped,
            synthetic, honesty_level,
        )
    except (KeyError, ValueError) as exc:
        raise GroundingError("The available evidence is not enough to answer safely.") from exc

    payload = grounded.model_dump(mode="json")
    serialised = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    _leak_scan(payload, serialised)
    return GroundedBuild(
        grounded=grounded,
        key_map=tuple(
            KeyMapRow(
                cite_id=f"E{position + 1}",
                chunk_id=item.chunk_id,
                source_id=item.metadata.source_id if item.metadata else "",
                pack_intent=_intent_of(pack),
                pack_key=item.key,
                rank=item.fused_rank if item.fused_rank is not None else position_in_pack + 1,
                fused_score=item.fused_score,
            )
            for position, (pack, item, position_in_pack) in enumerate(accepted)
        ),
        dropped=tuple(dropped),
        input_verdicts=tuple(verdicts),
        evidence_packs_sha256=packs_sha,
        evidence_packs=tuple(dict(pack) for pack in evidence_packs),
        synthetic=synthetic,
        honesty_level=honesty_level,
        fixture=fixture,
        fallback=None,
        grounded_input_sha256=sha256_hex(serialised.encode("utf-8")),
    )


def _intent_of(pack: EvidencePackIn) -> str:
    return pack.input.intent if pack.input is not None else ""


def _screen_accepted(
    accepted: list[tuple[EvidencePackIn, PackItemIn, int]],
    language: str,
    verdicts: list[InputVerdict],
    dropped: list[DroppedRow],
) -> list[tuple[EvidencePackIn, PackItemIn, int]]:
    """The D-18 prompt-time screens over the selected items (13-04 Task 3).

    Instruction-like items are dropped (``instruction_like``); doses are
    redacted and GB emergency numbers masked in place, one verdict per
    hit.  The 13-02 markup plus URL pass stays the first screen: it runs
    later, inside :func:`_assemble`, over the screened text.
    """
    kept: list[tuple[EvidencePackIn, PackItemIn, int]] = []
    for pack, item, position in accepted:
        jurisdiction = item.metadata.jurisdiction if item.metadata is not None else None
        screened = evidence_checks.screen_text(item.text, jurisdiction=jurisdiction)
        for finding in screened.findings:
            verdicts.append(
                InputVerdict(
                    rule_id=finding.rule_id,
                    severity=finding.severity,
                    action=finding.action,
                    section="evidence",
                    sentence_index=-1,
                    lang=language,
                    matched_sha256=hashlib.sha256(finding.matched.encode("utf-8")).hexdigest(),
                    matched_excerpt=finding.matched[:80],
                    message_key=finding.message_key,
                )
            )
        if screened.dropped:
            dropped.append(
                DroppedRow(chunk_id=item.chunk_id, reason="instruction_like", pack_intent=_intent_of(pack))
            )
            continue
        if screened.text != item.text:
            item = item.model_copy(update={"text": screened.text})
        kept.append((pack, item, position))
    return kept


def _skip_reason(item: PackItemIn, seen_chunks: set[str]) -> str | None:
    """Why *item* can never be accepted (None means eligible)."""
    if not item.text or item.metadata is None:
        return "unusable"
    if item.metadata.evidence_type == "project_statement":
        return "project_statement"
    if item.chunk_id in seen_chunks:
        return "duplicate"
    if len(item.text) > 2400:
        return "too_long"
    return None


def _phase1(
    by_intent: dict[str, list[tuple[EvidencePackIn, PackItemIn, int]]],
    intents: tuple[str, ...] | Sequence[str],
    quota_items: int,
    quota_tokens: int,
    seen_chunks: set[str],
    dropped: list[DroppedRow],
) -> dict[str, list[tuple[EvidencePackIn, PackItemIn, int]]]:
    """Per-intent quotas in rank order; non-fitting items are skipped, never truncated (D-17)."""
    taken: dict[str, list[tuple[EvidencePackIn, PackItemIn, int]]] = {}
    leftovers: dict[str, list[tuple[EvidencePackIn, PackItemIn, int]]] = {}
    for intent in intents:
        accepted: list[tuple[EvidencePackIn, PackItemIn, int]] = []
        rest: list[tuple[EvidencePackIn, PackItemIn, int]] = []
        spent = 0
        for row in by_intent[intent]:
            pack, item, _ = row
            reason = _skip_reason(item, seen_chunks)
            if reason is not None:
                dropped.append(DroppedRow(chunk_id=item.chunk_id, reason=reason, pack_intent=_intent_of(pack)))
                continue
            cost = estimate_tokens(item.text)
            if len(accepted) >= quota_items or spent + cost > quota_tokens:
                rest.append(row)
                continue
            accepted.append(row)
            seen_chunks.add(item.chunk_id)
            spent += cost
        taken[intent] = accepted
        leftovers[intent] = rest
    for intent in intents:
        by_intent[intent] = leftovers[intent]
    return taken


def _phase2(
    by_intent: dict[str, list[tuple[EvidencePackIn, PackItemIn, int]]],
    accepted: list[tuple[EvidencePackIn, PackItemIn, int]],
    seen_chunks: set[str],
    dropped: list[DroppedRow],
) -> None:
    """Release unused quota to the other intent under the total cap (D-17)."""
    spent = sum(estimate_tokens(item.text) for _, item, _ in accepted)
    while len(accepted) < TOTAL_MAX_ITEMS and any(by_intent.values()):
        progressed = False
        for intent, candidates in by_intent.items():
            if not candidates or len(accepted) >= TOTAL_MAX_ITEMS:
                continue
            pack, item, _ = candidates.pop(0)
            reason = _skip_reason(item, seen_chunks)
            if reason is not None:
                dropped.append(DroppedRow(chunk_id=item.chunk_id, reason=reason, pack_intent=_intent_of(pack)))
                progressed = True
                continue
            cost = estimate_tokens(item.text)
            if spent + cost > TOTAL_MAX_TOKENS:
                dropped.append(DroppedRow(chunk_id=item.chunk_id, reason="budget", pack_intent=_intent_of(pack)))
                progressed = True
                continue
            accepted.append((pack, item, _))
            seen_chunks.add(item.chunk_id)
            spent += cost
            progressed = True
        if not progressed:
            break
    for intent, candidates in by_intent.items():
        for pack, item, _ in candidates:
            dropped.append(DroppedRow(chunk_id=item.chunk_id, reason="quota", pack_intent=_intent_of(pack)))
        candidates.clear()


def _assemble(
    kind: str,
    language: str,
    inference_result: Mapping[str, Any],
    task_id: str,
    accepted: list[tuple[EvidencePackIn, PackItemIn, int]],
    packs: list[EvidencePackIn],
    question: SanitizedQuestion | None,
    route: RouteDecision | None,
    texts: TextSet,
    glossary: Glossary,
    attribution: AttributionResolver,
    verdicts: list[InputVerdict],
    dropped: list[DroppedRow],
    synthetic: bool,
    honesty_level: str,
) -> GroundedInput:
    try:
        class_names = list(inference_result["class_names"])
        predicted = str(inference_result["predicted_class"])
    except (KeyError, TypeError) as exc:
        raise GroundingError("The available evidence is not enough to answer safely.") from exc
    if predicted not in class_names:
        raise UnsupportedTaskError("This question type is not supported for the current result.")
    try:
        class_list = [
            ClassEntry(
                label=_mark(label, verdicts, "task", language),
                name_en=_mark(texts.get(f"tasks.{task_id}.class_display.{label}", "en"), verdicts, "task", "en"),
                name_vi=_mark(texts.get(f"tasks.{task_id}.class_display.{label}", "vi"), verdicts, "task", "vi"),
            )
            for label in class_names
        ]
        scope = _mark(texts.get(f"tasks.{task_id}.scope", language), verdicts, "task", language)
    except Exception as exc:
        raise UnsupportedTaskError("This question type is not supported for the current result.") from exc

    value, calibrated = model_confidence(inference_result)
    meaning_key = "model_confidence_meaning.calibrated" if calibrated else "model_confidence_meaning.uncalibrated"
    encoder_ids = inference_result.get("encoder_ids")
    if encoder_ids is None:
        single = inference_result.get("encoder_id")
        encoder_ids = [single] if single else []
    encoder_note_key = (
        "encoder_note_imagenet"
        if encoder_ids and all(str(e).endswith("_imagenet") for e in encoder_ids)
        else "encoder_note_generic"
    )
    model_output = ModelOutputBlock(
        cite_id="M1",
        predicted_label=_mark(predicted, verdicts, "model_output", language),
        model_confidence=round(float(value), 2),
        model_confidence_meaning=_mark(texts.get(meaning_key, language), verdicts, "model_output", language),
        calibrated=bool(calibrated),
        model_provenance=str(inference_result.get("model_provenance") or ""),
        honesty_level=honesty_level,  # type: ignore[arg-type]
        encoder_note=_mark(texts.get(encoder_note_key, language), verdicts, "model_output", language),
        heatmap_note=_mark(texts.get("heatmap_note", language), verdicts, "model_output", language),
    )

    evidence: list[EvidenceItem] = []
    remap: dict[tuple[str, str], str] = {}
    fact_pool: list[tuple[str, PackKgFactIn]] = []
    for pack in packs:
        if pack.input is not None:
            for fact in pack.kg.facts:
                fact_pool.append((pack.input.intent, fact))
    for position, (pack, item, _) in enumerate(accepted):
        cite_id = f"E{position + 1}"
        remap[(_intent_of(pack), item.key)] = cite_id
        meta = item.metadata
        assert meta is not None
        if meta.publisher is None or meta.language is None:
            try:
                resolved_publisher: str | None = attribution.get(meta.source_id).publisher
                resolved_language: str | None = attribution.get(meta.source_id).language
            except KeyError as exc:
                raise GroundingError("The available evidence is not enough to answer safely.") from exc
        else:
            resolved_publisher, resolved_language = None, None
        publisher = meta.publisher or resolved_publisher
        item_language = meta.language or resolved_language
        if publisher is None or item_language not in ("en", "vi"):
            raise GroundingError("The available evidence is not enough to answer safely.")
        try:
            year = int(meta.publication_year) if meta.publication_year is not None else 2024
        except (TypeError, ValueError) as exc:
            raise GroundingError("The available evidence is not enough to answer safely.") from exc
        evidence.append(
            EvidenceItem(
                cite_id=cite_id,
                text=_mark(item.text, verdicts, "evidence", language),
                source=EvidenceSource(
                    source_id=_mark(meta.source_id, verdicts, "evidence", language),
                    title=_mark(meta.title or meta.source_id, verdicts, "evidence", language),
                    publisher=_mark(publisher, verdicts, "evidence", language),
                    publication_year=year,
                    section=_mark(meta.section or "Overview", verdicts, "evidence", language),
                    guideline_context=_mark(
                        meta.guideline_context or "Synthetic test guideline", verdicts, "evidence", language
                    ),
                    doc_id=meta.doc_id,
                    language=item_language,  # type: ignore[arg-type]
                ),
            )
        )

    kg_facts: list[KGFact] = []
    for intent, fact in fact_pool:
        kept_evidence = [remap[(intent, key)] for key in fact.evidence if (intent, key) in remap]
        if not kept_evidence:
            continue
        kg_facts.append(
            KGFact(
                subject=_mark(fact.subject or "unknown", verdicts, "kg", language),
                relation=_mark(fact.relation or "related_to", verdicts, "kg", language),
                object=_mark(fact.object or "unknown", verdicts, "kg", language),
                qualifier=_mark(fact.qualifier, verdicts, "kg", language) if fact.qualifier else None,
                evidence=kept_evidence,
            )
        )

    question_block: QuestionBlock | None = None
    if kind == "followup":
        if question is None:
            raise GenerationConfigError("A follow-up needs exactly one of question or sanitized.")
        question_block = QuestionBlock(
            text=_mark(question.text, verdicts, "question", language),
            category=route.category if route is not None else "general_education",
        )

    return GroundedInput(
        schema_version="grounded_input/1",
        request_kind=kind,  # type: ignore[arg-type]
        output_language=language,  # type: ignore[arg-type]
        task=TaskBlock(task_id=task_id, class_list=class_list, scope=scope),
        model_output=model_output,
        evidence=evidence,
        kg_facts=kg_facts,
        question=question_block,
        glossary_version=_mark(glossary.version, verdicts, "glossary", language),
    )
