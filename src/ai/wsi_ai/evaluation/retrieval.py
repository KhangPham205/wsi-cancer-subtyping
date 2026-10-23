"""Retrieval metrics for R1/R2/R3 and B0 (Phase 17; D-18, D-19; 17-06).

Torch-free and index-free: the functions take plain ids and grades, never a retriever or a vector store.

* **What is scored (D-18).** Ranked metrics (:func:`recall_at_k`, :func:`mrr_at_k`, :func:`ndcg_at_k`,
  :func:`judged_at_k`) read ``ranked_ids``, the top 10 of ``RetrievalTrace.post_provenance`` (after provenance and
  dedup, before the budget), in rank order. :func:`nugget_coverage` reads ``RetrievalTrace.selected``, which is what
  the LLM sees. ``grades`` is ``{chunk_id: 0 | 1 | 2}`` for the *group* (relevance belongs to the information need,
  D-14); a ranked chunk without a grade is unjudged and scores grade 0, and :func:`judged_at_k` reports how many.
* **Honest values (D-19).** Every function returns ``(value | None, reason | None)``, the convention of
  ``metrics.py``. Floats are never rounded here. A group with no judged grade-2 chunk gives
  ``(None, "no_relevant_judged")`` and is excluded downstream, where the exclusions are counted.
* **R2 ties.** :func:`kg_only_ties` flags the ranks of equal-score neighbours; ties are reported, never silently
  ordered.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from math import log2
from typing import Any

__all__ = [
    "NO_RELEVANT_JUDGED",
    "judged_at_k",
    "kg_only_ties",
    "mrr_at_k",
    "ndcg_at_k",
    "nugget_coverage",
    "recall_at_k",
]

#: Reason for a metric whose group has no judged grade-2 chunk (D-19).
NO_RELEVANT_JUDGED = "no_relevant_judged"
#: Reason for a group with no required nugget (nothing to cover).
NO_REQUIRED_NUGGETS = "no_required_nuggets"
#: Reason for a ranking with nothing in it.
EMPTY_RANKING = "empty_ranking"

#: The qrels grade of a fully relevant chunk (grades are 0..2, as in Phase 12's ``QrelRow``).
_GRADE_RELEVANT = 2


def _check_k(k: int) -> None:
    if k < 1:
        raise ValueError(f"k must be at least 1, got {k}")


def _judged_relevant(grades: Mapping[str, int]) -> int:
    return sum(1 for grade in grades.values() if grade == _GRADE_RELEVANT)


def recall_at_k(ranked_ids: Sequence[str], grades: Mapping[str, int], k: int) -> tuple[float | None, str | None]:
    """Grade-2 chunks in the top *k* / grade-2 chunks judged for the group (D-19)."""
    _check_k(k)
    relevant_total = _judged_relevant(grades)
    if relevant_total == 0:
        return None, NO_RELEVANT_JUDGED
    top = set(ranked_ids[:k])
    hits = sum(1 for chunk_id in top if grades.get(chunk_id) == _GRADE_RELEVANT)
    return hits / relevant_total, None


def mrr_at_k(ranked_ids: Sequence[str], grades: Mapping[str, int], k: int = 10) -> tuple[float | None, str | None]:
    """``1 / rank`` of the first grade-2 chunk in the top *k*, else 0.0 (D-19)."""
    _check_k(k)
    if _judged_relevant(grades) == 0:
        return None, NO_RELEVANT_JUDGED
    for rank, chunk_id in enumerate(ranked_ids[:k], start=1):
        if grades.get(chunk_id) == _GRADE_RELEVANT:
            return 1.0 / rank, None
    return 0.0, None


def _dcg(gains: Sequence[int]) -> float:
    """``sum((2**g - 1) / log2(rank + 1))`` over *gains* in rank order."""
    return sum((2**grade - 1) / log2(rank + 1) for rank, grade in enumerate(gains, start=1))


def ndcg_at_k(ranked_ids: Sequence[str], grades: Mapping[str, int], k: int) -> tuple[float | None, str | None]:
    """nDCG@k with gain ``2**g - 1`` and discount ``log2(rank + 1)`` (D-19).

    The ideal ranking sorts every judged chunk of the group, not only the retrieved ones; unjudged ranked chunks
    score grade 0.
    """
    _check_k(k)
    if _judged_relevant(grades) == 0:
        return None, NO_RELEVANT_JUDGED
    actual = _dcg([grades.get(chunk_id, 0) for chunk_id in ranked_ids[:k]])
    ideal = _dcg(sorted(grades.values(), reverse=True)[:k])
    return actual / ideal, None


def judged_at_k(
    ranked_ids: Sequence[str], judged_ids: Collection[str], k: int = 10
) -> tuple[float | None, str | None]:
    """Share of the top *k* ranked chunks that carry a judgement (D-19).

    A short ranking is divided by what was returned, not by *k*. The number of unjudged chunks (scored as grade 0)
    is ``len(top k) * (1 - value)``. An empty ranking gives ``(None, "empty_ranking")``.
    """
    _check_k(k)
    top = list(ranked_ids[:k])
    if not top:
        return None, EMPTY_RANKING
    judged = frozenset(judged_ids)
    return sum(1 for chunk_id in top if chunk_id in judged) / len(top), None


def nugget_coverage(
    selected_chunk_ids: Sequence[str],
    item: Any,
    relevant_by_nugget: Mapping[str, Collection[str]],
) -> tuple[float | None, str | None]:
    """Nuggets with at least one span-relevant chunk among the selected chunks / required nuggets (D-19).

    Counts nuggets, not chunks: two relevant chunks of one nugget cover it once. *item* is a Phase 12
    ``GoldItem`` (anything with ``nuggets`` whose entries carry ``nid``); *relevant_by_nugget* is the
    :func:`wsi_ai.evaluation.relevance.nugget_relevant_chunks` mapping. A nugget missing from the mapping has no
    relevant chunk.
    """
    nuggets = tuple(item.nuggets)
    if not nuggets:
        return None, NO_REQUIRED_NUGGETS
    selected = frozenset(selected_chunk_ids)
    covered = sum(1 for nugget in nuggets if selected & frozenset(relevant_by_nugget.get(nugget.nid, ())))
    return covered / len(nuggets), None


def kg_only_ties(ranked: Sequence[Any]) -> tuple[int, ...]:
    """Ranks whose score equals an adjacent entry's score, in rank order (R2 ties are flagged, D-19).

    *ranked* holds objects with ``rank`` and ``score`` (Phase 12 ``RankedChunk``). Scores are the retriever's 6-dp
    values, so exact equality is the tie test; every member of a run of equal scores is flagged.
    """
    ordered = sorted(ranked, key=lambda entry: entry.rank)
    flagged: list[int] = []
    for index, entry in enumerate(ordered):
        before = ordered[index - 1].score if index > 0 else None
        after = ordered[index + 1].score if index + 1 < len(ordered) else None
        if entry.score == before or entry.score == after:
            flagged.append(entry.rank)
    return tuple(flagged)
