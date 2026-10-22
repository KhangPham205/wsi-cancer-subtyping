"""Retrieval metrics for R1/R2/R3 and B0 (Phase 17; D-18, D-19; 17-06).

Torch-free and index-free: the functions take plain ids and grades, never a retriever or a vector store.

* **What is scored (D-18).** Ranked metrics read the top 10 of ``RetrievalTrace.post_provenance`` (after provenance
  and dedup, before the budget); nugget coverage reads ``RetrievalTrace.selected``, which is what the LLM sees.
* **Honest values (D-19).** Every function returns ``(value | None, reason | None)``, the convention of
  ``metrics.py``. Floats are never rounded here. A group with no judged grade-2 chunk gives
  ``(None, "no_relevant_judged")`` and is excluded downstream, where the exclusions are counted.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any

__all__ = ["nugget_coverage"]

#: Reason for a metric whose group has no judged grade-2 chunk (D-19).
NO_RELEVANT_JUDGED = "no_relevant_judged"
#: Reason for a group with no required nugget (nothing to cover).
NO_REQUIRED_NUGGETS = "no_required_nuggets"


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
