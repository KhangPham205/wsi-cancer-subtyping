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
import re
from collections.abc import Sequence
from datetime import datetime
from fractions import Fraction

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from wsi_ai.knowledge.canonical import canonical_json_bytes, sha256_hex
from wsi_ai.knowledge.dosage import scan_dosage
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
#: Chunker version (D-26); stored on every payload.  1.1.0 adds the rule-8
#: dosage-split invariant: no emitted chunk trips layer-2 dosage screening.
CHUNKER_VERSION = "1.1.0"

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


#: Terminal-punctuation runs that may end a sentence (D-26 rule 4).
_SENT_END_RE = re.compile(r"[.!?…]+")
#: Non-whitespace runs, used to cut hard splits at word boundaries.
_WORD_RE = re.compile(r"\S+")


def _split_sentences(text: str) -> list[tuple[int, int]]:
    """Partition *text* into exact contiguous sentence spans (D-26 rule 4).

    A boundary needs terminal punctuation followed by whitespace or the end
    of the string.  The abbreviation guard (``ABBREVIATIONS``, one- or
    two-token, case-sensitive) and the decimal guard (digit ``.`` digit) keep
    mid-sentence punctuation inside its sentence.
    """
    boundaries = [0]
    for match in _SENT_END_RE.finditer(text):
        start, end = match.span()
        if (
            match.group() == "."
            and start > 0
            and end < len(text)
            and text[start - 1].isdigit()
            and text[end].isdigit()
        ):
            continue
        tokens = text[:end].split()
        if tokens and (
            tokens[-1] in ABBREVIATIONS
            or (len(tokens) >= 2 and tokens[-2] + " " + tokens[-1] in ABBREVIATIONS)
        ):
            continue
        if end < len(text) and not text[end].isspace():
            continue
        pos = end
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos > boundaries[-1]:
            boundaries.append(pos)
    boundaries.append(len(text))
    return [
        (boundaries[i], boundaries[i + 1])
        for i in range(len(boundaries) - 1)
        if boundaries[i] < boundaries[i + 1]
    ]


def _split_oversize(
    text: str, start: int, end: int, *, language: str, config: ChunkerConfig
) -> list[tuple[int, int]]:
    """Split an over-max span at ``;`` then ``,`` then word boundaries (rule 4).

    Clause and word pieces stay contiguous and exact; every returned piece is
    non-empty.  Callers flag chunks built from these pieces ``hard_split``.
    """
    if estimate_tokens(text[start:end], language, config) <= config.max:
        return [(start, end)]
    inner = text[start:end]
    for separator in (";", ","):
        if separator not in inner:
            continue
        pieces: list[tuple[int, int]] = []
        piece_start = start
        for offset, char in enumerate(inner):
            if char == separator:
                if piece_start < start + offset + 1:
                    pieces.append((piece_start, start + offset + 1))
                piece_start = start + offset + 1
        if piece_start < end:
            pieces.append((piece_start, end))
        out: list[tuple[int, int]] = []
        for piece in pieces:
            out.extend(
                _split_oversize(text, piece[0], piece[1], language=language, config=config)
            )
        return [piece for piece in out if piece[0] < piece[1]]
    words = [(match.start() + start, match.end() + start) for match in _WORD_RE.finditer(inner)]
    out = []
    piece_start = start
    index = 0
    while index < len(words):
        last_fit: int | None = None
        while (
            index < len(words)
            and estimate_tokens(text[piece_start : words[index][1]], language, config)
            <= config.max
        ):
            last_fit = index
            index += 1
        if last_fit is None:
            # Unreachable for word-count estimates (one word is ~one token),
            # but fail closed rather than looping forever.
            last_fit = index
            index += 1
        out.append((piece_start, words[last_fit][1]))
        piece_start = words[last_fit][1]
    return out


