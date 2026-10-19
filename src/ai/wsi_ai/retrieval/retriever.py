"""The GraphRAG retriever (full implementation lands in 12-07).

This module exists in 12-01 only to give the package's PEP 562 hook a
canonical ``wsi_ai.retrieval.retriever.GraphRAGRetriever`` path to resolve.
Instantiating it raises until 12-07 implements the D-32 retriever.
"""

from __future__ import annotations

from typing import Any

from wsi_ai.retrieval.errors import RetrievalError

__all__ = ["GraphRAGRetriever"]


class GraphRAGRetriever:
    """Deterministic hybrid GraphRAG retriever (12-07 implements this)."""

    def __init__(self, index: Any, embedder: Any, **kwargs: Any) -> None:
        raise RetrievalError("GraphRAGRetriever is unavailable: implemented in 12-07.")
