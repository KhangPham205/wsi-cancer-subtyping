"""Deterministic span relevance and the gold-set entry point of Phase 17 (D-12, D-13; 17-06).

Torch-free: only the standard library and Phase 12's ``wsi_ai.evaluation.gold``.

* **Span relevance (D-13).** A chunk is relevant to a nugget's evidence span iff it has the same ``source_id`` and
  ``source_version`` and the overlap of ``[char_start, char_end)`` with ``[start, end)`` is at least
  ``min(30 characters, 50 % of the span)``. Offsets are the Phase 11 payload's ``char_start`` / ``char_end``, so the
  rule never touches a chunk id and survives re-chunking. The rule is evaluated in integer arithmetic only:
  ``overlap >= 30 or 2 * overlap >= (end - start)``. Touching intervals (overlap 0) are never relevant.
* **One gold loader (D-12).** :func:`load_gold_for_eval` wraps ``wsi_ai.evaluation.gold.load_gold_set`` and
  ``validate_gold_set(gold_set, normalized_dir=...)``. Phase 17 has no loader, model or schema of its own: it consumes
  Phase 12's :class:`~wsi_ai.evaluation.gold.GoldItem` view unchanged. A span problem raises
  :class:`GoldSpanStaleError` (``error_code == "gold_span_stale"``), because the frozen corpus must match the gold
  spans for the whole test run.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.gold import GoldError, GoldItem, GoldSet, load_gold_set, validate_gold_set

__all__ = [
    "MIN_OVERLAP_CHARS",
    "ChunkSpan",
    "EvidenceSpan",
    "GoldSpanStaleError",
    "chunk_spans_from_payloads",
    "load_gold_for_eval",
    "nugget_relevant_chunks",
    "overlap_chars",
    "span_relevant",
]

#: D-13: an overlap of this many characters is always enough.
MIN_OVERLAP_CHARS = 30

#: Prefix Phase 12's validator puts on every span problem it reports.
_SPAN_PROBLEM_PREFIX = "spans:"


class GoldSpanStaleError(ValueError):
    """The gold spans no longer match the frozen normalised corpus (D-12; CORPUS section 6.2)."""

    __test__ = False
    error_code = "gold_span_stale"

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__("gold_span_stale: " + "; ".join(self.problems))


@dataclass(frozen=True)
class ChunkSpan:
    """The offset view of one Phase 11 chunk payload (``[char_start, char_end)`` in the normalised source text)."""

    chunk_id: str
    source_id: str
    source_version: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class EvidenceSpan:
    """The offset view of one gold nugget evidence span (``[start, end)`` in the normalised source text)."""

    source_id: str
    source_version: str
    start: int
    end: int


def overlap_chars(char_start: int, char_end: int, start: int, end: int) -> int:
    """Number of characters shared by ``[char_start, char_end)`` and ``[start, end)`` (never negative)."""
    return max(0, min(char_end, end) - max(char_start, start))


def span_relevant(chunk: ChunkSpan, evidence: EvidenceSpan) -> bool:
    """D-13: same source and version, and ``overlap >= 30`` or ``2 * overlap >= len(evidence span)``."""
    if chunk.source_id != evidence.source_id or chunk.source_version != evidence.source_version:
        return False
    overlap = overlap_chars(chunk.char_start, chunk.char_end, evidence.start, evidence.end)
    if overlap <= 0:
        return False
    return overlap >= MIN_OVERLAP_CHARS or 2 * overlap >= (evidence.end - evidence.start)


def nugget_relevant_chunks(item: GoldItem, chunks: Iterable[ChunkSpan]) -> dict[str, frozenset[str]]:
    """``{nid: chunk ids}`` for every nugget of *item*; a nugget no chunk reaches maps to an empty set.

    A chunk is relevant to a nugget when it is span-relevant to any of the nugget's evidence spans.
    """
    pool = tuple(chunks)
    result: dict[str, frozenset[str]] = {}
    for nugget in item.nuggets:
        spans = tuple(EvidenceSpan(s.source_id, s.source_version, s.start, s.end) for s in nugget.evidence)
        result[nugget.nid] = frozenset(
            chunk.chunk_id for chunk in pool if any(span_relevant(chunk, span) for span in spans)
        )
    return result


def chunk_spans_from_payloads(rows: Iterable[Mapping[str, Any]]) -> tuple[ChunkSpan, ...]:
    """Read Phase 11 chunk payload dicts (``chunk_id``, ``source_id``, ``source_version``, ``char_start``, ``char_end``)."""
    spans: list[ChunkSpan] = []
    for row in rows:
        try:
            spans.append(
                ChunkSpan(
                    chunk_id=str(row["chunk_id"]),
                    source_id=str(row["source_id"]),
                    source_version=str(row["source_version"]),
                    char_start=int(row["char_start"]),
                    char_end=int(row["char_end"]),
                )
            )
        except KeyError as exc:
            raise ValueError(f"chunk payload lacks field {exc.args[0]!r}") from None
    return tuple(spans)


def load_gold_for_eval(gold_dir: Path | str, *, normalized_dir: Path | str) -> GoldSet:
    """Load a gold directory through Phase 12 and re-verify its spans against the normalised corpus (D-12).

    Span problems raise :class:`GoldSpanStaleError`; any other validator problem raises Phase 12's
    :class:`~wsi_ai.evaluation.gold.GoldError` unchanged.
    """
    gold_set = load_gold_set(gold_dir)
    problems = validate_gold_set(gold_set, normalized_dir=normalized_dir)
    span_problems = [p for p in problems if p.startswith(_SPAN_PROBLEM_PREFIX)]
    if span_problems:
        raise GoldSpanStaleError(span_problems)
    if problems:
        raise GoldError(problems)
    return gold_set
