"""Deterministic sectioned chunking and the chunk-payload builder (KB-04, D-26, D-29).

The ``sectioned`` 1.0.0 chunker packs runs of consecutive non-heading blocks
that share one ``section_path`` (rule 1); heading blocks are never packed.
:func:`chunk_document` returns ordered :class:`ChunkSpan` values whose text is
always ``doc.full_text[char_start:char_end]``; :func:`build_payloads` turns
them into self-verifying :class:`~wsi_ai.knowledge.payload.ChunkPayload`
values with the paper's metadata fields, citation and embed-text hash.

Token estimates are exact: ``ceil(words x factor)`` is computed with
:class:`fractions.Fraction` on the decimal spelling, so no float error can
flip a boundary (20 EN words give 27, never 28).

stdlib, pydantic and the Phase 11 foundation only.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime
from fractions import Fraction

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from wsi_ai.knowledge.canonical import canonical_json_bytes, sha256_hex
from wsi_ai.knowledge.ids import compute_chunk_id
from wsi_ai.knowledge.normalizers.model import BLOCK_SEPARATOR, NormalizedDoc
from wsi_ai.knowledge.payload import (
    TOPICS,
    ChunkFlags,
    ChunkPayload,
    Citation,
    PayloadLicence,
)
from wsi_ai.knowledge.registry import (
    RegistryFile,
    SnapshotEntry,
    is_fixture_source,
    render_citation,
)

#: Chunker identity (D-26).
CHUNKER_ID = "sectioned"
#: Chunker version (D-26); stored on every payload.
CHUNKER_VERSION = "1.0.0"

#: Sentence-boundary guard: terminal punctuation after one of these never ends
#: a sentence (D-26 rule 4).  Checked case-sensitively on the token before the
#: punctuation; decimals (digit ``.`` digit) never end a sentence either.
ABBREVIATIONS: tuple[str, ...] = (
    "e.g.",
    "i.e.",
    "et al.",
    "Fig.",
    "vs.",
    "No.",
    "approx.",
    "Dr.",
    "St.",
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ChunkerConfig(_Model):
    """The fingerprinted ``sectioned`` configuration (D-26)."""

    target: int = Field(default=320, gt=0)
    max: int = Field(default=420, gt=0)
    min: int = Field(default=120, gt=0)
    overlap_max_tokens: int = Field(default=80, ge=0)
    overlap_max_frac: float = Field(default=0.2, gt=0, le=1)
    overlap_max_sentences: int = Field(default=2, ge=1)
    table_max_rows: int = Field(default=12, ge=1)
    token_factors: dict[str, float] = Field(default={"en": 1.35, "vi": 1.6})

    @model_validator(mode="after")
    def _check_order(self) -> ChunkerConfig:
        if not self.min <= self.target <= self.max:
            raise ValueError("config requires min <= target <= max")
        for language, factor in self.token_factors.items():
            if not language or not factor > 0:
                raise ValueError("token_factors needs a language and a positive factor")
        return self

    def config_fingerprint(self) -> str:
        """sha256 over the canonical JSON of this config (reuse key input)."""
        return sha256_hex(canonical_json_bytes(self.model_dump(mode="json")))


class ChunkSpan(_Model):
    """One chunk's span and packing metadata; text is ``full_text[start:end]``."""

    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    section_path: list[str] = Field(min_length=1)
    merged_sections: list[str] = Field(default_factory=list)
    block_types: list[str] = Field(min_length=1)
    topic: str = Field(min_length=1)
    applicable_labels: list[str] = Field(min_length=1)
    undersized: StrictBool = False
    hard_split: StrictBool = False

    @model_validator(mode="after")
    def _check_span(self) -> ChunkSpan:
        if not self.char_start < self.char_end:
            raise ValueError("char_start must be below char_end")
        return self


def estimate_tokens(
    text: str, language: str, config: ChunkerConfig | None = None
) -> int:
    """``ceil(words x factor)`` computed exactly (D-26).

    The factor is read off its decimal spelling through
    :class:`fractions.Fraction`, so 20 EN words estimate 27, never 28 from
    float error.  An empty text estimates 0.
    """
    cfg = config if config is not None else ChunkerConfig()
    try:
        factor = cfg.token_factors[language]
    except KeyError:
        raise ValueError("language outside the chunker token_factors") from None
    words = len(text.split())
    if words == 0:
        return 0
    return math.ceil(words * Fraction(str(factor)))


