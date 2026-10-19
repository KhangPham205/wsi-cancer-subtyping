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


# --------------------------------------------------------------------------- Task 2


def _copy_index(src: Path, dest: Path) -> None:
    import shutil

    shutil.copytree(src, dest)


def _rewrite_manifest(index_dir: Path, mutate) -> None:
    path = index_dir / "index_manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def test_public_reader_rejects_tmp_and_verifying(built, tmp_path: Path) -> None:
    """A `.tmp-*` dir and a `verifying` manifest are refused on every public path."""
    from wsi_ai.knowledge.index_files import list_indexes, read_index_manifest
    from wsi_ai.knowledge.index_store import verify_index

    root = tmp_path / "indexes"
    root.mkdir()
    staging = root / f".tmp-{built.index_id}-1234abcd"
    _copy_index(built.indexes_dir / built.index_id, staging)
    other_id = built.index_id[:-1] + ("0" if built.index_id[-1] != "0" else "1")
    verifying = root / other_id
    _copy_index(built.indexes_dir / built.index_id, verifying)
    _rewrite_manifest(verifying, lambda data: data.update(status="verifying"))

    environ = _synthetic_environ()
    for bad_id in (staging.name, other_id):
        with pytest.raises(IndexUnavailableError):
            open_verified_index(root, bad_id, knowledge_dir=built.knowledge_dir, environ=environ)
        with pytest.raises(IndexUnavailableError):
            read_index_manifest(root, bad_id)
    report_tmp = verify_index(staging, knowledge_dir=built.knowledge_dir, environ=environ)
    assert report_tmp.ok is False
    assert [(failure.check, failure.reason) for failure in report_tmp.errors] == [
        (1, "index_missing")
    ]
    report_verifying = verify_index(
        verifying, knowledge_dir=built.knowledge_dir, environ=environ
    )
    assert report_verifying.ok is False
    assert [(failure.check, failure.reason) for failure in report_verifying.errors] == [
        (2, "index_corrupt")
    ]
    assert report_verifying.errors[0].detail == "status_not_completed"
    assert list_indexes(root) == []


def test_verify_index_collects_all_errors(built, tmp_path: Path) -> None:
    """Two planted faults give two errors in check order, never `ok`."""
    from wsi_ai.knowledge.index_store import verify_index

    import shutil

    target = tmp_path / "indexes" / built.index_id
    target.parent.mkdir(parents=True)
    shutil.copytree(built.indexes_dir / built.index_id, target)
    _rewrite_manifest(target, lambda data: data.update(textnorm_version="0.0-test"))
    with open(target / "chunks.jsonl", "ab") as handle:
        handle.write(b"\n")
    report = verify_index(
        target, knowledge_dir=built.knowledge_dir, environ=_synthetic_environ()
    )
    assert report.ok is False
    assert [(failure.check, failure.reason) for failure in report.errors] == [
        (4, "schema_unsupported"),
        (5, "index_corrupt"),
    ]


def test_staged_and_public_share_check_functions(built, tmp_path: Path) -> None:
    """Staged and public paths run the same check function objects in order."""
    import shutil

    from wsi_ai.knowledge._index_checks import verify_staged_index
    from wsi_ai.knowledge import index_store
    from wsi_ai.knowledge.registry import load_registry

    assert index_store.SHARED_CHECKS is _checks.SHARED_CHECKS

    staging = tmp_path / "stage" / f".tmp-{built.index_id}-1234abcd"
    staging.parent.mkdir(parents=True)
    shutil.copytree(built.indexes_dir / built.index_id, staging)
    _rewrite_manifest(staging, lambda data: data.update(status="verifying"))
    registry = load_registry(built.knowledge_dir, allow_fixtures=True)
    kwargs = {
        "registry": registry,
        "embedder_spec": EMBEDDER_SPECS["fake:hash-v1"],
        "environ": _synthetic_environ(),
    }
    clean = verify_staged_index(staging, built.index_id, **kwargs)
    assert clean.ok is True
    with open(staging / "chunks.jsonl", "ab") as handle:
        handle.write(b"\n")
    staged = verify_staged_index(staging, built.index_id, **kwargs)
    assert staged.ok is False
    assert [(failure.check, failure.reason) for failure in staged.errors] == [
        (5, "index_corrupt")
    ]

    published = tmp_path / "indexes" / built.index_id
    published.parent.mkdir(parents=True)
    shutil.copytree(built.indexes_dir / built.index_id, published)
    with open(published / "chunks.jsonl", "ab") as handle:
        handle.write(b"\n")
    with pytest.raises(IndexUnavailableError) as exc_info:
        open_verified_index(
            published.parent,
            built.index_id,
            knowledge_dir=built.knowledge_dir,
            environ=_synthetic_environ(),
        )
    assert exc_info.value.reason == staged.errors[0].reason == "index_corrupt"


def test_detail_codes_diagnostic_only() -> None:
    """`.detail` never changes the exception class or the reason (D-39)."""
    from wsi_ai.knowledge.errors import (
        EmbedderUnavailableError,
        IndexIncompatibleError,
        error_payload,
        exit_code_for,
    )
    from wsi_ai.knowledge._index_checks import CheckFailure
    from wsi_ai.knowledge.index_store import _raise_for_check

    cases = [
        (IndexUnavailableError, "index_missing"),
        (IndexUnavailableError, "index_corrupt"),
        (IndexUnavailableError, "registry_missing"),
        (IndexIncompatibleError, "schema_unsupported"),
        (IndexIncompatibleError, "alias_collision"),
        (IndexIncompatibleError, "synthetic_refused"),
        (IndexIncompatibleError, "embedder_mismatch"),
        (IndexIncompatibleError, "embedder_missing"),
        (EmbedderUnavailableError, "unreachable"),
    ]
    for cls, reason in cases:
        first = cls("the field failed its check", reason=reason, detail="detail_a")
        second = cls("the field failed its check", reason=reason, detail="detail_b")
        assert type(first) is type(second) is cls
        assert first.reason == second.reason == reason
        assert error_payload(first)["code"] == error_payload(second)["code"]
        assert exit_code_for(first) == exit_code_for(second)
    for check, reason in ((8, "alias_collision"), (5, "index_corrupt")):
        with pytest.raises(IndexUnavailableError if "corrupt" in reason else IndexIncompatibleError) as left:
            _raise_for_check(CheckFailure(check, reason, "detail_a"))
        with pytest.raises(type(left.value)) as right:
            _raise_for_check(CheckFailure(check, reason, "detail_b"))
        assert left.value.reason == right.value.reason == reason