def _pack_pieces(
    text: str,
    pieces: list[tuple[int, int, bool]],
    *,
    language: str,
    config: ChunkerConfig,
) -> list[tuple[int, int, bool]]:
    """Greedily pack atomic spans toward the target (rules 3 and 5).

    Every piece estimates within max on entry.  A piece joins the open chunk
    while the result stays within target; otherwise the chunk closes once it
    reaches min, grows while it stays within max, or — below min with no room
    left — closes undersized.  A below-min tail merges into the previous
    chunk when the result stays within max.
    """
    groups: list[list[tuple[int, int, bool]]] = []
    current: list[tuple[int, int, bool]] = []
    current_est = 0
    for start, end, hard in pieces:
        if not current:
            current = [(start, end, hard)]
            current_est = estimate_tokens(text[start:end], language, config)
            continue
        candidate = estimate_tokens(text[current[0][0] : end], language, config)
        if candidate <= config.target:
            current.append((start, end, hard))
            current_est = candidate
        elif current_est >= config.min:
            groups.append(current)
            current = [(start, end, hard)]
            current_est = estimate_tokens(text[start:end], language, config)
        elif candidate <= config.max:
            current.append((start, end, hard))
            current_est = candidate
        else:
            groups.append(current)
            current = [(start, end, hard)]
            current_est = estimate_tokens(text[start:end], language, config)
    if current:
        groups.append(current)
    if len(groups) >= 2:
        tail = groups[-1]
        tail_est = estimate_tokens(text[tail[0][0] : tail[-1][1]], language, config)
        if tail_est < config.min:
            merged_est = estimate_tokens(
                text[groups[-2][0][0] : tail[-1][1]], language, config
            )
            if merged_est <= config.max:
                groups[-2].extend(tail)
                groups.pop()
    return [
        (group[0][0], group[-1][1], any(hard for _, _, hard in group))
        for group in groups
    ]


def _make_span(
    doc: NormalizedDoc,
    start: int,
    end: int,
    *,
    config: ChunkerConfig,
    hard_split: bool = False,
    term: bool = False,
) -> ChunkSpan:
    """Build one span, deriving metadata from its covering blocks.

    Boundary whitespace is trimmed (the span stays exact: text is always
    ``full_text[start:end]``), so sentence and word pieces never leave a
    chunk starting or ending mid-gap.
    """
    full = doc.full_text
    while end > start and full[end - 1].isspace():
        end -= 1
    while start < end and full[start].isspace():
        start += 1
    first_index = next(
        index
        for index, block in enumerate(doc.blocks)
        if block.char_start <= start < block.char_end
    )
    last_index = next(
        index
        for index, block in enumerate(doc.blocks)
        if block.char_start < end <= block.char_end
    )
    covered = doc.blocks[first_index : last_index + 1]
    block_types: list[str] = []
    for block in covered:
        if block.block_type not in block_types:
            block_types.append(block.block_type)
    labels: set[str] = set()
    for block in covered:
        labels.update(block.applicable_labels)
    undersized = (
        estimate_tokens(doc.full_text[start:end], doc.language, config) < config.min
    )
    return ChunkSpan(
        char_start=start,
        char_end=end,
        section_path=list(covered[0].section_path),
        merged_sections=[],
        block_types=block_types,
        topic=covered[0].topic,
        applicable_labels=sorted(labels),
        undersized=undersized and not term,
        hard_split=hard_split,
    )


def _pack_segment(
    doc: NormalizedDoc, start: int, end: int, *, config: ChunkerConfig
) -> list[ChunkSpan]:
    """Pack blocks ``[start, end)`` (paragraphs/list items) into spans."""
    language = doc.language
    full = doc.full_text
    if estimate_tokens(_run_text(doc, start, end), language, config) <= config.max:
        first, last = doc.blocks[start], doc.blocks[end - 1]
        return [_make_span(doc, first.char_start, last.char_end, config=config)]
    pieces: list[tuple[int, int, bool]] = []
    for ordinal in range(start, end):
        block = doc.blocks[ordinal]
        for rel_start, rel_end in _split_sentences(block.text):
            span = (block.char_start + rel_start, block.char_start + rel_end)
            if estimate_tokens(full[span[0] : span[1]], language, config) > config.max:
                pieces.extend(
                    (piece_start, piece_end, True)
                    for piece_start, piece_end in _split_oversize(
                        full, span[0], span[1], language=language, config=config
                    )
                )
            else:
                pieces.append((span[0], span[1], False))
    return [
        _make_span(doc, piece_start, piece_end, config=config, hard_split=hard)
        for piece_start, piece_end, hard in _pack_pieces(
            full, pieces, language=language, config=config
        )
    ]


def _standalone_chunk(
    doc: NormalizedDoc, ordinal: int, *, config: ChunkerConfig
) -> ChunkSpan:
    """One term/table block is its own chunk (rule 2); terms skip min."""
    block = doc.blocks[ordinal]
    if estimate_tokens(block.text, doc.language, config) > config.max:
        # A table past max still never exceeds it: sentence-pack the block.
        (span,) = _pack_segment(doc, ordinal, ordinal + 1, config=config)
        return span
    return _make_span(
        doc, block.char_start, block.char_end, config=config, term=(block.block_type == "term")
    )


