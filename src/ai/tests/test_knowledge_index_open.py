"""The public verified opener and its failure matrix (KB-05, D-39, XR-10).

Tracer (Task 1): :func:`open_verified_index` on a synthetic build returns a
verified :class:`OpenedRagIndex` with read-only vectors; the D-39 signature is
pinned; resolution is explicit > pinned > active with no fallback.
Task 2: check-by-check mapping, the collect-all :func:`verify_index` and the
shared-function proof.  Task 3: the ``INDEX_CORRUPTION_CASES`` matrix through
both public entry points.

Everything here builds on tmp roots via :func:`build_synthetic_index`; the
R-40 session guard forbids touching the real ``data/knowledge/`` tree.
"""

from __future__ import annotations

import inspect
import json
import os
from pathlib import Path

import pytest

from wsi_ai.knowledge import _index_checks as _checks
from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, FakeHashEmbedder
from wsi_ai.knowledge.errors import IndexUnavailableError
from wsi_ai.knowledge.index_files import ACTIVE_FILE
from wsi_ai.knowledge.index_store import OpenedRagIndex, open_verified_index
from wsi_ai.knowledge.testing.synthetic import build_synthetic_index

MISSING_ID = "idx_0000000000000000"


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory):
    """One synthetic index shared by every test in this module."""
    return build_synthetic_index(tmp_path_factory.mktemp("kb"))


def _synthetic_environ() -> dict[str, str]:
    return {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}


def _fake_embedder(environ):
    return FakeHashEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ)


def _write_active(indexes_dir: Path, index_id: str) -> None:
    (indexes_dir / ACTIVE_FILE).write_text(
        json.dumps(
            {
                "schema_version": "rag-active/1.0",
                "index_id": index_id,
                "activated_at": "2026-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )


# --------------------------------------------------------------------------- Task 1


def test_open_synthetic_index(built, tmp_path: Path) -> None:
    """The tracer: a synthetic build opens verified with read-only vectors."""
    import shutil

    indexes = tmp_path / "indexes"
    shutil.copytree(built.indexes_dir, indexes)
    knowledge = tmp_path / "knowledge"
    shutil.copytree(built.knowledge_dir, knowledge)
    environ = _synthetic_environ()
    opened = open_verified_index(
        indexes,
        built.index_id,
        knowledge_dir=knowledge,
        environ=environ,
        embedder=_fake_embedder(environ),
    )
    assert isinstance(opened, OpenedRagIndex)
    assert opened.verified is True
    assert opened.embedder_verified is True
    assert opened.synthetic is True
    assert opened.index_id == built.index_id
    assert opened.index_dir == indexes / built.index_id
    assert opened.manifest.index_id == built.index_id
    assert len(opened.chunks) == opened.manifest.counts["n_chunks"] > 0
    from wsi_ai.knowledge.index_files import iter_chunk_rows

    assert [chunk.chunk_id for chunk in opened.chunks] == [
        chunk.chunk_id for chunk in iter_chunk_rows(indexes / built.index_id)
    ]
    assert opened.by_chunk_id == {
        chunk.chunk_id: pos for pos, chunk in enumerate(opened.chunks)
    }
    assert opened.vectors is not None
    assert opened.vectors.flags.writeable is False
    assert opened.vectors.shape[0] == len(opened.chunks)
    assert opened.kg is not None
    assert opened.kg.kg_version == opened.manifest.kg_version
    assert opened.sources_snapshot is not None
    assert opened.live_registry is not None
    assert opened.revoked_sources == ()
    assert opened.open_ms >= 0.0


def test_open_verified_index_signature_pinned() -> None:
    """The D-39 opener signature, pinned by ``inspect.signature`` (XR-04)."""
    params = inspect.signature(open_verified_index).parameters
    assert list(params) == [
        "indexes_dir",
        "index_id",
        "knowledge_dir",
        "pinned_index_id",
        "embedder",
        "load_vectors",
        "environ",
    ]
    assert params["indexes_dir"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert params["indexes_dir"].default is inspect.Parameter.empty
    assert params["index_id"].default is None
    for name in ("knowledge_dir", "pinned_index_id", "embedder", "load_vectors", "environ"):
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY, name
    assert params["knowledge_dir"].default is inspect.Parameter.empty
    assert params["pinned_index_id"].default is None
    assert params["embedder"].default is None
    assert params["load_vectors"].default is True
    assert params["environ"].default is None


def test_resolution_order_explicit_pin_active(built, tmp_path: Path) -> None:
    """Explicit ``index_id`` beats the pin, which beats ``active.json``."""
    import shutil

    indexes = tmp_path / "indexes"
    shutil.copytree(built.indexes_dir, indexes)
    knowledge = tmp_path / "knowledge"
    shutil.copytree(built.knowledge_dir, knowledge)
    environ = _synthetic_environ()
    _write_active(indexes, MISSING_ID)

    kwargs = {"knowledge_dir": knowledge, "environ": environ}
    assert (
        open_verified_index(indexes, built.index_id, pinned_index_id=MISSING_ID, **kwargs)
    ).index_id == built.index_id
    assert (
        open_verified_index(indexes, pinned_index_id=built.index_id, **kwargs)
    ).index_id == built.index_id
    _write_active(indexes, built.index_id)
    assert open_verified_index(indexes, **kwargs).index_id == built.index_id
    with pytest.raises(IndexUnavailableError) as exc_info:
        open_verified_index(indexes, MISSING_ID, pinned_index_id=built.index_id, **kwargs)
    assert exc_info.value.reason == "index_missing"


def test_no_fallback_to_other_index(built, tmp_path: Path) -> None:
    """A requested id that cannot open never falls back to another index."""
    import shutil

    indexes = tmp_path / "indexes"
    shutil.copytree(built.indexes_dir, indexes)
    knowledge = tmp_path / "knowledge"
    shutil.copytree(built.knowledge_dir, knowledge)
    environ = _synthetic_environ()
    _write_active(indexes, built.index_id)

    with pytest.raises(IndexUnavailableError) as exc_info:
        open_verified_index(indexes, MISSING_ID, knowledge_dir=knowledge, environ=environ)
    assert exc_info.value.reason == "index_missing"
    (indexes / ACTIVE_FILE).unlink()
    with pytest.raises(IndexUnavailableError) as exc_info:
        open_verified_index(indexes, knowledge_dir=knowledge, environ=environ)
    assert exc_info.value.reason == "index_missing"


def test_returns_readonly_vectors_and_row_hashes(built) -> None:
    """Row shas match the file lines; ``load_vectors=False`` gives None."""
    from wsi_ai.knowledge.canonical import sha256_hex

    environ = _synthetic_environ()
    opened = open_verified_index(
        built.indexes_dir,
        built.index_id,
        knowledge_dir=built.knowledge_dir,
        environ=environ,
        embedder=_fake_embedder(environ),
    )
    raw = (built.indexes_dir / built.index_id / "chunks.jsonl").read_bytes()
    lines = [line for line in raw.splitlines() if line.strip()]
    assert len(opened.row_sha256) == len(lines) == len(opened.chunks)
    for digest, line in zip(opened.row_sha256, lines):
        assert digest == sha256_hex(line)
    assert opened.vectors.flags.writeable is False
    skipped = open_verified_index(
        built.indexes_dir,
        built.index_id,
        knowledge_dir=built.knowledge_dir,
        environ=environ,
        load_vectors=False,
    )
    assert skipped.vectors is None
    assert skipped.embedder_verified is False
    assert skipped.verified is True
