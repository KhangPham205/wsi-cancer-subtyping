"""The sole Phase 11 seam: every ``wsi_ai.knowledge.*`` import lives here (D-01, D-05).

Each function is a pass-through with the identical signature to its Phase 11
canonical; retrieval modules import these wrappers, never ``wsi_ai.knowledge``
directly (an absence test pins that).  Failures propagate unchanged: Phase 12
re-implements no artifact, identity, hash, schema, fixture, registry or
digest check (R-46, XR-10).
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
