"""Index opening: the D-20 delegate-then-extend wrapper plus ``RagIndex`` (D-20, D-21).

:func:`open_rag_index` resolves explicit id > pinned id > ``active.json``
with never a fallback to another index, builds the pinned query embedder
through :mod:`wsi_ai.retrieval.embedding` when none is supplied (so Phase
11's embedder-digest check always runs), delegates every artifact check to
Phase 11's public opener in exactly one call with the exact kwarg set, and
lets its exceptions propagate unchanged.  The wrapper owns only the
query-template check (``qf_version`` support, template topics subset of the
manifest topics, template relations subset of the Phase 11 KG relations,
else ``templates_incompatible``) plus hydration of the Qdrant store.  No
artifact, identity, hash, schema, fixture, registry or digest check is
re-implemented here (R-46, XR-10; an AST test pins that).

Every Phase 11 import goes through :mod:`wsi_ai.retrieval.knowledge_io`
(the D-01 seam).  ``qdrant_client`` enters only inside
``QdrantMemoryStore.__init__`` at hydration time, so ``import
wsi_ai.retrieval.index`` stays light (D-02, D-20 step 5).
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from wsi_ai.retrieval import SUPPORTED_QF_VERSIONS
from wsi_ai.retrieval import knowledge_io
from wsi_ai.retrieval.config import RetrievalSettings
from wsi_ai.retrieval.embedding import make_query_embedder
from wsi_ai.retrieval.errors import IndexIncompatibleError, IndexUnavailableError
from wsi_ai.retrieval.linking import AliasIndex
from wsi_ai.retrieval.vector_store import QdrantMemoryStore

__all__ = ["RagIndex", "open_rag_index"]

#: File carrying the query templates inside a knowledge dir (12-03 authors it).
_TEMPLATES_RELATIVE = Path("queries") / "templates.yaml"


@dataclass(frozen=True)
class RagIndex:
    """One opened retrieval index: Phase 14's only entry-point payload (D-21).

    ``chunks``, ``by_chunk_id`` (chunk id to row index), ``vectors``,
    ``kg``, the snapshots and ``synthetic``/``verified`` are taken from
    Phase 11's opened result, never re-read.  ``by_chunk_id`` resolves
    through ``chunks`` (``chunks[by_chunk_id[chunk_id]]``).  ``vectors`` is
    read-only ``float32`` with row ``i`` == manifest row ``i``.
    """

    index_id: str
    vectors_id: str
    kg_version: str
    corpus_version: str
    manifest: Any
    embedder_spec: Any
    chunks: tuple[Any, ...]
    by_chunk_id: Mapping[str, int]
    vectors: Any
    kg: Any
    alias_index: Any
    registry_snapshot: Any
    live_registry: Any
    templates: Mapping[str, Any]
    store: Any
    synthetic: bool
    hydrate_ms: float
    verified: bool
    opened: Any

    def close(self) -> None:
        """Release the hydrated store; searching afterwards raises."""
        self.store.close()


def _read_templates(knowledge_dir: Path) -> Mapping[str, Any]:
    """The parsed query-templates mapping, or ``templates_incompatible``."""
    path = Path(knowledge_dir) / _TEMPLATES_RELATIVE
    try:
        raw = path.read_bytes()
    except OSError:
        raise IndexIncompatibleError(
            "the query templates are not readable.",
            reason="templates_incompatible",
            detail="templates_missing",
        ) from None
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError:
        raise IndexIncompatibleError(
            "the query templates are not valid YAML.",
            reason="templates_incompatible",
            detail="templates_unparsable",
        ) from None
    if not isinstance(data, dict):
        raise IndexIncompatibleError(
            "the query templates are not a mapping.",
            reason="templates_incompatible",
            detail="templates_invalid",
        )
    return data


def _check_templates(templates: Mapping[str, Any], manifest: Any) -> None:
    """The one retrieval-specific check: version, topics and relations (D-20)."""
    if templates.get("qf_version") not in SUPPORTED_QF_VERSIONS:
        raise IndexIncompatibleError(
            "the query templates need an unsupported formulation version.",
            reason="templates_incompatible",
            detail="qf_version_unsupported",
        )
    intents = templates.get("intents")
    if not isinstance(intents, dict) or not intents:
        raise IndexIncompatibleError(
            "the query templates carry no intents.",
            reason="templates_incompatible",
            detail="templates_invalid",
        )
    wanted_topics: set[str] = set()
    wanted_relations: set[str] = set()
    for intent in intents.values():
        if not isinstance(intent, dict):
            raise IndexIncompatibleError(
                "a query-template intent is not a mapping.",
                reason="templates_incompatible",
                detail="templates_invalid",
            )
        topics = intent.get("topics")
        if topics != "*":
            if not isinstance(topics, list) or any(
                not isinstance(item, str) for item in topics
            ):
                raise IndexIncompatibleError(
                    "a query-template intent has no usable topics.",
                    reason="templates_incompatible",
                    detail="templates_invalid",
                )
            wanted_topics.update(topics)
        relations = intent.get("relations")
        if not isinstance(relations, dict):
            raise IndexIncompatibleError(
                "a query-template intent has no usable relations.",
                reason="templates_incompatible",
                detail="templates_invalid",
            )
        wanted_relations.update(key for key in relations if key != "*")
    manifest_topics = set(manifest.topics or ())
    if not wanted_topics <= manifest_topics:
        raise IndexIncompatibleError(
            "the query templates need topics outside the index.",
            reason="templates_incompatible",
            detail="topics_not_in_manifest",
        )
    if not wanted_relations <= set(knowledge_io.kg_relation_names()):
        raise IndexIncompatibleError(
            "the query templates need relations outside the KG schema.",
            reason="templates_incompatible",
            detail="relations_unknown",
        )


def open_rag_index(
    settings: RetrievalSettings, index_id: str | None = None, *, embedder: Any = None
) -> RagIndex:
    """Resolve, verify, template-check and hydrate one RAG index (D-20).

    Resolution is explicit *index_id* > ``settings.pinned_index_id`` >
    ``active.json``; nothing resolved raises ``index_missing`` and there is
    never a fallback to another index.  With *embedder* None the pinned
    query embedder is built from the manifest, so the digest check always
    runs; a caller-supplied embedder passes through unchanged.
    """
    target = (
        index_id
        if index_id is not None
        else knowledge_io.read_active_index(settings.indexes_dir, settings.pinned_index_id)
    )
    if target is None:
        raise IndexUnavailableError(
            "no index id was given and no activation pointer exists.",
            reason="index_missing",
            detail="not_a_published_index",
        )
    manifest = knowledge_io.read_index_manifest(settings.indexes_dir, target)
    effective = (
        embedder
        if embedder is not None
        else make_query_embedder(
            manifest.embedder,
            host=settings.ollama_host,
            timeout_s=settings.embed_timeout_s,
            environ=settings.opener_environ(),
        )
    )
    opened = knowledge_io.open_verified_index(
        settings.indexes_dir,
        index_id,
        knowledge_dir=settings.knowledge_dir,
        pinned_index_id=settings.pinned_index_id,
        embedder=effective,
        environ=settings.opener_environ(),
    )
    templates = _read_templates(settings.knowledge_dir)
    _check_templates(templates, opened.manifest)
    started = time.perf_counter()
    store = QdrantMemoryStore(collection_name=opened.index_id, dim=effective.spec.dim)
    store.upsert_many(
        [chunk.chunk_id for chunk in opened.chunks],
        opened.vectors,
        [chunk.model_dump(mode="json") for chunk in opened.chunks],
    )
    hydrate_ms = (time.perf_counter() - started) * 1000.0
    vectors = np.ascontiguousarray(opened.vectors, dtype="<f4")
    vectors.flags.writeable = False
    return RagIndex(
        index_id=opened.index_id,
        vectors_id=opened.manifest.vectors_id,
        kg_version=opened.manifest.kg_version,
        corpus_version=opened.manifest.corpus_version,
        manifest=opened.manifest,
        embedder_spec=effective.spec,
        chunks=tuple(opened.chunks),
        by_chunk_id=dict(opened.by_chunk_id),
        vectors=vectors,
        kg=opened.kg,
        alias_index=AliasIndex.build(opened.kg) if opened.kg is not None else None,
        registry_snapshot=opened.sources_snapshot,
        live_registry=opened.live_registry,
        templates=dict(templates),
        store=store,
        synthetic=opened.synthetic,
        hydrate_ms=hydrate_ms,
        verified=opened.verified,
        opened=opened,
    )
