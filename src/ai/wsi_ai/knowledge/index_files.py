"""API-safe readers of a published RAG index (KB-05, D-36, D-39).

This module is the publication boundary: everything here reads a published
``idx_<16hex>/`` directory with publication-state checks 1-2 only (the name
matches :data:`INDEX_ID_PATTERN`, the directory exists, the manifest parses,
``status == "completed"`` and ``manifest.index_id`` equals the directory
name).  No reader hashes file contents, and no reader ever returns a staging
(``.tmp-*``), locked (``.lock-*``) or ``verifying`` index as if it were
published (R-46, T-11-58).

stdlib, pydantic and the Phase 11 foundation only; API-safe.  numpy is
imported lazily inside :func:`load_vectors` only, so the FastAPI process may
import this module.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

from wsi_ai.knowledge.errors import IndexUnavailableError
from wsi_ai.knowledge.ids import INDEX_ID_PATTERN
from wsi_ai.knowledge.payload import ChunkPayload
from wsi_ai.knowledge.registry import REGISTRY_SCHEMA, SnapshotEntry

#: Re-exported so consumers import the pattern from one place (D-02).
__all__ = [
    "ACTIVE_FILE",
    "ACTIVE_SCHEMA",
    "CHUNKS_FILE",
    "INDEX_FORMAT_VERSION",
    "INDEX_ID_PATTERN",
    "KG_FILE",
    "MANIFEST_FILE",
    "MANIFEST_SCHEMA",
    "REPORT_FILE",
    "SNAPSHOT_SCHEMA",
    "SOURCES_FILE",
    "STATUS_COMPLETED",
    "STATUS_VERIFYING",
    "VECTORS_FILE",
    "ActivePointer",
    "IndexManifest",
    "SourcesSnapshot",
    "iter_chunk_rows",
    "list_indexes",
    "load_vectors",
    "read_active_index",
    "read_chunk",
    "read_index_manifest",
    "read_sources_snapshot",
]

#: The index manifest file inside every ``idx_*/`` directory (D-36).
MANIFEST_FILE = "index_manifest.json"
#: One canonical-JSON chunk payload per line; line i ↔ vectors row i (D-36).
CHUNKS_FILE = "chunks.jsonl"
#: ``<f4`` C-order ``[N, D]`` embeddings saved with ``allow_pickle=False`` (D-36).
VECTORS_FILE = "vectors.npy"
#: The canonical compiled KG (D-36).
KG_FILE = "kg.json"
#: The ``sources-snapshot/1.0`` snapshot of the registry (D-36).
SOURCES_FILE = "sources.json"
#: The deterministic ``corpus-report/1.0`` statistics (D-36).
REPORT_FILE = "corpus_report.json"
#: The activation pointer in the indexes root (D-36).
ACTIVE_FILE = "active.json"

#: Schema tag of the index manifest (D-36).
MANIFEST_SCHEMA = "index-manifest/1.0"
#: Schema tag of the activation pointer (D-36).
ACTIVE_SCHEMA = "rag-active/1.0"
#: Schema tag of the sources snapshot (D-36).
SNAPSHOT_SCHEMA = "sources-snapshot/1.0"
#: On-disk index format version (D-36).
INDEX_FORMAT_VERSION = "1.0"
#: Manifest status of a published index (D-36, D-37).
STATUS_COMPLETED = "completed"
#: Manifest status while the staged validator and audits run (D-37).
STATUS_VERIFYING = "verifying"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class IndexManifest(_Model):
    """The ``index-manifest/1.0`` manifest: every D-36 field, no path fields."""

    schema_version: Literal["index-manifest/1.0"] = MANIFEST_SCHEMA
    index_format_version: Literal["1.0"] = INDEX_FORMAT_VERSION
    index_id: str
    vectors_id: str
    status: str
    identity: dict[str, Any]
    vectors_identity: dict[str, Any]
    files: dict[str, str]
    chunk_id_list_sha256: str
    counts: dict[str, Any]
    embedder: dict[str, Any]
    payload_schema_version: str
    kg_schema_version: str
    kg_version: str
    kg_id: str
    corpus_id: str
    corpus_version: str
    content_fingerprint: str
    payload_fingerprint: str
    labels: list[str]
    topics: list[str]
    sources: dict[str, dict[str, Any]]
    skipped_sources: list[dict[str, Any]]
    synthetic: StrictBool
    textnorm_version: str
    chunker: dict[str, Any]
    chunker_config_fingerprint: str
    dosage_rules_version: str
    quarantine_rules_version: str
    audits: dict[str, Any]
    warnings: list[str]
    runtime: dict[str, Any]


class SourcesSnapshot(_Model):
    """The ``sources-snapshot/1.0`` snapshot: one row per included source (D-36)."""

    schema_version: Literal["sources-snapshot/1.0"] = SNAPSHOT_SCHEMA
    registry_schema_version: Literal["sources/1.0"] = REGISTRY_SCHEMA
    corpus_id: str
    corpus_version: str
    labels: list[str]
    sources: dict[str, SnapshotEntry]


class ActivePointer(_Model):
    """The ``rag-active/1.0`` activation pointer (D-36)."""

    schema_version: Literal["rag-active/1.0"] = ACTIVE_SCHEMA
    index_id: str = Field(pattern=r"^idx_[0-9a-f]{16}$")
    activated_at: str
    activated_by: str | None = None
    note: str | None = None
    previous_index_id: str | None = None


def read_index_manifest(indexes_dir: Path | str, index_id: str) -> IndexManifest:
    """Publication-state checks 1-2 for *index_id* (D-39); no hashing.

    A non-pattern name, a ``.tmp-*``/``.lock-*`` name or a missing directory
    gives ``index_missing`` (``not_a_published_index``); an unparsable
    manifest, a status other than ``completed`` or a manifest whose
    ``index_id`` differs from the directory name gives ``index_corrupt``.
    """
    if INDEX_ID_PATTERN.fullmatch(index_id) is None:
        raise IndexUnavailableError(
            "not a published index directory", reason="index_missing", detail="not_a_published_index"
        )
    directory = Path(indexes_dir) / index_id
    if not directory.is_dir():
        raise IndexUnavailableError(
            "not a published index directory", reason="index_missing", detail="not_a_published_index"
        )
    try:
        raw = (directory / MANIFEST_FILE).read_bytes()
    except OSError:
        raise IndexUnavailableError(
            "the index manifest is not readable", reason="index_corrupt", detail="manifest_unreadable"
        ) from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise IndexUnavailableError(
            "the index manifest is not valid JSON",
            reason="index_corrupt",
            detail="manifest_unparsable",
        ) from None
    try:
        manifest = IndexManifest.model_validate(data)
    except ValidationError:
        raise IndexUnavailableError(
            "the index manifest does not match index-manifest/1.0",
            reason="index_corrupt",
            detail="manifest_invalid",
        ) from None
    if manifest.status != STATUS_COMPLETED:
        raise IndexUnavailableError(
            "the index is not completed", reason="index_corrupt", detail="status_not_completed"
        )
    if manifest.index_id != index_id:
        raise IndexUnavailableError(
            "the manifest index id does not match the directory name",
            reason="index_corrupt",
            detail="index_id_mismatch",
        )
    return manifest


def read_active_index(indexes_dir: Path | str, pinned_id: str | None = None) -> str | None:
    """The activated index id: the pinned id wins, else ``active.json`` (D-39).

    Absent ``active.json`` gives None; a malformed pointer gives
    ``index_corrupt`` (never a silent fallback to another index).
    """
    if pinned_id is not None:
        return pinned_id
    path = Path(indexes_dir) / ACTIVE_FILE
    if not path.is_file():
        return None
    try:
        raw = path.read_bytes()
    except OSError:
        raise IndexUnavailableError(
            "the activation pointer is not readable",
            reason="index_corrupt",
            detail="active_unreadable",
        ) from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise IndexUnavailableError(
            "the activation pointer is not valid JSON",
            reason="index_corrupt",
            detail="active_unparsable",
        ) from None
    try:
        return ActivePointer.model_validate(data).index_id
    except ValidationError:
        raise IndexUnavailableError(
            "the activation pointer does not match rag-active/1.0",
            reason="index_corrupt",
            detail="active_invalid",
        ) from None


@functools.lru_cache(maxsize=4)
def _chunk_offset_map(chunks_file: str, size: int, mtime_ns: int) -> dict[str, int]:
    """``chunk_id`` → byte offset of its ``chunks.jsonl`` line.

    The cache key is ``(path, size, mtime_ns)``: any rewrite changes the size
    or mtime and rebuilds the map, so a stale map is never served.  At most
    four index files are cached.
    """
    offsets: dict[str, int] = {}
    with open(chunks_file, "rb") as handle:
        while True:
            offset = handle.tell()
            line = handle.readline()
            if not line:
                break
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                raise IndexUnavailableError(
                    "a chunk row is not valid JSON",
                    reason="index_corrupt",
                    detail="chunk_row_invalid",
                ) from None
            chunk_id = row.get("chunk_id") if isinstance(row, dict) else None
            if not isinstance(chunk_id, str):
                raise IndexUnavailableError(
                    "a chunk row has no chunk id",
                    reason="index_corrupt",
                    detail="chunk_row_invalid",
                )
            if chunk_id not in offsets:
                offsets[chunk_id] = offset
    return offsets


def read_chunk(index_dir: Path | str, chunk_id: str) -> ChunkPayload | None:
    """The payload for *chunk_id*, or None for an unknown id (D-39).

    Offsets come from the 4-entry LRU keyed by ``(dir, size, mtime_ns)``; a
    corrupt row fails closed with ``index_corrupt``.
    """
    chunks_file = Path(index_dir) / CHUNKS_FILE
    try:
        stat = chunks_file.stat()
    except OSError:
        raise IndexUnavailableError(
            "the chunk rows are not readable", reason="index_corrupt", detail="chunks_missing"
        ) from None
    offsets = _chunk_offset_map(str(chunks_file), stat.st_size, stat.st_mtime_ns)
    offset = offsets.get(chunk_id)
    if offset is None:
        return None
    with open(chunks_file, "rb") as handle:
        handle.seek(offset)
        line = handle.readline()
    try:
        return ChunkPayload.model_validate(json.loads(line))
    except (ValueError, ValidationError):
        raise IndexUnavailableError(
            "a chunk row does not match chunk-payload/1.0",
            reason="index_corrupt",
            detail="chunk_row_invalid",
        ) from None


def iter_chunk_rows(index_dir: Path | str) -> Iterator[ChunkPayload]:
    """Every payload of ``chunks.jsonl`` in file order (D-39)."""
    path = Path(index_dir) / CHUNKS_FILE
    try:
        raw = path.read_bytes()
    except OSError:
        raise IndexUnavailableError(
            "the chunk rows are not readable", reason="index_corrupt", detail="chunks_missing"
        ) from None
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except ValueError:
            raise IndexUnavailableError(
                "a chunk row is not valid JSON",
                reason="index_corrupt",
                detail="chunk_row_invalid",
            ) from None
        try:
            yield ChunkPayload.model_validate(data)
        except ValidationError:
            raise IndexUnavailableError(
                "a chunk row does not match chunk-payload/1.0",
                reason="index_corrupt",
                detail="chunk_row_invalid",
            ) from None


def read_sources_snapshot(index_dir: Path | str) -> SourcesSnapshot:
    """The ``sources.json`` snapshot of *index_dir* (D-36, D-39)."""
    path = Path(index_dir) / SOURCES_FILE
    try:
        raw = path.read_bytes()
    except OSError:
        raise IndexUnavailableError(
            "the sources snapshot is not readable",
            reason="index_corrupt",
            detail="sources_missing",
        ) from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise IndexUnavailableError(
            "the sources snapshot is not valid JSON",
            reason="index_corrupt",
            detail="sources_unparsable",
        ) from None
    try:
        return SourcesSnapshot.model_validate(data)
    except ValidationError:
        raise IndexUnavailableError(
            "the sources snapshot does not match sources-snapshot/1.0",
            reason="index_corrupt",
            detail="sources_invalid",
        ) from None


def list_indexes(indexes_dir: Path | str) -> list[IndexManifest]:
    """Completed published indexes only, newest first by ``runtime.created_at`` (D-39).

    Mirrors ``feature_store.list_feature_caches``: ``.tmp-*``, ``.lock-*``,
    ``verifying`` and corrupt entries are skipped, never returned.
    """
    root = Path(indexes_dir)
    try:
        children = list(root.iterdir())
    except OSError:
        return []
    found: list[IndexManifest] = []
    for child in children:
        if not child.is_dir() or INDEX_ID_PATTERN.fullmatch(child.name) is None:
            continue
        try:
            found.append(read_index_manifest(root, child.name))
        except (IndexUnavailableError, OSError, ValueError):
            continue
    found.sort(key=lambda manifest: manifest.runtime.get("created_at", ""), reverse=True)
    return found


def load_vectors(index_dir: Path | str) -> Any:
    """The ``vectors.npy`` embeddings as a read-only ``<f4`` array (D-36, T-11-60).

    numpy is imported lazily so this module stays API-safe.  The file is
    opened with ``allow_pickle=False``: a pickle payload raises ``ValueError``.
    """
    import numpy as np

    path = Path(index_dir) / VECTORS_FILE
    try:
        array = np.load(path, allow_pickle=False)
    except OSError:
        raise IndexUnavailableError(
            "the vectors file is not readable", reason="index_corrupt", detail="vectors_missing"
        ) from None
    array = np.ascontiguousarray(array, dtype="<f4")
    array.flags.writeable = False
    return array
