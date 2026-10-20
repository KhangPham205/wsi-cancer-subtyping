"""External index references for prune protection (KB-05, D-40, D-02).

:func:`external_reference_ids` is the Phase 14 hook: it returns the index ids
referenced outside the indexes directory, so :func:`prune_indexes
<wsi_ai.knowledge.index_store.prune_indexes>` never deletes an index an
assistant job still needs.  Until Phase 14 plugs
``AssistantStore.referenced_index_ids()`` in here, it returns an empty set.

stdlib only; ``settings`` is opaque (only Phase 14 reads fields from it).
"""

from __future__ import annotations

from typing import Any

__all__ = ["external_reference_ids"]


def external_reference_ids(settings: Any) -> set[str]:
    """Index ids referenced outside the indexes dir (empty until Phase 14).

    Phase 14 fills this in with ``AssistantStore.referenced_index_ids()``;
    the argument is accepted now so callers need no change then.
    """
    _ = settings
    return set()
