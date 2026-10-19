"""Index opening for retrieval: the D-20 wrapper (full implementation lands in 12-05).

This module exists in 12-01 only to give the package's PEP 562 hook a
canonical ``wsi_ai.retrieval.index.open_rag_index`` path to resolve.  Calling
it raises until 12-05 implements the wrapper over Phase 11's public verified
opener plus the query-template check.
"""

from __future__ import annotations

from typing import Any

from wsi_ai.retrieval.errors import RetrievalError

__all__ = ["open_rag_index"]


def open_rag_index(settings: Any, index_id: str | None = None, *, embedder: Any = None) -> Any:
    """Resolve *index_id* and open the verified RAG index (12-05 implements this)."""
    raise RetrievalError("open_rag_index is unavailable: implemented in 12-05.")
