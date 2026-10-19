"""Index builder tracer: synthetic corpus to published, audited index (KB-05, 11-23 Task 1).

A synthetic corpus becomes an immutable, audited, publicly verified index in
one :func:`build_synthetic_index` call; a second build no-ops without
embedding; two roots give the same ``idx_`` and byte-identical content files;
no index file carries an absolute path or the build's tmp root.
"""

from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path

import pytest

from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, FakeHashEmbedder
from wsi_ai.knowledge.index_build import BuildRequest, build_index
from wsi_ai.knowledge.index_store import verify_index
from wsi_ai.knowledge.settings import KnowledgeSettings
from wsi_ai.knowledge.testing.synthetic import build_synthetic_index
from wsi_ai.runtime.paths import assert_no_absolute_paths

#: The five content files that must be byte-identical across roots (D-36; the
#: manifest carries ``created_at``/durations, so it is excluded by design).
BYTE_IDENTICAL_FILES = (
    "chunks.jsonl",
    "vectors.npy",
    "kg.json",
    "sources.json",
    "corpus_report.json",
)


def _synthetic_environ() -> dict[str, str]:
    return {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}


class _CountingEmbedder(FakeHashEmbedder):
    """Fake embedder counting ``embed_documents`` calls (rebuild-noop proof)."""

    def __init__(self, spec, environ) -> None:
        super().__init__(spec, environ)
        self.calls = 0

    def embed_documents(self, texts, *, final_keep_alive=None):
        self.calls += 1
        return super().embed_documents(texts, final_keep_alive=final_keep_alive)


def _request_for(built, *, environ, embedder=None) -> BuildRequest:
    settings = KnowledgeSettings.from_env(environ)
    settings = dataclasses.replace(
        settings,
        knowledge_dir=built.knowledge_dir,
        knowledge_data_dir=built.knowledge_data_dir,
        indexes_dir=built.indexes_dir,
    )
    if embedder is None:
        embedder = FakeHashEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ)
    return BuildRequest(
        settings=settings,
        embedder=embedder,
        device="cpu",
        batch_size=1,
        raw_dirs=(built.knowledge_data_dir / "raw",),
        normalized_dir=built.knowledge_data_dir / "normalized",
        indexes_dir=built.indexes_dir,
        gpu_lease=False,
        environ=environ,
    )


def test_build_synthetic_all_files_and_audits(tmp_path: Path) -> None:
    """One call publishes six files, a completed synthetic manifest, passing audits."""
    built = build_synthetic_index(tmp_path / "kb")
    assert built.build.status == "built"
    final = built.indexes_dir / built.index_id
    names = sorted(path.name for path in final.iterdir())
    assert names == [
        "chunks.jsonl",
        "corpus_report.json",
        "index_manifest.json",
        "kg.json",
        "sources.json",
        "vectors.npy",
    ]
    manifest = json.loads((final / "index_manifest.json").read_bytes())
    assert manifest["status"] == "completed"
    assert manifest["synthetic"] is True
    assert manifest["index_id"] == built.index_id == final.name
    assert manifest["vectors_id"] == built.build.vectors_id
    assert sorted(manifest["files"]) == [
        "chunks.jsonl",
        "corpus_report.json",
        "kg.json",
        "sources.json",
        "vectors.npy",
    ]
    for name, expected in manifest["files"].items():
        import hashlib

        assert hashlib.sha256((final / name).read_bytes()).hexdigest() == expected
    assert manifest["audits"]["passed"] is True
    assert built.build.summary["published_verified"] is True
    assert built.build.summary["audits"] == {"passed": True, "failed": []}
    assert not (built.indexes_dir / "active.json").exists()


def test_rebuild_noop_same_idx(tmp_path: Path) -> None:
    """A second build returns ``already_built`` with the same ``idx_`` and no embed call."""
    built = build_synthetic_index(tmp_path / "kb")
    environ = _synthetic_environ()
    counting = _CountingEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ)
    second = build_index(_request_for(built, environ=environ, embedder=counting))
    assert second.status == "already_built"
    assert second.index_id == built.index_id
    assert second.vectors_id == built.build.vectors_id
    assert counting.calls == 0


def test_two_roots_byte_identical_files(tmp_path: Path) -> None:
    """Two roots give the same ``idx_`` and byte-identical content files."""
    first = build_synthetic_index(tmp_path / "root-a")
    second = build_synthetic_index(tmp_path / "root-b")
    assert first.index_id == second.index_id
    for name in BYTE_IDENTICAL_FILES:
        left = (first.indexes_dir / first.index_id / name).read_bytes()
        right = (second.indexes_dir / second.index_id / name).read_bytes()
        assert left == right, name


def test_no_paths_in_index_files(tmp_path: Path) -> None:
    """No index file holds an absolute path or the build tmp root."""
    root = tmp_path / "kb"
    built = build_synthetic_index(root)
    final = built.indexes_dir / built.index_id
    root_token = str(root).encode()
    for path in sorted(final.iterdir()):
        assert root_token not in path.read_bytes(), path.name
    for name in ("index_manifest.json", "sources.json", "corpus_report.json"):
        assert_no_absolute_paths(
            json.loads((final / name).read_bytes()), where=f"index:{name}"
        )
    report = verify_index(final, knowledge_dir=built.knowledge_dir, environ=_synthetic_environ())
    assert report.ok is True