def _pack_run(doc: NormalizedDoc, start: int, end: int, *, config: ChunkerConfig) -> list[ChunkSpan]:
    """Pack one section run, keeping term/table blocks standalone (rule 2)."""
    out: list[ChunkSpan] = []
    segment_start = start
    index = start
    while index < end:
        if doc.blocks[index].block_type in ("term", "table"):
            if segment_start < index:
                out.extend(_pack_segment(doc, segment_start, index, config=config))
            out.append(_standalone_chunk(doc, index, config=config))
            segment_start = index + 1
        index += 1
    if segment_start < end:
        out.extend(_pack_segment(doc, segment_start, end, config=config))
    return out


def chunk_document(doc: NormalizedDoc, *, config: ChunkerConfig | None = None) -> list[ChunkSpan]:
    """Pack *doc* into ordered chunk spans (D-26 rules 1-7, plus rule 8).

    Rule 8 (11-31): after overlap and sibling merging, every span whose text
    trips :func:`~wsi_ai.knowledge.dosage.scan_dosage` is split back at block
    boundaries, so no emitted chunk carries a dose amount, a regimen schedule
    or a drug-regimen list.  Layer 2 screens every normalised block, so only
    packing, overlap or merging can create such a span.
    """
    cfg = config if config is not None else ChunkerConfig()
    run_paths: list[list[str]] = []
    run_spans: list[list[ChunkSpan]] = []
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
        run_paths.append(list(path))
        run_spans.append(_pack_run(doc, index, end, config=cfg))
        index = end
    overlapped = [
        _apply_overlap(doc, spans, config=cfg) for spans in run_spans
    ]
    merged = _merge_short_siblings(doc, run_paths, overlapped, config=cfg)
    return _split_dosage_hits(doc, merged, config=cfg)


def _split_dosage_hits(
    doc: NormalizedDoc, spans: list[ChunkSpan], *, config: ChunkerConfig
) -> list[ChunkSpan]:
    """Split merged spans whose text trips layer-2 dosage screening (rule 8).

    Layer 2 (:mod:`wsi_ai.knowledge.normalizers.run`) runs
    :func:`~wsi_ai.knowledge.dosage.scan_dosage` over every kept block, so a
    span covering one block always passes; only packing (rules 3/5), overlap
    (rule 6) or sibling merging (rule 7) can combine individually clean blocks
    into a drug-regimen list (11-31: two real-corpus merges named three
    distinct drugs each while every block named fewer).  Such a span is split
    greedily at block boundaries into the longest passing pieces: each
    emitted piece end is an exactly-verified passing prefix, cuts after a
    verified region fall on block ends, and the pieces keep the span's
    hard-split flag with re-derived metadata, so the union still covers every
    non-whitespace character exactly once.  A span whose single block trips is
    kept as is: layer 3 refuses the build fail-closed rather than dropping
    indexed text silently.
    """
    full = doc.full_text
    out: list[ChunkSpan] = []
    for span in spans:
        if scan_dosage(full[span.char_start : span.char_end]) is None:
            out.append(span)
            continue
        covered = [
            ordinal
            for ordinal, block in enumerate(doc.blocks)
            if block.char_start < span.char_end and span.char_start < block.char_end
        ]
        if len(covered) <= 1:
            out.append(span)
            continue
        piece_start = span.char_start
        piece_end = span.char_start
        for ordinal in covered[1:]:
            candidate_end = min(doc.blocks[ordinal].char_end, span.char_end)
            if scan_dosage(full[piece_start:candidate_end]) is None:
                piece_end = candidate_end
                continue
            if piece_end <= piece_start:
                # The first extension already trips: close at the head
                # block's end.  That tail is provably passing — any dose
                # or drug hit inside it would already trip its block —
                # and both bounds sit inside the block.
                piece_end = doc.blocks[covered[0]].char_end
            out.append(
                _make_span(
                    doc,
                    piece_start,
                    piece_end,
                    config=config,
                    hard_split=span.hard_split,
                )
            )
            piece_start = doc.blocks[ordinal].char_start
            piece_end = candidate_end
        out.append(
            _make_span(
                doc,
                piece_start,
                span.char_end,
                config=config,
                hard_split=span.hard_split,
            )
        )
    return out


