"""External index references for prune protection (KB-05, D-40, D-02).

:func:`external_reference_ids` is the Phase 14 hook: it returns the index ids
referenced outside the indexes directory, so :func:`prune_indexes
<wsi_ai.knowledge.index_store.prune_indexes>` never deletes an index an
assistant job still needs.  Phase 14 (14-02 D-25) fills it with
``AssistantStore.referenced_index_ids()``.

stdlib only at import; ``settings`` is opaque (only Phase 14 reads fields from it).
The ``wsi_ai`` imports below are lazy (call time), so the module stays
import-light for curator CLIs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

__all__ = ["external_reference_ids"]


def external_reference_ids(settings: Any) -> set[str]:
    """Index ids cited by stored assistant insights and turns (14-02 D-25).

    Reads ``settings.assistant_db`` when present (a backend-flavoured
    settings object), else the default ``<data>/assistant/assistant.sqlite3``.
    A missing or unreadable DB means no references (never a failure).
    """
    from wsi_ai.workers.assistant_store import AssistantStore

    candidates: list[Path] = []
    configured = getattr(settings, "assistant_db", None)
    if configured:
        candidates.append(Path(configured))
    try:
        from wsi_ai.runtime.paths import data_root

        candidates.append(data_root() / "assistant" / "assistant.sqlite3")
    except Exception:
        pass
    for candidate in candidates:
        try:
            if candidate.is_file():
                return set(AssistantStore(candidate).referenced_index_ids())
        except Exception:
            continue
    return set()
