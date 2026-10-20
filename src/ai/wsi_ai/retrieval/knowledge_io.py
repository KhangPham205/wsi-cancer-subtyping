"""The sole Phase 11 seam: every ``wsi_ai.knowledge.*`` import lives here (D-01, D-05).

Each opener/reader function is a pass-through with the identical signature to
its Phase 11 canonical; retrieval modules import these wrappers, never
``wsi_ai.knowledge`` directly (an absence test pins that).  Failures propagate
unchanged: Phase 12 re-implements no artifact, identity, hash, schema,
fixture, registry or digest check (R-46, XR-10).

Two more groups live here for the same reason (12-05): the embedder
constructors (``OllamaEmbedder``/``FakeHashEmbedder`` pull httpx, so they are
imported lazily inside the functions and ``import wsi_ai.retrieval`` stays
light) and the synthetic-build helpers (``index_build``/``fetch`` pull
numpy/httpx, so likewise lazy; used only by the synthetic testing support,
never by production code).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from wsi_ai.knowledge import kg as _kg
from wsi_ai.knowledge import index_files as _index_files
from wsi_ai.knowledge import index_store as _index_store

__all__ = [
    "open_verified_index",
    "read_active_index",
    "read_index_manifest",
    "list_indexes",
    "read_chunk",
    "iter_chunk_rows",
    "read_sources_snapshot",
    "load_vectors",
    "load_kg_file",
    "load_compiled_kg",
    "compute_chunk_id",
    "compute_doc_id",
    "validate_chunk_payload",
    "resolve_embedder_spec",
    "make_ollama_query_embedder",
    "make_fake_embedder",
    "embedder_norm_tolerance",
    "kg_relation_names",
    "is_fixture_source",
    "payload_schema_version",
    "kg_schema_version",
    "payload_topics",
    "make_build_request",
    "run_build_index",
    "pin_raw_file",
    "knowledge_settings_from_env",
    "activate_index",
]


def open_verified_index(
    indexes_dir: Path | str,
    index_id: str | None = None,
    *,
    knowledge_dir: Path,
    pinned_index_id: str | None = None,
    embedder: Any = None,
    load_vectors: bool = True,
    environ: Any = None,
) -> Any:
    """Phase 11's public verified opener, unchanged (11 D-39 checks 1-12)."""
    return _index_store.open_verified_index(
        indexes_dir,
        index_id,
        knowledge_dir=knowledge_dir,
        pinned_index_id=pinned_index_id,
        embedder=embedder,
        load_vectors=load_vectors,
        environ=environ,
    )


def read_active_index(indexes_dir: Path | str, pinned_id: str | None = None) -> str | None:
    """The activation pointer (explicit id > pinned id > ``active.json``)."""
    return _index_files.read_active_index(indexes_dir, pinned_id)


def read_index_manifest(indexes_dir: Path | str, index_id: str) -> Any:
    """The published ``index_manifest.json`` (publication-state checks only)."""
    return _index_files.read_index_manifest(indexes_dir, index_id)


def list_indexes(indexes_dir: Path | str) -> Any:
    """Every completed published index under *indexes_dir*."""
    return _index_files.list_indexes(indexes_dir)


def read_chunk(index_dir: Path | str, chunk_id: str) -> Any:
    """One payload row by chunk id, or ``None``."""
    return _index_files.read_chunk(index_dir, chunk_id)


def iter_chunk_rows(index_dir: Path | str) -> Any:
    """Every payload row of ``chunks.jsonl`` in file order."""
    return _index_files.iter_chunk_rows(index_dir)


def read_sources_snapshot(index_dir: Path | str) -> Any:
    """The index's ``sources.json`` snapshot."""
    return _index_files.read_sources_snapshot(index_dir)


def load_vectors(index_dir: Path | str) -> Any:
    """The read-only ``vectors.npy`` matrix (row ``i`` == ``chunks.jsonl`` row ``i``)."""
    return _index_files.load_vectors(index_dir)


def load_kg_file(path: Path | str) -> Any:
    """Strict-load one authored ``*.kg.yaml`` file."""
    return _kg.load_kg_file(path)


def load_compiled_kg(path: Path | str) -> Any:
    """Strict-load one compiled ``kg.json`` artifact."""
    return _kg.load_compiled_kg(path)


def compute_chunk_id(
    source_id: str, section_path: Any, text: str, dup_index: int = 1
) -> str:
    """The content-addressed chunk id (Phase 11 ``ids.compute_chunk_id``).

    Used by the D-26 provenance check 3, threading the payload row's
    ``dup_index``.  Lazy import: ``ids`` pulls the text normaliser.
    """
    from wsi_ai.knowledge import ids as _ids  # noqa: PLC0415 — D-02 lazy

    return _ids.compute_chunk_id(source_id, section_path, text, dup_index)


def compute_doc_id(source_id: str, source_sha256: str) -> str:
    """The content-addressed document id (Phase 11 ``ids.compute_doc_id``).

    Used by synthetic fixture assembly (golden packs, 12-08): the payload
    row's ``doc_id``.  Lazy import: ``ids`` pulls the text normaliser.
    """
    from wsi_ai.knowledge import ids as _ids  # noqa: PLC0415 — D-02 lazy

    return _ids.compute_doc_id(source_id, source_sha256)


def validate_chunk_payload(data: Any) -> Any:
    """Validate *data* as a Phase 11 ``ChunkPayload`` (D-26 check 2 backstop).

    Returns the validated model; raises pydantic ``ValidationError`` on any
    violation.  Lazy import: ``payload`` pulls pydantic-heavy validators.
    """
    from wsi_ai.knowledge import payload as _payload  # noqa: PLC0415 — D-02 lazy

    return _payload.ChunkPayload.model_validate(data)