def _apply_overlap(
    doc: NormalizedDoc, spans: list[ChunkSpan], *, config: ChunkerConfig
) -> list[ChunkSpan]:
    """Move each chunk start back over the previous chunk's tail (rule 6).

    Within one run, chunk ``k > 0`` reaches back over the last 1-2 sentences
    of chunk ``k - 1`` while the overlap stays within ``overlap_max_tokens``
    and ``overlap_max_frac`` of the previous chunk and the grown chunk stays
    within max.  Term/table standalone chunks keep their start.
    """
    if not spans:
        return spans
    out = [spans[0]]
    for previous, span in zip(spans, spans[1:]):
        if span.block_types in (["term"], ["table"]):
            out.append(span)
            continue
        previous_text = doc.full_text[previous.char_start : previous.char_end]
        previous_est = estimate_tokens(previous_text, doc.language, config)
        sentences = _split_sentences(previous_text)
        new_start = span.char_start
        for count in range(min(config.overlap_max_sentences, len(sentences)), 0, -1):
            candidate = previous.char_start + sentences[-count][0]
            if candidate >= span.char_start or not sentences:
                continue
            overlap_est = estimate_tokens(
                doc.full_text[candidate : span.char_start], doc.language, config
            )
            grown_est = estimate_tokens(
                doc.full_text[candidate : span.char_end], doc.language, config
            )
            if (
                overlap_est <= config.overlap_max_tokens
                and overlap_est <= previous_est * Fraction(str(config.overlap_max_frac))
                and grown_est <= config.max
            ):
                new_start = candidate
                break
        if new_start == span.char_start:
            out.append(span)
            continue
        grown_est = estimate_tokens(
            doc.full_text[new_start : span.char_end], doc.language, config
        )
        out.append(
            span.model_copy(
                update={
                    "char_start": new_start,
                    "undersized": grown_est < config.min,
                }
            )
        )
    return out


def _merge_short_siblings(
    doc: NormalizedDoc,
    run_paths: list[list[str]],
    run_spans: list[list[ChunkSpan]],
    *,
    config: ChunkerConfig,
) -> list[ChunkSpan]:
    """Greedily merge short single-chunk sections into next siblings (rule 7).

    A section whose only chunk is below min merges with the next sibling's
    first chunk when they share a non-root parent path, topic and labels and
    the combined span stays within max; merging repeats greedily while the
    result stays below min.  The merged chunk takes the parent path, the
    leaves joined with ``"; "`` and the intervening heading lines.  Term and
    table standalone chunks never merge (rule 2 stays unconditional).
    """
    language = doc.language
    full = doc.full_text
    absorbed_first: set[int] = set()
    out: list[ChunkSpan] = []
    index = 0
    while index < len(run_paths):
        chunks = list(run_spans[index])
        if index in absorbed_first:
            chunks = chunks[1:]
        first = chunks[0] if len(chunks) == 1 and index not in absorbed_first else None
        if (
            first is not None
            and len(run_paths[index]) >= 2
            and first.block_types not in (["term"], ["table"])
            and estimate_tokens(
                full[first.char_start : first.char_end], language, config
            )
            < config.min
        ):
            merged = _grow_merge(
                doc, run_paths, run_spans, index, absorbed_first, config=config
            )
            if merged is not None:
                out.append(merged)
                index += 1
                continue
        out.extend(chunks)
        index += 1
    return out


def _grow_merge(
    doc: NormalizedDoc,
    run_paths: list[list[str]],
    run_spans: list[list[ChunkSpan]],
    index: int,
    absorbed_first: set[int],
    *,
    config: ChunkerConfig,
) -> ChunkSpan | None:
    """Absorb following siblings' first chunks; None when nothing merges."""
    language = doc.language
    full = doc.full_text
    first = run_spans[index][0]
    parent = run_paths[index][:-1]
    topic = first.topic
    labels = list(first.applicable_labels)
    leaves = [run_paths[index][-1]]
    end = first.char_end
    hard = first.hard_split
    block_types = list(first.block_types)
    absorbed_any = False
    sibling = index + 1
    while sibling < len(run_paths):
        targets = list(run_spans[sibling])
        if sibling in absorbed_first:
            targets = targets[1:]
        if not targets:
            sibling += 1
            continue
        candidate = targets[0]
        if (
            len(run_paths[sibling]) < 2
            or run_paths[sibling][:-1] != parent
            or candidate.block_types in (["term"], ["table"])
            or candidate.topic != topic
            or list(candidate.applicable_labels) != labels
            or estimate_tokens(full[first.char_start : candidate.char_end], language, config)
            > config.max
        ):
            break
        leaves.append(run_paths[sibling][-1])
        end = candidate.char_end
        hard = hard or candidate.hard_split
        for block_type in candidate.block_types:
            if block_type not in block_types:
                block_types.append(block_type)
        absorbed_first.add(sibling)
        absorbed_any = True
        sibling += 1
        if (
            estimate_tokens(full[first.char_start : end], language, config)
            >= config.min
        ):
            break
    if not absorbed_any:
        return None
    merged_est = estimate_tokens(full[first.char_start : end], language, config)
    return ChunkSpan(
        char_start=first.char_start,
        char_end=end,
        section_path=list(parent),
        merged_sections=leaves,
        block_types=block_types,
        topic=topic,
        applicable_labels=labels,
        undersized=merged_est < config.min,
        hard_split=hard,
    )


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