def _run_text(doc: NormalizedDoc, start: int, end: int) -> str:
    return doc.full_text[doc.blocks[start].char_start : doc.blocks[end - 1].char_end]


def _span_kwargs(
    doc: NormalizedDoc,
    start: int,
    end: int,
    *,
    config: ChunkerConfig,
    hard_split: bool = False,
) -> dict:
    """Shared :class:`ChunkSpan` fields for blocks ``[start, end)`` (one run)."""
    first = doc.blocks[start]
    block_types: list[str] = []
    for block in doc.blocks[start:end]:
        if block.block_type not in block_types:
            block_types.append(block.block_type)
    labels: set[str] = set()
    for block in doc.blocks[start:end]:
        labels.update(block.applicable_labels)
    text = _run_text(doc, start, end)
    return {
        "char_start": first.char_start,
        "char_end": doc.blocks[end - 1].char_end,
        "section_path": list(first.section_path),
        "merged_sections": [],
        "block_types": block_types,
        "topic": first.topic,
        "applicable_labels": sorted(labels),
        "undersized": estimate_tokens(text, doc.language, config) < config.min,
        "hard_split": hard_split,
    }


def chunk_document(doc: NormalizedDoc, *, config: ChunkerConfig | None = None) -> list[ChunkSpan]:
    """Pack *doc* into ordered chunk spans (D-26 rules 1-7).

    Task 1 implements rule 1 (section runs) and the ``<= max`` case: a run
    that fits is one chunk.  An over-long run is split one chunk per block;
    Tasks 2-3 refine that fallback into rules 2-7 (packing, sentence splits,
    tail merge, overlap, short-sibling merge).
    """
    cfg = config if config is not None else ChunkerConfig()
    spans: list[ChunkSpan] = []
    index = 0
    while index < len(doc.blocks):
        if doc.blocks[index].block_type == "heading":
            index += 1
            continue
        path = doc.blocks[index].section_path
        end = index + 1
        while (
            end < len(doc.blocks)
            and doc.blocks[end].block_type != "heading"
            and doc.blocks[end].section_path == path
        ):
            end += 1
        if estimate_tokens(_run_text(doc, index, end), doc.language, cfg) <= cfg.max:
            spans.append(ChunkSpan(**_span_kwargs(doc, index, end, config=cfg)))
        else:
            for single in range(index, end):
                spans.append(ChunkSpan(**_span_kwargs(doc, single, single + 1, config=cfg)))
        index = end
    return spans


def _require_snapshot_text(snapshot: SnapshotEntry, name: str) -> str:
    value = getattr(snapshot, name)
    if value is None or (isinstance(value, str) and not value):
        raise ValueError(f"snapshot {name} is required for chunk payloads")
    return value