# ------------------------------------------------------- embedder constructors
# Lazy Phase 11 imports: embedders pulls httpx, which must stay out of
# ``import wsi_ai.retrieval`` (D-02).  Used by ``retrieval.embedding`` (D-23).


def resolve_embedder_spec(key: str) -> Any:
    """The pinned ``EmbedderSpec`` registered as *key* (``KeyError`` unknown)."""
    from wsi_ai.knowledge import embedders as _embedders  # noqa: PLC0415 — D-02 lazy

    return _embedders.EMBEDDER_SPECS[key]


def make_ollama_query_embedder(
    spec: Any,
    *,
    host: str | None,
    timeout_s: float,
    options: dict[str, Any] | None = None,
    keep_alive: Any = None,
    transport: Any = None,
) -> Any:
    """An ``OllamaEmbedder`` on *spec* with retrieval query-time options."""
    from wsi_ai.knowledge import embedders as _embedders  # noqa: PLC0415 — D-02 lazy

    return _embedders.OllamaEmbedder(
        spec,
        host=host,
        timeout_s=timeout_s,
        options=options,
        keep_alive=keep_alive,
        transport=transport,
    )


def make_fake_embedder(spec: Any, environ: Any = None) -> Any:
    """A ``FakeHashEmbedder`` on *spec* (verify needs the synthetic switch)."""
    from wsi_ai.knowledge import embedders as _embedders  # noqa: PLC0415 — D-02 lazy

    return _embedders.FakeHashEmbedder(spec, environ)


def embedder_norm_tolerance() -> float:
    """The single raw-vector norm tolerance (Phase 11 ``_NORM_TOLERANCE``)."""
    from wsi_ai.knowledge import embedders as _embedders  # noqa: PLC0415 — D-02 lazy

    return _embedders._NORM_TOLERANCE


def kg_relation_names() -> Any:
    """The Phase 11 KG relation mapping (membership-tested by the D-20 check)."""
    return _kg.RELATIONS


def is_fixture_source(source_id: str, flags: Any = None) -> bool:
    """True for a fixture source id or a truthy ``synthetic`` flag (R-32).

    Used by the D-33 pack ``flags.synthetic``.  Lazy import: ``registry``
    pulls YAML-backed validators.
    """
    from wsi_ai.knowledge import registry as _registry  # noqa: PLC0415 — D-02 lazy

    return _registry.is_fixture_source(source_id, flags)


def payload_schema_version() -> str:
    """The Phase 11 ``chunk-payload`` schema tag (pack fallback, D-33)."""
    from wsi_ai.knowledge import payload as _payload  # noqa: PLC0415 — D-02 lazy

    return _payload.PAYLOAD_SCHEMA


def kg_schema_version() -> str:
    """The Phase 11 KG schema tag (pack fallback, D-33)."""
    return _kg.KG_SCHEMA_VERSION


def payload_topics() -> Any:
    """The Phase 11 payload topic tuple (membership-tested by template checks)."""
    from wsi_ai.knowledge import payload as _payload  # noqa: PLC0415 — D-02 lazy

    return _payload.TOPICS


# ------------------------------------------------------- synthetic-build helpers
# Lazy Phase 11 imports (index_build/fetch pull numpy/httpx).  Used only by
# the synthetic testing support (D-43); production never imports it.


def make_build_request(**fields: Any) -> Any:
    """A Phase 11 ``BuildRequest`` from the given fields."""
    from wsi_ai.knowledge.index_build import BuildRequest  # noqa: PLC0415 — D-43 lazy

    return BuildRequest(**fields)


def run_build_index(request: Any) -> Any:
    """Run Phase 11 ``build_index`` on *request* (all build steps live there)."""
    from wsi_ai.knowledge.index_build import build_index  # noqa: PLC0415 — D-43 lazy

    return build_index(request)


def pin_raw_file(
    knowledge_dir: Path | str,
    source_id: str,
    file: Path | str | None,
    *,
    method: str,
    pinned_by: str,
    retrieved_at: str,
    raw_root: Path | str,
    allow_fixtures: bool = False,
    pinned_at: Any = None,
) -> Any:
    """Pin one raw through Phase 11 ``pin_file`` (same code as the operator)."""
    from wsi_ai.knowledge.fetch import pin_file  # noqa: PLC0415 — D-43 lazy

    return pin_file(
        knowledge_dir,
        source_id,
        file,
        method=method,
        pinned_by=pinned_by,
        retrieved_at=retrieved_at,
        raw_root=raw_root,
        allow_fixtures=allow_fixtures,
        pinned_at=pinned_at,
    )


def knowledge_settings_from_env(environ: Any) -> Any:
    """Phase 11 ``KnowledgeSettings`` from one environ mapping."""
    from wsi_ai.knowledge.settings import KnowledgeSettings  # noqa: PLC0415 — D-43 lazy

    return KnowledgeSettings.from_env(environ)


def activate_index(
    indexes_dir: Path | str,
    index_id: str,
    *,
    knowledge_dir: Path | str,
    environ: Any = None,
) -> Any:
    """Activate *index_id* through Phase 11 ``activate_index`` (synthetic only)."""
    from wsi_ai.knowledge.index_store import (  # noqa: PLC0415 — D-43 lazy
        activate_index as _activate,
    )

    return _activate(
        indexes_dir, index_id, knowledge_dir=knowledge_dir, environ=environ
    )
