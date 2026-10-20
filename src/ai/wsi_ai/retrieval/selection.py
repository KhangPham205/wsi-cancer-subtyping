"""Dedup plus facet-first budget selection (D-27, D-28, D-30 part).

Dedup runs in fused order after provenance: a same-source span overlap of
at least ``dedup_span_overlap`` of the shorter span, or a vector cosine of
at least ``dedup_cosine``, drops the later chunk.  Then the facet-first two
passes run under the item, estimated-token and per-source caps: pass 1 walks
the lists in plan order (facets, confidence, question, anchor, kg) taking
each list's best surviving unselected chunk; pass 2 fills the remaining
slots in fused order.  A chunk that does not fit is skipped with a budget
reason, never truncated.

Keys ``E1..Ek`` follow selection order; each item records ``selected_by``
(``facet_first`` / ``score_fill``) and its ``facet_id`` (the selecting list,
with ``kg`` mapped to the chunk's best vector facet, or ``None`` when the
chunk has no vector route).

An empty selection is terminal: ``empty_reason`` is ``"no_candidates"``
when nothing fused and ``"all_dropped"`` otherwise (D-30).  There is no
relaxed retry and no second pass — 12-07 maps the reason straight to
``insufficient_evidence``.

Stdlib only.  Pure: no I/O, no randomness.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any
from collections.abc import Mapping, Sequence

from wsi_ai.retrieval.fusion import KG_LIST_ID, Dropped

__all__ = [
    "STAGE_BUDGET",
    "STAGE_DEDUP",
    "SelectedItem",
    "SelectionResult",
    "select",
]

#: The drop stage owned by dedup (D-33).
STAGE_DEDUP = "dedup"

#: The drop stage owned by the budget (D-33).
STAGE_BUDGET = "budget"

#: ``selected_by`` value of pass-1 picks (D-28).
SELECTED_BY_FACET_FIRST = "facet_first"

#: ``selected_by`` value of pass-2 fills (D-28).
SELECTED_BY_SCORE_FILL = "score_fill"


@dataclass(frozen=True)
class SelectedItem:
    """One selected chunk: contiguous key plus its selection provenance."""

    key: str
    chunk_id: str
    fused_rank: int
    fused_score: float
    selected_by: str
    facet_id: str | None


@dataclass(frozen=True)
class SelectionResult:
    """The selection outcome: ordered items, drops and budget use (D-28)."""

    selected: tuple[SelectedItem, ...] = ()
    dropped: tuple[Dropped, ...] = ()
    used_items: int = 0
    used_tokens_est: int = 0
    empty_reason: str | None = None


def _source_of(payloads: Mapping[str, Any], chunk_id: str) -> str:
    payload = payloads.get(chunk_id)
    if isinstance(payload, Mapping):
        source = payload.get("source_id")
        return str(source) if isinstance(source, str) else ""
    return ""


def _tokens_of(payloads: Mapping[str, Any], chunk_id: str) -> int:
    payload = payloads.get(chunk_id)
    if isinstance(payload, Mapping):
        tokens = payload.get("token_count_est", 0)
        if isinstance(tokens, bool):
            return 0
        if isinstance(tokens, (int, float)):
            return max(0, int(tokens))
    return 0


def _span_of(payloads: Mapping[str, Any], chunk_id: str) -> tuple[int, int] | None:
    payload = payloads.get(chunk_id)
    if not isinstance(payload, Mapping):
        return None
    start, end = payload.get("char_start"), payload.get("char_end")
    if (
        isinstance(start, int)
        and isinstance(end, int)
        and not isinstance(start, bool)
        and not isinstance(end, bool)
        and start < end
    ):
        return (start, end)
    return None


def _span_duplicate(
    payloads: Mapping[str, Any], first: str, second: str, threshold: float
) -> bool:
    """Same source with span overlap of at least *threshold* of the shorter."""
    if not _source_of(payloads, first) or _source_of(payloads, first) != _source_of(
        payloads, second
    ):
        return False
    span_a, span_b = _span_of(payloads, first), _span_of(payloads, second)
    if span_a is None or span_b is None:
        return False
    overlap = max(0, min(span_a[1], span_b[1]) - max(span_a[0], span_b[0]))
    shorter = min(span_a[1] - span_a[0], span_b[1] - span_b[0])
    if shorter <= 0:
        return False
    return overlap / shorter >= float(threshold)


def _cosine(first: Sequence[float], second: Sequence[float]) -> float | None:
    """Cosine similarity, or ``None`` when the pair is not comparable."""
    try:
        if len(first) != len(second) or not first:
            return None
        values_a = [float(value) for value in first]
        values_b = [float(value) for value in second]
    except (TypeError, ValueError):
        return None
    norm_a = math.sqrt(math.fsum(value * value for value in values_a))
    norm_b = math.sqrt(math.fsum(value * value for value in values_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return math.fsum(a * b for a, b in zip(values_a, values_b)) / (norm_a * norm_b)


def _primary_facet(candidate: Any) -> str | None:
    """The best vector list id of a candidate, or ``None`` when kg-only."""
    best: tuple[int, str] | None = None
    for list_id, rank in dict(getattr(candidate, "ranks", {}) or {}).items():
        if list_id == KG_LIST_ID:
            continue
        key = (int(rank), str(list_id))
        if best is None or key < best:
            best = key
    return best[1] if best is not None else None


def select(
    *,
    fused: Sequence[Any],
    lists: Mapping[str, Sequence[str]],
    plan_order: Sequence[str],
    payloads: Mapping[str, Any],
    vectors: Mapping[str, Sequence[float]],
    config: Any,
) -> SelectionResult:
    """Dedup then facet-first budget selection (D-27, D-28).

    *fused* are the fused candidates in fused order (re-sorted by
    ``fused_rank`` defensively); *lists* maps list ids to chunk ids in rank
    order; *plan_order* is the pass-1 list order.  *config* carries
    ``dedup_span_overlap``, ``dedup_cosine``, ``max_items``,
    ``max_tokens_est`` and ``per_source_cap`` (the ``RetrieverConfig``
    satisfies this).
    """
    ordered = sorted(fused, key=lambda item: int(item.fused_rank))
    survivors: list[Any] = []
    dropped: list[Dropped] = []
    for candidate in ordered:
        reason: str | None = None
        for kept in survivors:
            if _span_duplicate(
                payloads, kept.chunk_id, candidate.chunk_id, float(config.dedup_span_overlap)
            ):
                reason = "duplicate_span_overlap"
                break
            vector_a = vectors.get(kept.chunk_id)
            vector_b = vectors.get(candidate.chunk_id)
            if vector_a is not None and vector_b is not None:
                cosine = _cosine(vector_a, vector_b)
                if cosine is not None and cosine >= float(config.dedup_cosine):
                    reason = "duplicate_near_vector"
                    break
        if reason is not None:
            dropped.append(
                Dropped(
                    chunk_id=candidate.chunk_id,
                    stage=STAGE_DEDUP,
                    reason=reason,
                    list_id=None,
                )
            )
            continue
        survivors.append(candidate)
    alive = {candidate.chunk_id for candidate in survivors}

    selected: list[SelectedItem] = []
    picked: set[str] = set()
    budget_dropped: set[str] = set()
    per_source: dict[str, int] = {}
    used_tokens = 0

    def refusal(chunk_id: str) -> str | None:
        if per_source.get(_source_of(payloads, chunk_id), 0) >= int(config.per_source_cap):
            return "per_source_cap"
        if len(selected) >= int(config.max_items):
            return "budget_items"
        if used_tokens + _tokens_of(payloads, chunk_id) > int(config.max_tokens_est):
            return "budget_tokens"
        return None

    def take(candidate: Any, selected_by: str, facet_id: str | None) -> None:
        nonlocal used_tokens
        source = _source_of(payloads, candidate.chunk_id)
        per_source[source] = per_source.get(source, 0) + 1
        used_tokens += _tokens_of(payloads, candidate.chunk_id)
        picked.add(candidate.chunk_id)
        selected.append(
            SelectedItem(
                key=f"E{len(selected) + 1}",
                chunk_id=candidate.chunk_id,
                fused_rank=int(candidate.fused_rank),
                fused_score=float(candidate.fused_score),
                selected_by=selected_by,
                facet_id=facet_id,
            )
        )

    by_id = {candidate.chunk_id: candidate for candidate in survivors}
    for list_id in plan_order:
        for chunk_id in lists.get(list_id, ()):
            candidate = by_id.get(str(chunk_id))
            if candidate is None or candidate.chunk_id in picked:
                continue
            # Pass 1 takes each list's best surviving unselected chunk; when
            # it does not fit, the list contributes nothing further.
            reason = refusal(candidate.chunk_id)
            if reason is not None:
                budget_dropped.add(candidate.chunk_id)
                dropped.append(
                    Dropped(
                        chunk_id=candidate.chunk_id,
                        stage=STAGE_BUDGET,
                        reason=reason,
                        list_id=None,
                    )
                )
            else:
                facet_id = list_id if list_id != KG_LIST_ID else _primary_facet(candidate)
                take(candidate, SELECTED_BY_FACET_FIRST, facet_id)
            break
    for candidate in survivors:
        if candidate.chunk_id in picked or candidate.chunk_id in budget_dropped:
            continue
        reason = refusal(candidate.chunk_id)
        if reason is not None:
            dropped.append(
                Dropped(
                    chunk_id=candidate.chunk_id,
                    stage=STAGE_BUDGET,
                    reason=reason,
                    list_id=None,
                )
            )
            continue
        take(candidate, SELECTED_BY_SCORE_FILL, _primary_facet(candidate))

    if selected:
        empty_reason = None
    elif not ordered:
        empty_reason = "no_candidates"
    else:
        empty_reason = "all_dropped"
    return SelectionResult(
        selected=tuple(selected),
        dropped=tuple(dropped),
        used_items=len(selected),
        used_tokens_est=used_tokens,
        empty_reason=empty_reason,
    )