def _parse_retrieved_at(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("snapshot retrieved_at is not a UTC timestamp") from None


def build_payloads(
    doc: NormalizedDoc,
    spans: Sequence[ChunkSpan],
    *,
    snapshot: SnapshotEntry,
    registry_file: RegistryFile,
    document_template: str,
) -> list[ChunkPayload]:
    """Build the ordered chunk payloads for *spans* (D-27, D-28, D-29).

    ``guideline_context`` is ``"{registry guideline_context} — \
{section_path[0]}"``; ``locator`` is ``" > ".join(section_path)`` plus
``" > " + "; ".join(merged_sections)`` when the chunk was merged;
``citation.text`` renders the registry template with ``url``,
``retrieved_at``, ``section = locator`` and ``source_version``; the embed
text is ``document_template.format(title, section_path=locator, text)``.
``dup_index`` counts identical ``(section_path, text)`` pairs in
chunk-ordinal order, so identical texts get stable ids across runs and
processes.
    """
    title = _require_snapshot_text(snapshot, "title")
    publisher = _require_snapshot_text(snapshot, "publisher")
    publication_year = snapshot.publication_year
    if publication_year is None:
        raise ValueError("snapshot publication_year is required for chunk payloads")
    guideline_context = _require_snapshot_text(snapshot, "guideline_context")
    source_version = _require_snapshot_text(snapshot, "source_version")
    source_sha256 = _require_snapshot_text(snapshot, "source_sha256")
    retrieved_at = _require_snapshot_text(snapshot, "retrieved_at")
    retrieved_dt = _parse_retrieved_at(retrieved_at)
    language = _require_snapshot_text(snapshot, "language")
    jurisdiction = _require_snapshot_text(snapshot, "jurisdiction")
    audience = _require_snapshot_text(snapshot, "audience")
    evidence_type = _require_snapshot_text(snapshot, "evidence_type")
    if snapshot.attribution is None or snapshot.attribution.citation is None:
        raise ValueError("snapshot attribution.citation is required for chunk payloads")
    template = snapshot.attribution.citation
    labels = set(registry_file.labels)
    default_config = ChunkerConfig()

    seen: dict[tuple[tuple[str, ...], str], int] = {}
    payloads: list[ChunkPayload] = []
    for ordinal, span in enumerate(spans):
        if span.topic not in TOPICS:
            raise ValueError("span topic outside TOPICS")
        if not set(span.applicable_labels) <= labels:
            raise ValueError("span applicable_labels outside registry labels")
        text = doc.full_text[span.char_start : span.char_end]
        if not text:
            raise ValueError("chunk span text is empty")
        locator = " > ".join(span.section_path)
        if span.merged_sections:
            locator += " > " + "; ".join(span.merged_sections)
        section = (
            "; ".join(span.merged_sections)
            if span.merged_sections
            else span.section_path[-1]
        )
        key = (tuple(span.section_path), text)
        dup_index = seen.get(key, 0) + 1
        seen[key] = dup_index
        try:
            embed_text = document_template.format(
                title=title, section_path=locator, text=text
            )
        except (KeyError, IndexError, ValueError) as exc:
            raise ValueError(
                "document template must use only {title}, {section_path} and {text}"
            ) from exc
        permissions = snapshot.licence.permissions
        if snapshot.display_allowed is not None:
            display_allowed = snapshot.display_allowed
        elif permissions is not None:
            display_allowed = bool(permissions.display_excerpt)
        else:
            display_allowed = False
        if permissions is not None:
            display_translation = bool(permissions.display_translation)
        else:
            display_translation = False
        if snapshot.attribution.credit_line:
            attribution = snapshot.attribution.credit_line
        else:
            attribution = snapshot.licence.id
        payloads.append(
            ChunkPayload(
                chunk_id=compute_chunk_id(
                    snapshot.source_id, span.section_path, text, dup_index
                ),
                chunk_ordinal=ordinal,
                doc_id=doc.doc_id,
                source_id=snapshot.source_id,
                source_version=source_version,
                source_sha256=source_sha256,
                publication_year=publication_year,
                section=section,
                guideline_context=f"{guideline_context} — {span.section_path[0]}",
                citation=Citation(
                    text=render_citation(
                        template,
                        url=snapshot.url,
                        retrieved_at=retrieved_dt,
                        section=locator,
                        source_version=source_version,
                    ),
                    locator=locator,
                ),
                title=title,
                publisher=publisher,
                url=snapshot.url,
                section_path=list(span.section_path),
                merged_sections=list(span.merged_sections),
                licence=PayloadLicence(
                    id=snapshot.licence.id,
                    display_allowed=display_allowed,
                    display_translation=display_translation,
                    attribution=attribution,
                ),
                retrieved_at=retrieved_at,
                language=language,
                jurisdiction=jurisdiction,
                audience=audience,
                evidence_type=evidence_type,
                classification_edition=snapshot.classification_edition,
                topic=span.topic,
                applicable_labels=list(span.applicable_labels),
                block_types=list(span.block_types),
                text=text,
                text_sha256=sha256_hex(text.encode("utf-8")),
                embed_text_sha256=sha256_hex(embed_text.encode("utf-8")),
                char_start=span.char_start,
                char_end=span.char_end,
                token_count_est=estimate_tokens(text, doc.language, default_config),
                token_count_embedder=None,
                chunker_version=CHUNKER_VERSION,
                normalizer_version=doc.normalizer_version,
                flags=ChunkFlags(
                    synthetic=is_fixture_source(snapshot.source_id, snapshot.flags),
                    contains_dosage=False,
                    first_party=(evidence_type == "project_statement"),
                    undersized=span.undersized,
                ),
                dup_index=dup_index,
            )
        )
    return payloads
