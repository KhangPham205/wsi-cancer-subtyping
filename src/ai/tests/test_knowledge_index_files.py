"""API-safe index readers: manifest/snapshot models, checks 1-2, active pointer, chunk LRU, listing, vectors (KB-05, D-36, D-39)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pytest
from wsi_ai.knowledge.canonical import sha256_hex
from wsi_ai.knowledge.errors import IndexUnavailableError
from wsi_ai.knowledge.ids import INDEX_ID_PATTERN, compute_chunk_id, compute_doc_id
from wsi_ai.knowledge.index_files import (
    ACTIVE_FILE,
    CHUNKS_FILE,
    MANIFEST_FILE,
    SOURCES_FILE,
    VECTORS_FILE,
    ActivePointer,
    IndexManifest,
    SourcesSnapshot,
    _chunk_offset_map,
    iter_chunk_rows,
    list_indexes,
    load_vectors,
    read_active_index,
    read_chunk,
    read_index_manifest,
    read_sources_snapshot,
)
from wsi_ai.knowledge.index_files import (
    INDEX_ID_PATTERN as REEXPORTED_INDEX_ID_PATTERN,
)

SOURCE_ID = "synthetic_html_guideline_a"
SOURCE_SHA = "aa" * 32
TEXT_A = "SYNTHETIC TEST TEXT \u2014 not medical guidance. Glands line airspaces."
TEXT_B = "SYNTHETIC TEST TEXT \u2014 not medical guidance. Keratin pearls mark squamous cells."


def _payload_dict(source_id: str, section_path: list[str], text: str, ordinal: int = 0) -> dict:
    text_sha = sha256_hex(text.encode("utf-8"))
    return {
        "schema_version": "chunk-payload/1.0",
        "chunk_id": compute_chunk_id(source_id, section_path, text),
        "chunk_ordinal": ordinal,
        "doc_id": compute_doc_id(source_id, SOURCE_SHA),
        "source_id": source_id,
        "source_version": "v1",
        "source_sha256": SOURCE_SHA,
        "publication_year": 2024,
        "section": section_path[-1],
        "guideline_context": "ctx \u2014 " + section_path[0],
        "citation": {"text": "Test citation", "locator": " > ".join(section_path)},
        "title": "Guideline A",
        "publisher": "Test publisher",
        "url": "https://example.com/guideline-a",
        "section_path": list(section_path),
        "merged_sections": [],
        "licence": {
            "id": "CC-BY-4.0",
            "display_allowed": True,
            "display_translation": True,
            "attribution": "Test attribution",
        },
        "retrieved_at": "2026-01-01T00:00:00Z",
        "language": "en",
        "jurisdiction": "US",
        "audience": "mixed",
        "evidence_type": "review",
        "classification_edition": None,
        "topic": "overview",
        "applicable_labels": ["LUAD"],
        "block_types": ["paragraph"],
        "text": text,
        "text_sha256": text_sha,
        "embed_text_sha256": text_sha,
        "char_start": 0,
        "char_end": len(text),
        "token_count_est": 10,
        "token_count_embedder": None,
        "chunker_version": "1.0.0",
        "normalizer_version": "norm-1.0.0",
        "flags": {
            "synthetic": True,
            "contains_dosage": False,
            "first_party": False,
            "undersized": False,
        },
        "dup_index": 1,
    }


def _manifest_dict(
    index_id: str, *, status: str = "completed", created_at: str = "2026-02-01T00:00:00Z"
) -> dict:
    vectors_id = "vec_" + "0" * 16
    return {
        "schema_version": "index-manifest/1.0",
        "index_format_version": "1.0",
        "index_id": index_id,
        "vectors_id": vectors_id,
        "status": status,
        "identity": {"vectors_id": vectors_id},
        "vectors_identity": {"corpus_id": "synthetic_kb"},
        "files": {
            "chunks.jsonl": "00" * 32,
            "vectors.npy": "00" * 32,
            "kg.json": "00" * 32,
            "sources.json": "00" * 32,
            "corpus_report.json": "00" * 32,
        },
        "chunk_id_list_sha256": "00" * 32,
        "counts": {"n_chunks": 1},
        "embedder": {"key": "fake:hash-v1"},
        "payload_schema_version": "chunk-payload/1.0",
        "kg_schema_version": "1.0",
        "kg_version": "kg_" + "0" * 16,
        "kg_id": "synthetic_kb",
        "corpus_id": "synthetic_kb",
        "corpus_version": "2026.10.0",
        "content_fingerprint": "00" * 32,
        "payload_fingerprint": "00" * 32,
        "labels": ["LUAD"],
        "topics": ["overview"],
        "sources": {},
        "skipped_sources": [],
        "synthetic": True,
        "textnorm_version": "textnorm-1.0.0",
        "chunker": {"id": "sectioned"},
        "chunker_config_fingerprint": "00" * 32,
        "dosage_rules_version": "dose-1.0.0",
        "quarantine_rules_version": "inj-1.0.0",
        "audits": {},
        "warnings": [],
        "runtime": {"created_at": created_at},
    }


def _snapshot_dict() -> dict:
    return {
        "schema_version": "sources-snapshot/1.0",
        "registry_schema_version": "sources/1.0",
        "corpus_id": "synthetic_kb",
        "corpus_version": "2026.10.0",
        "labels": ["LUAD", "LUSC"],
        "sources": {
            SOURCE_ID: {
                "source_id": SOURCE_ID,
                "status": "active",
                "licence": {"id": "CC-BY-4.0"},
                "source_sha256": SOURCE_SHA,
                "retrieved_at": "2026-01-01T00:00:00Z",
                "fetch": {
                    "source_version": "v1",
                    "method": "repo",
                    "raw_file": "a.html",
                    "sha256": SOURCE_SHA,
                    "bytes": 10,
                    "retrieved_at": "2026-01-01T00:00:00Z",
                    "pinned_by": "tester",
                    "pinned_at": "2026-01-01T00:00:00Z",
                },
            }
        },
    }


def _write_index(
    parent: Path,
    index_id: str,
    *,
    status: str = "completed",
    texts: tuple[str, ...] = (TEXT_A,),
    created_at: str = "2026-02-01T00:00:00Z",
) -> Path:
    directory = parent / index_id
    directory.mkdir(parents=True)
    (directory / MANIFEST_FILE).write_text(
        json.dumps(_manifest_dict(index_id, status=status, created_at=created_at), indent=2),
        encoding="utf-8",
    )
    rows = [
        _payload_dict(SOURCE_ID, ["Section A"], text, ordinal=position)
        for position, text in enumerate(texts)
    ]
    (directory / CHUNKS_FILE).write_text(
        "".join(
            json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
            for row in rows
        ),
        encoding="utf-8",
    )
    (directory / SOURCES_FILE).write_text(json.dumps(_snapshot_dict(), indent=2), encoding="utf-8")
    np.save(directory / VECTORS_FILE, np.zeros((len(rows), 4), dtype="<f4"))
    return directory


def test_index_id_pattern_reexported() -> None:
    assert REEXPORTED_INDEX_ID_PATTERN is INDEX_ID_PATTERN


def test_file_constants() -> None:
    assert MANIFEST_FILE == "index_manifest.json"
    assert CHUNKS_FILE == "chunks.jsonl"
    assert VECTORS_FILE == "vectors.npy"
    assert SOURCES_FILE == "sources.json"
    assert ACTIVE_FILE == "active.json"


def test_read_index_manifest_no_hashing(tmp_path: Path) -> None:
    index_id = "idx_" + "a" * 16
    directory = _write_index(tmp_path, index_id)
    with open(directory / CHUNKS_FILE, "r+b") as handle:
        handle.seek(10)
        handle.write(b"X")
    manifest = read_index_manifest(tmp_path, index_id)
    assert isinstance(manifest, IndexManifest)
    assert manifest.index_id == index_id


def test_reader_rejects_tmp_and_verifying(tmp_path: Path) -> None:
    tmp_name = ".tmp-idx_" + "a" * 16 + "-abcd1234"
    (tmp_path / tmp_name).mkdir()
    with pytest.raises(IndexUnavailableError) as exc_info:
        read_index_manifest(tmp_path, tmp_name)
    assert exc_info.value.reason == "index_missing"
    assert exc_info.value.detail == "not_a_published_index"
    verifying_id = "idx_" + "b" * 16
    _write_index(tmp_path, verifying_id, status="verifying")
    with pytest.raises(IndexUnavailableError) as exc_info:
        read_index_manifest(tmp_path, verifying_id)
    assert exc_info.value.reason == "index_corrupt"
    assert exc_info.value.detail == "status_not_completed"
    with pytest.raises(IndexUnavailableError) as exc_info:
        read_index_manifest(tmp_path, "idx_" + "c" * 16)
    assert exc_info.value.reason == "index_missing"


def test_dir_name_mismatch(tmp_path: Path) -> None:
    index_id = "idx_" + "a" * 16
    directory = _write_index(tmp_path, index_id)
    manifest = json.loads((directory / MANIFEST_FILE).read_text(encoding="utf-8"))
    manifest["index_id"] = "idx_" + "d" * 16
    (directory / MANIFEST_FILE).write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(IndexUnavailableError) as exc_info:
        read_index_manifest(tmp_path, index_id)
    assert exc_info.value.reason == "index_corrupt"


def test_read_active_index(tmp_path: Path) -> None:
    assert read_active_index(tmp_path) is None
    index_id = "idx_" + "a" * 16
    (tmp_path / ACTIVE_FILE).write_text(
        json.dumps(
            {
                "schema_version": "rag-active/1.0",
                "index_id": index_id,
                "activated_at": "2026-02-02T00:00:00Z",
                "activated_by": None,
                "note": None,
                "previous_index_id": None,
            }
        ),
        encoding="utf-8",
    )
    assert read_active_index(tmp_path) == index_id
    pinned = "idx_" + "e" * 16
    assert read_active_index(tmp_path, pinned) == pinned
    pointer = ActivePointer(
        index_id=index_id,
        activated_at="2026-02-02T00:00:00Z",
        activated_by=None,
        note=None,
        previous_index_id=None,
    )
    assert pointer.index_id == index_id
    (tmp_path / ACTIVE_FILE).write_text("{not json", encoding="utf-8")
    with pytest.raises(IndexUnavailableError) as exc_info:
        read_active_index(tmp_path)
    assert exc_info.value.reason == "index_corrupt"


def test_list_indexes_completed_newest_first(tmp_path: Path) -> None:
    old_id = "idx_" + "a" * 16
    new_id = "idx_" + "b" * 16
    _write_index(tmp_path, old_id, created_at="2026-01-01T00:00:00Z")
    _write_index(tmp_path, new_id, created_at="2026-03-01T00:00:00Z")
    _write_index(tmp_path, "idx_" + "c" * 16, status="verifying")
    (tmp_path / (".tmp-idx_" + "d" * 16 + "-abcd1234")).mkdir()
    (tmp_path / (".lock-idx_" + "e" * 16)).write_text("", encoding="utf-8")
    found = list_indexes(tmp_path)
    assert [manifest.index_id for manifest in found] == [new_id, old_id]
    assert list_indexes(tmp_path / "absent") == []


def test_read_chunk_lru_and_missing(tmp_path: Path) -> None:
    _chunk_offset_map.cache_clear()
    index_id = "idx_" + "a" * 16
    directory = _write_index(tmp_path, index_id, texts=(TEXT_A, TEXT_B))
    chunk_id = compute_chunk_id(SOURCE_ID, ["Section A"], TEXT_A)
    first = read_chunk(directory, chunk_id)
    assert first is not None
    assert first.text == TEXT_A
    assert first.chunk_id == chunk_id
    before = _chunk_offset_map.cache_info()
    second = read_chunk(directory, chunk_id)
    assert second is not None and second.text == TEXT_A
    assert _chunk_offset_map.cache_info().hits == before.hits + 1
    assert read_chunk(directory, "chk_" + "f" * 16) is None
    chunks_path = directory / CHUNKS_FILE
    stat = os.stat(chunks_path)
    os.utime(chunks_path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    misses = _chunk_offset_map.cache_info().misses
    third = read_chunk(directory, chunk_id)
    assert third is not None and third.text == TEXT_A
    assert _chunk_offset_map.cache_info().misses == misses + 1


def test_iter_chunk_rows_and_snapshot(tmp_path: Path) -> None:
    index_id = "idx_" + "a" * 16
    directory = _write_index(tmp_path, index_id, texts=(TEXT_A, TEXT_B))
    rows = list(iter_chunk_rows(directory))
    assert [row.text for row in rows] == [TEXT_A, TEXT_B]
    snapshot = read_sources_snapshot(directory)
    assert isinstance(snapshot, SourcesSnapshot)
    assert snapshot.corpus_id == "synthetic_kb"
    assert snapshot.sources[SOURCE_ID].source_sha256 == SOURCE_SHA


def test_load_vectors_readonly_f4(tmp_path: Path) -> None:
    index_id = "idx_" + "a" * 16
    directory = _write_index(tmp_path, index_id, texts=(TEXT_A, TEXT_B))
    vectors = load_vectors(directory)
    assert vectors.dtype == np.dtype("<f4")
    assert vectors.shape == (2, 4)
    assert not vectors.flags.writeable
    np.save(directory / VECTORS_FILE, np.array({"a": 1}, dtype=object), allow_pickle=True)
    with pytest.raises(ValueError):
        load_vectors(directory)
