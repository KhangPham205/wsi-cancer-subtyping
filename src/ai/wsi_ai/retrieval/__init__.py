"""Deterministic GraphRAG retrieval over the Phase 11 RAG index (torch-free, D-01).

Importing this package loads nothing else: the submodule paths below resolve
through the PEP 562 hook only when named.  The FastAPI process never imports
this package (R-01); retrieval runs in workers and the CLI.

Canonical entry points
----------------------
* ``wsi_ai.retrieval.index.open_rag_index`` — the D-20 wrapper over Phase 11's
  public verified opener plus the query-template check.
* ``wsi_ai.retrieval.retriever.GraphRAGRetriever`` — the D-32 retriever.

Modules
-------
* ``errors``, ``config``, ``canonical``, ``knowledge_io`` (the only module
  importing Phase 11's knowledge package), ``request``, ``templates``,
  ``forbidden_terms``, ``linking``, ``kg_runtime``, ``query_formulation``,
  ``embedding``, ``vector_store``, ``index``, ``fusion``, ``provenance``,
  ``selection``, ``evidence_pack``, ``retriever`` and ``cli``.
* ``testing/`` ships the synthetic corpus; production modules never import it.

Import budget (D-02)
--------------------
Nothing here imports torch, torchvision, timm, transformers,
sentence_transformers, weasyprint or ``wsi_ai.generation``.  ``qdrant_client``
is imported only inside ``QdrantMemoryStore.__init__`` and ``networkx`` only
inside ``kg_runtime.load_kg``.
"""

from __future__ import annotations

from typing import Any

#: The retriever implementation version (D-07: changing a default bumps this).
RETRIEVER_VERSION = "graphrag-rrf-1.0.0"

#: The EvidencePack schema this package emits (D-33).
EVIDENCE_PACK_SCHEMA = "evidence-pack/1.0"

#: Query-formulation versions this package understands (D-15).
SUPPORTED_QF_VERSIONS = ("qf-1.0.0",)

_LAZY = {
    "open_rag_index": "wsi_ai.retrieval.index",
    "GraphRAGRetriever": "wsi_ai.retrieval.retriever",
}

__all__ = [
    "RETRIEVER_VERSION",
    "EVIDENCE_PACK_SCHEMA",
    "SUPPORTED_QF_VERSIONS",
    "open_rag_index",
    "GraphRAGRetriever",
]


def __getattr__(name: str) -> Any:
    """Lazily resolve the two canonical entry points (D-01)."""
    if name in _LAZY:
        import importlib

        module = importlib.import_module(_LAZY[name])
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
