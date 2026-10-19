"""Weighted RRF fusion over per-facet vector lists plus the KG list (D-25).

One vector list exists per planned query (list id = facet id); hits below
the similarity floor never enter ranking.  The ``kg`` list (weight ``w_kg``)
joins unless the mode is ``vector_only``; ``kg_only`` uses it alone.  KG
chunks resolve through ``by_chunk_id`` — never through Qdrant — and every
fused candidate goes through the same provenance checks downstream.

Weighted RRF: ``score(c) = fsum(w_l / (rrf_k + rank_l(c)))`` over 1-based
ranks, ordered by ``(-score, chunk_id)``.  ``math.fsum`` keeps the sum
independent of list visit order.

Follow-up short-circuit (checked by 12-07 *before* expanding): when the
intent is ``follow_up``, no question hit reaches the floor and nothing is
linked, the result is ``insufficient_evidence/no_question_match`` and the
label-seeded KG list is not used.  :func:`should_short_circuit_followup`
is that predicate; :func:`build_lists` itself only assembles.

Stdlib only.  Pure: no I/O, no randomness.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any
from collections.abc import Mapping, Sequence

from wsi_ai.retrieval.canonical import round_score_6dp

__all__ = [
    "BELOW_SIMILARITY_FLOOR",
    "KG_EVIDENCE_INVALID",
    "KG_LIST_ID",
    "Dropped",
    "FusedCandidate",
    "FusionLists",
    "KgSignal",
    "RankedChunk",
    "build_kg_list",
    "build_lists",
    "build_vector_list",
    "fuse",
    "fusion_weights",
    "plan_list_order",
    "should_short_circuit_followup",
]

#: The list id of the KG evidence list (D-25).
KG_LIST_ID = "kg"

#: Drop reason for a hit below the similarity floor (stage ``floor``).
BELOW_SIMILARITY_FLOOR = "below_similarity_floor"

#: Drop reason for a KG evidence id absent from ``by_chunk_id`` (stage
#: ``floor``).  Phase 11's ``validate_compiled_kg`` guarantees this never
#: happens on a verified index; the code fails closed anyway.
KG_EVIDENCE_INVALID = "kg_evidence_invalid"


@dataclass(frozen=True)
class RankedChunk:
    """One ranked entry of one list: 1-based rank, 6-dp score, KG or vector."""

    chunk_id: str
    rank: int
    score: float
    cosine: float | None
    list_id: str


@dataclass(frozen=True)
class KgSignal:
    """One KG route behind a fused candidate (D-24 evidence record)."""

    edge_id: str
    hop: int
    seed: str
    path: tuple[str, ...] = ()


@dataclass(frozen=True)
class FusedCandidate:
    """One fused candidate: ranking only, no payloads (D-25).

    *ranks* maps every contributing list id to its 1-based rank (including
    ``"kg"``); *vector* maps vector list ids to their 6-dp cosines; *kg*
    holds the KG signals.  Provenance (12-06) and selection read payloads
    and rows through their own mappings, keyed by *chunk_id*.
    """

    chunk_id: str
    fused_rank: int
    fused_score: float
    ranks: Mapping[str, int] = field(default_factory=dict)
    vector: Mapping[str, float] = field(default_factory=dict)
    kg: tuple[KgSignal, ...] = ()


@dataclass(frozen=True)
class Dropped:
    """One dropped chunk with its stage, reason and originating list (D-33)."""

    chunk_id: str
    stage: str
    reason: str
    list_id: str | None = None


@dataclass(frozen=True)
class FusionLists:
    """The assembled fusion input: ranked lists, weights and floor drops."""

    lists: Mapping[str, tuple[RankedChunk, ...]] = field(default_factory=dict)
    weights: Mapping[str, float] = field(default_factory=dict)
    dropped: tuple[Dropped, ...] = ()
    kg_signals: Mapping[str, KgSignal] = field(default_factory=dict)


def build_vector_list(
    list_id: str,
    hits: Sequence[Any],
    *,
    similarity_floor: float,
) -> tuple[list[RankedChunk], list[Dropped]]:
    """Rank one facet's hits, dropping sub-floor hits (D-25).

    *hits* are objects with ``chunk_id`` and ``score`` (the store's
    :class:`VectorHit` satisfies this).  Cosines round to 6 dp, order by
    ``(-cosine, chunk_id)``, assign 1-based ranks, and drop hits below
    *similarity_floor* at stage ``floor``.  Duplicate chunk ids keep their
    best cosine.
    """
    best: dict[str, float] = {}
    for hit in hits:
        chunk_id = str(hit.chunk_id)
        cosine = round_score_6dp(float(hit.score))
        if chunk_id not in best or cosine > best[chunk_id]:
            best[chunk_id] = cosine
    ordered = sorted(best.items(), key=lambda item: (-item[1], item[0]))
    ranked: list[RankedChunk] = []
    dropped: list[Dropped] = []
    for position, (chunk_id, cosine) in enumerate(ordered, start=1):
        if cosine < float(similarity_floor):
            dropped.append(
                Dropped(
                    chunk_id=chunk_id,
                    stage="floor",
                    reason=BELOW_SIMILARITY_FLOOR,
                    list_id=list_id,
                )
            )
            continue
        ranked.append(
            RankedChunk(
                chunk_id=chunk_id,
                rank=position,
                score=cosine,
                cosine=cosine,
                list_id=list_id,
            )
        )
    return ranked, dropped


def build_kg_list(
    evidence: Sequence[Any],
    by_chunk_id: Mapping[str, int],
    *,
    list_id: str = KG_LIST_ID,
) -> tuple[list[RankedChunk], list[Dropped]]:
    """Rank the KG evidence through ``by_chunk_id`` (D-25).

    *evidence* are objects with ``chunk_id`` (the expansion's
    :class:`KgEvidence` satisfies this) in traversal order; rank is the
    1-based position.  Ids absent from *by_chunk_id* are dropped at stage
    ``floor`` with ``kg_evidence_invalid``.
    """
    ranked: list[RankedChunk] = []
    dropped: list[Dropped] = []
    position = 0
    for item in evidence:
        chunk_id = str(item.chunk_id)
        if chunk_id not in by_chunk_id:
            dropped.append(
                Dropped(
                    chunk_id=chunk_id,
                    stage="floor",
                    reason=KG_EVIDENCE_INVALID,
                    list_id=list_id,
                )
            )
            continue
        position += 1
        ranked.append(
            RankedChunk(
                chunk_id=chunk_id,
                rank=position,
                score=0.0,
                cosine=None,
                list_id=list_id,
            )
        )
    return ranked, dropped


def fuse(
    lists: Mapping[str, Sequence[RankedChunk]],
    weights: Mapping[str, float],
    *,
    rrf_k: int,
    kg_signals: Mapping[str, KgSignal] | None = None,
) -> list[FusedCandidate]:
    """Weighted RRF over the ranked lists (D-25).

    ``score(c) = fsum(w_l / (rrf_k + rank_l(c)))`` with 1-based ranks;
    fused order is ``(-score, chunk_id)`` with 1-based fused ranks.  Every
    list needs a weight; a missing one raises ``ValueError`` (fail-closed:
    a silently unweighted list would corrupt the order).  Vector cosines
    ride along per list; *kg_signals* (chunk id to its first KG record, as
    :func:`build_lists` returns) attaches the KG route of chunks ranked
    through the ``kg`` list.
    """
    missing = sorted(set(lists) - set(weights))
    if missing:
        raise ValueError(f"fusion lists without weights: {missing}.")
    signals = dict(kg_signals or {})
    ranks: dict[str, dict[str, int]] = {}
    cosines: dict[str, dict[str, float]] = {}
    for list_id, entries in lists.items():
        for entry in entries:
            ranks.setdefault(entry.chunk_id, {})[list_id] = int(entry.rank)
            if list_id != KG_LIST_ID and entry.cosine is not None:
                cosines.setdefault(entry.chunk_id, {})[list_id] = float(entry.cosine)
    scored: list[tuple[str, float]] = []
    for chunk_id, per_list in ranks.items():
        total = math.fsum(
            float(weights[list_id]) / (int(rrf_k) + rank) for list_id, rank in per_list.items()
        )
        scored.append((chunk_id, round_score_6dp(total)))
    scored.sort(key=lambda item: (-item[1], item[0]))
    fused: list[FusedCandidate] = []
    for position, (chunk_id, score) in enumerate(scored, start=1):
        kg: tuple[KgSignal, ...] = ()
        if KG_LIST_ID in ranks[chunk_id] and chunk_id in signals:
            kg = (signals[chunk_id],)
        fused.append(
            FusedCandidate(
                chunk_id=chunk_id,
                fused_rank=position,
                fused_score=score,
                ranks=dict(ranks[chunk_id]),
                vector=dict(cosines.get(chunk_id, {})),
                kg=kg,
            )
        )
    return fused


def should_short_circuit_followup(
    *,
    intent: str,
    linked_entities: Sequence[Any],
    question_kept: int,
) -> bool:
    """The D-25 follow-up short-circuit predicate.

    True exactly when the intent is ``follow_up``, no question hit reached
    the floor (``question_kept == 0``) and nothing is linked.  The caller
    (12-07) checks this *before* expanding, so the label-seeded KG list is
    never built; the result is ``insufficient_evidence/no_question_match``.
    """
    return intent == "follow_up" and int(question_kept) == 0 and len(linked_entities) == 0


def fusion_weights(plan: Any, config: Any) -> dict[str, float]:
    """``{list_id: weight}``: each planned query keeps its weight (D-25)."""
    weights = {str(query.facet_id): float(query.weight) for query in plan.queries}
    weights[KG_LIST_ID] = float(config.w_kg)
    return weights


def plan_list_order(plan: Any, *, with_kg: bool = True) -> list[str]:
    """Pass-1 list order: plan query order, then the ``kg`` list (D-28)."""
    order = [str(query.facet_id) for query in plan.queries]
    if with_kg:
        order.append(KG_LIST_ID)
    return order


def build_lists(
    *,
    plan: Any,
    vector_hits: Mapping[str, Sequence[Any]],
    expansion_chunks: Sequence[Any] = (),
    by_chunk_id: Mapping[str, int],
    config: Any,
) -> FusionLists:
    """Assemble the fusion input for one plan, honouring the mode (D-25).

    Vector lists come from *vector_hits* (facet id to hits); unknown facet
    ids raise ``ValueError``.  The ``kg`` list joins unless the mode is
    ``vector_only``; ``kg_only`` uses it alone (no vector list is built).
    """
    mode = str(config.mode)
    known_facets = {str(query.facet_id) for query in plan.queries}
    unknown = sorted(set(vector_hits) - known_facets)
    if unknown:
        raise ValueError(f"vector hits for unknown facets: {unknown}.")
    lists: dict[str, tuple[RankedChunk, ...]] = {}
    dropped: list[Dropped] = []
    kg_signals: dict[str, KgSignal] = {}
    if mode != "kg_only":
        for query in plan.queries:
            facet_id = str(query.facet_id)
            ranked, missed = build_vector_list(
                facet_id,
                vector_hits.get(facet_id, ()),
                similarity_floor=float(config.similarity_floor),
            )
            lists[facet_id] = tuple(ranked)
            dropped.extend(missed)
    if mode != "vector_only":
        ranked, missed = build_kg_list(expansion_chunks, by_chunk_id)
        lists[KG_LIST_ID] = tuple(ranked)
        dropped.extend(missed)
        for item in expansion_chunks:
            chunk_id = str(item.chunk_id)
            if chunk_id in by_chunk_id and chunk_id not in kg_signals:
                kg_signals[chunk_id] = KgSignal(
                    edge_id=str(item.edge_id),
                    hop=int(item.hop),
                    seed=str(item.seed),
                    path=tuple(item.path),
                )
    return FusionLists(
        lists=lists,
        weights=fusion_weights(plan, config),
        dropped=tuple(dropped),
        kg_signals=kg_signals,
    )
