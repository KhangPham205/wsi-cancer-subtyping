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


# --------------------------------------------------------------------------- Task 2


def _prepare_only(root: Path, environ: dict[str, str]):
    """Prepare the synthetic tree and build a matching request without building."""
    from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge

    prepped = prepare_synthetic_knowledge(root / "kb")
    settings = KnowledgeSettings.from_env(environ)
    settings = dataclasses.replace(
        settings,
        knowledge_dir=prepped.knowledge_dir,
        knowledge_data_dir=prepped.knowledge_data_dir,
        indexes_dir=prepped.knowledge_dir.parent / "indexes",
    )
    request = BuildRequest(
        settings=settings,
        embedder_key="fake:hash-v1",
        device="cpu",
        batch_size=1,
        raw_dirs=(prepped.raw_root,),
        normalized_dir=prepped.knowledge_data_dir / "normalized",
        indexes_dir=prepped.knowledge_dir.parent / "indexes",
        gpu_lease=False,
        environ=environ,
    )
    return prepped, request


def test_staged_verify_runs_before_completed_and_publish(tmp_path: Path) -> None:
    """Spies prove the XR-06 order and that the public verifier never sees tmp."""
    import unittest.mock as mock

    import wsi_ai.knowledge.index_build as build_mod

    prepped, request = _prepare_only(tmp_path, _synthetic_environ())
    events: list[str] = []

    def _checkpoint(stage: str) -> None:
        events.append(f"checkpoint:{stage}")
        if stage == "files_written":
            tmp_dirs = sorted(request.indexes_dir.glob(".tmp-*"))
            assert len(tmp_dirs) == 1
            manifest = json.loads((tmp_dirs[0] / "index_manifest.json").read_bytes())
            assert manifest["status"] == "verifying"

    real_staged = build_mod.verify_staged_index
    real_audits = build_mod.run_audits
    real_verify = build_mod.verify_index

    def _staged(*args, **kwargs):
        assert Path(args[0]).name.startswith(".tmp-")
        events.append("verify_staged_index")
        return real_staged(*args, **kwargs)

    def _audits(*args, **kwargs):
        events.append("run_audits")
        return real_audits(*args, **kwargs)

    def _verify(index_dir, **kwargs):
        events.append(f"public_verify:{Path(index_dir).name}")
        assert not Path(index_dir).name.startswith(".tmp-")
        return real_verify(index_dir, **kwargs)

    with (
        mock.patch.object(build_mod, "_publish_checkpoint", side_effect=_checkpoint),
        mock.patch.object(build_mod, "verify_staged_index", side_effect=_staged),
        mock.patch.object(build_mod, "run_audits", side_effect=_audits),
        mock.patch.object(build_mod, "verify_index", side_effect=_verify),
    ):
        result = build_index(request)
    assert result.status == "built"
    assert events == [
        "checkpoint:files_written",
        "verify_staged_index",
        "checkpoint:staged_verified",
        "run_audits",
        "checkpoint:audits_passed",
        "checkpoint:completed_written",
        f"public_verify:{result.index_id}",
    ]


def test_publicly_readable_only_after_rename(tmp_path: Path) -> None:
    """At ``completed_written`` the index is still unpublished; after, it opens."""
    import unittest.mock as mock

    import wsi_ai.knowledge.index_build as build_mod
    from wsi_ai.knowledge.errors import IndexUnavailableError
    from wsi_ai.knowledge.index_build import plan_build
    from wsi_ai.knowledge.index_files import read_index_manifest

    prepped, request = _prepare_only(tmp_path, _synthetic_environ())
    expected = plan_build(request).index_id
    seen: dict[str, bool] = {}

    def _checkpoint(stage: str) -> None:
        if stage != "completed_written":
            return
        with pytest.raises(IndexUnavailableError) as exc_info:
            read_index_manifest(request.indexes_dir, expected)
        assert exc_info.value.reason == "index_missing"
        report = verify_index(request.indexes_dir / expected, environ=_synthetic_environ())
        assert report.ok is False
        assert report.errors[0].check == 1
        assert report.errors[0].reason == "index_missing"
        seen["gated"] = True

    with mock.patch.object(build_mod, "_publish_checkpoint", side_effect=_checkpoint):
        result = build_index(request)
    assert seen.get("gated") is True
    assert result.index_id == expected
    assert read_index_manifest(request.indexes_dir, expected).status == "completed"
    assert verify_index(
        request.indexes_dir / expected,
        knowledge_dir=prepped.knowledge_dir,
        environ=_synthetic_environ(),
    ).ok is True


@pytest.mark.parametrize("keep_failed_tmp", [False, True])
def test_staged_verify_failure_removes_tmp_exit_3(tmp_path: Path, keep_failed_tmp: bool) -> None:
    """A tampered staged file fails ``staged_verify_failed:index_corrupt`` (exit 3)."""
    import unittest.mock as mock

    import wsi_ai.knowledge.index_build as build_mod
    from wsi_ai.knowledge.errors import IndexBuildError
    from wsi_ai.knowledge.index_build import BuildRequest

    prepped, request = _prepare_only(tmp_path, _synthetic_environ())
    request = dataclasses.replace(request, keep_failed_tmp=keep_failed_tmp)

    def _checkpoint(stage: str) -> None:
        if stage != "files_written":
            return
        (tmp_dir,) = sorted(request.indexes_dir.glob(".tmp-*"))
        target = tmp_dir / "chunks.jsonl"
        target.write_bytes(target.read_bytes() + b"X")

    with mock.patch.object(build_mod, "_publish_checkpoint", side_effect=_checkpoint):
        with pytest.raises(IndexBuildError) as exc_info:
            build_index(request)
    assert exc_info.value.reason == "staged_verify_failed:index_corrupt"
    assert exc_info.value.exit_code == 3
    leftovers = sorted(request.indexes_dir.glob(".tmp-*"))
    assert (len(leftovers) == 1) is keep_failed_tmp
    assert list(request.indexes_dir.glob("idx_*")) == []


def test_audit_failure_removes_tmp(tmp_path: Path) -> None:
    """A planted dose chunk fails ``audit_failed:dosage_chunks`` with tmp removed."""
    import unittest.mock as mock

    import wsi_ai.knowledge.index_build as build_mod
    from wsi_ai.knowledge.errors import IndexBuildError

    prepped, request = _prepare_only(tmp_path, _synthetic_environ())
    real_audits = build_mod.run_audits

    def _poisoned(inputs, **kwargs):
        rows = list(inputs.chunks)
        victim = rows[0].model_copy(update={"text": rows[0].text + " AUC 5"})
        poisoned = dataclasses.replace(inputs, chunks=[victim, *rows[1:]])
        return real_audits(poisoned, **kwargs)

    with mock.patch.object(build_mod, "run_audits", side_effect=_poisoned):
        with pytest.raises(IndexBuildError) as exc_info:
            build_index(request)
    assert exc_info.value.reason == "audit_failed:dosage_chunks"
    assert exc_info.value.exit_code == 3
    assert list(request.indexes_dir.glob(".tmp-*")) == []
    assert list(request.indexes_dir.glob("idx_*")) == []


def test_staged_validator_rejects_completed_manifest(tmp_path: Path) -> None:
    """The staged validator never accepts a ``completed`` manifest."""
    import shutil

    from wsi_ai.knowledge._index_checks import verify_staged_index
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS
    from wsi_ai.knowledge.registry import load_registry

    built = build_synthetic_index(tmp_path / "kb")
    staging = tmp_path / "stage" / f".tmp-{built.index_id}-1234abcd"
    staging.parent.mkdir(parents=True)
    shutil.copytree(built.indexes_dir / built.index_id, staging)
    registry = load_registry(built.knowledge_dir, allow_fixtures=True)
    report = verify_staged_index(
        staging,
        built.index_id,
        registry=registry,
        embedder_spec=EMBEDDER_SPECS["fake:hash-v1"],
        environ=_synthetic_environ(),
    )
    assert report.ok is False
    assert [(failure.check, failure.reason, failure.detail) for failure in report.errors] == [
        (2, "index_corrupt", "staging_state")
    ]


def test_staged_validator_rejects_wrong_name(tmp_path: Path) -> None:
    """The staged validator refuses published names and mismatched ids."""
    from wsi_ai.knowledge._index_checks import verify_staged_index
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS
    from wsi_ai.knowledge.registry import load_registry

    built = build_synthetic_index(tmp_path / "kb")
    registry = load_registry(built.knowledge_dir, allow_fixtures=True)
    kwargs = {
        "registry": registry,
        "embedder_spec": EMBEDDER_SPECS["fake:hash-v1"],
        "environ": _synthetic_environ(),
    }
    published = verify_staged_index(built.indexes_dir / built.index_id, built.index_id, **kwargs)
    assert published.ok is False
    assert [(failure.check, failure.reason) for failure in published.errors] == [
        (1, "index_corrupt")
    ]
    foreign = verify_staged_index(
        built.indexes_dir / built.index_id, "idx_0000000000000000", **kwargs
    )
    assert foreign.ok is False
    assert [(failure.check, failure.reason) for failure in foreign.errors] == [
        (1, "index_corrupt")
    ]


def test_staged_validator_is_private() -> None:
    """Only the builder and store import ``_index_checks``; only the builder names the validator."""
    import ast

    from wsi_ai.knowledge import index_store

    repo = Path(__file__).resolve().parents[3]
    wsi_root = repo / "src" / "ai" / "wsi_ai"
    app_root = repo / "src" / "backend" / "app"
    importers: set[str] = set()
    namers: set[str] = set()
    for base in (wsi_root, app_root):
        for path in sorted(base.rglob("*.py")):
            tree = ast.parse(path.read_bytes(), filename=str(path))
            rel = path.relative_to(repo).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                    "wsi_ai.knowledge._index_checks"
                ):
                    importers.add(rel)
                elif isinstance(node, ast.Name) and node.id == "verify_staged_index":
                    if rel != "src/ai/wsi_ai/knowledge/_index_checks.py":
                        namers.add(rel)
                elif isinstance(node, ast.Attribute) and node.attr == "verify_staged_index":
                    namers.add(rel)
    assert importers == {
        "src/ai/wsi_ai/knowledge/index_build.py",
        "src/ai/wsi_ai/knowledge/index_store.py",
    }
    assert namers == {"src/ai/wsi_ai/knowledge/index_build.py"}
    assert not hasattr(index_store, "verify_staged_index")
    import wsi_ai.knowledge as knowledge_pkg

    assert not hasattr(knowledge_pkg, "verify_staged_index")


# --------------------------------------------------------------------------- Task 3


def test_fixture_sources_need_switch(tmp_path: Path) -> None:
    """Without ``WSI_ALLOW_SYNTHETIC_CORPUS`` the synthetic tree refuses ``synthetic_refused``."""
    from wsi_ai.knowledge.errors import IndexIncompatibleError

    prepped, _ = _prepare_only(tmp_path, _synthetic_environ())
    settings = KnowledgeSettings.from_env({})
    settings = dataclasses.replace(
        settings,
        knowledge_dir=prepped.knowledge_dir,
        knowledge_data_dir=prepped.knowledge_data_dir,
        indexes_dir=prepped.knowledge_dir.parent / "indexes",
    )
    request = BuildRequest(
        settings=settings,
        embedder_key="fake:hash-v1",
        device="cpu",
        raw_dirs=(prepped.raw_root,),
        normalized_dir=prepped.knowledge_data_dir / "normalized",
        indexes_dir=prepped.knowledge_dir.parent / "indexes",
        gpu_lease=False,
        environ={},
    )
    with pytest.raises(IndexIncompatibleError) as exc_info:
        build_index(request)
    assert exc_info.value.reason == "synthetic_refused"
    assert exc_info.value.exit_code == 2


def test_dose_fixture_zero_dose_chunks(tmp_path: Path) -> None:
    """The synthetic dose paragraphs never reach ``chunks.jsonl``."""
    from wsi_ai.knowledge.dosage import scan_dosage

    built = build_synthetic_index(tmp_path / "kb")
    rows = (built.indexes_dir / built.index_id / "chunks.jsonl").read_bytes().decode("utf-8")
    assert "500 mg" not in rows
    assert "liều 500 mg" not in rows
    for line in rows.splitlines():
        text = json.loads(line)["text"]
        assert scan_dosage(text) is None


def test_raw_sha_mismatch_refused(tmp_path: Path) -> None:
    """A tampered raw refuses ``raw_sha_mismatch`` (exit 3) with no index writes."""
    from wsi_ai.knowledge.errors import RawIntegrityError

    prepped, request = _prepare_only(tmp_path, _synthetic_environ())
    target = prepped.raw_root / "synthetic_html_guideline_a" / "2026-01-01" / "page.html"
    target.write_bytes(target.read_bytes() + b"tampered")
    with pytest.raises(RawIntegrityError) as exc_info:
        build_index(request)
    assert exc_info.value.reason == "raw_sha_mismatch"
    assert exc_info.value.exit_code == 3
    assert list(request.indexes_dir.glob("idx_*")) == []
    assert list(request.indexes_dir.glob(".tmp-*")) == []


def test_index_exists_invalid_refused(tmp_path: Path) -> None:
    """A corrupted published index refuses rebuild with ``index_exists_invalid`` (exit 2)."""
    from wsi_ai.knowledge.errors import IndexBuildError

    built = build_synthetic_index(tmp_path / "kb")
    final = built.indexes_dir / built.index_id
    target = final / "chunks.jsonl"
    target.write_bytes(target.read_bytes() + b"X")
    before = {path.name: path.read_bytes() for path in final.iterdir()}
    environ = _synthetic_environ()
    counting = _CountingEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ)
    with pytest.raises(IndexBuildError) as exc_info:
        build_index(_request_for(built, environ=environ, embedder=counting))
    assert exc_info.value.reason == "index_exists_invalid"
    assert exc_info.value.exit_code == 2
    assert counting.calls == 0
    assert {path.name: path.read_bytes() for path in final.iterdir()} == before


def test_empty_final_dir_not_replaced(tmp_path: Path) -> None:
    """An empty ``idx_`` directory blocks publish: never silently replaced."""
    import unittest.mock as mock

    import wsi_ai.knowledge.index_build as build_mod
    from wsi_ai.knowledge.errors import IndexBuildError
    from wsi_ai.knowledge.index_build import plan_build

    prepped, request = _prepare_only(tmp_path, _synthetic_environ())
    planned = plan_build(request)
    hollow = request.indexes_dir / planned.index_id
    hollow.mkdir(parents=True)
    renames: list[tuple[str, str]] = []
    real_rename = build_mod.os.rename

    def _spy_rename(source, target, *args, **kwargs):
        renames.append((str(source), str(target)))
        return real_rename(source, target, *args, **kwargs)

    with mock.patch.object(build_mod.os, "rename", side_effect=_spy_rename):
        with pytest.raises(IndexBuildError) as exc_info:
            build_index(request)
    assert exc_info.value.reason == "index_exists_invalid"
    assert list(hollow.iterdir()) == []
    assert not any(target == str(hollow) for _, target in renames)


def test_lock_busy_exit_4(tmp_path: Path) -> None:
    """A held per-index lock refuses with ``lock_busy`` (exit 4)."""
    from wsi_ai.knowledge.errors import IndexBuildError
    from wsi_ai.knowledge.index_build import plan_build
    from wsi_ai.runtime.filelock import FileLock

    prepped, request = _prepare_only(tmp_path, _synthetic_environ())
    planned = plan_build(request)
    request.indexes_dir.mkdir(parents=True, exist_ok=True)
    lock = FileLock(request.indexes_dir / f".lock-{planned.index_id}")
    lock.acquire()
    try:
        with pytest.raises(IndexBuildError) as exc_info:
            build_index(request)
    finally:
        lock.release()
    assert exc_info.value.reason == "lock_busy"
    assert exc_info.value.exit_code == 4


def test_no_active_sources_refused_early(tmp_path: Path) -> None:
    """Zero active sources refuse before any lock, tmp dir or embed call."""
    from wsi_ai.knowledge.errors import IndexBuildError
    from wsi_ai.knowledge.registry import load_registry

    prepped, request = _prepare_only(tmp_path, _synthetic_environ())
    environ = _synthetic_environ()
    loaded = load_registry(prepped.knowledge_dir, allow_fixtures=True)
    empty = dataclasses.replace(loaded, entries=())
    counting = _CountingEmbedder(EMBEDDER_SPECS["fake:hash-v1"], environ)
    request = dataclasses.replace(request, registry=empty, embedder=counting, embedder_key=None)
    with pytest.raises(IndexBuildError) as exc_info:
        build_index(request)
    assert exc_info.value.reason == "audit_failed:registry_errors"
    assert exc_info.value.detail == "no_active_sources"
    assert counting.calls == 0
    assert list(request.indexes_dir.glob(".tmp-*")) == []
    assert list(request.indexes_dir.glob(".lock-*")) == []
    assert list(request.indexes_dir.glob("idx_*")) == []


def test_proposed_edges_excluded_with_warning(tmp_path: Path) -> None:
    """Proposed KG edges stay out of the index with a ``kg_unreviewed_edges`` warning."""
    built = build_synthetic_index(tmp_path / "kb")
    manifest = json.loads((built.indexes_dir / built.index_id / "index_manifest.json").read_bytes())
    assert "kg_unreviewed_edges:1" in manifest["warnings"]
    assert built.build.summary["warnings"] == ["kg_unreviewed_edges:1"]


def test_registry_override_raw_dirs_normalized_dir(tmp_path: Path) -> None:
    """Explicit dirs scope every write; the build never activates (Phase 17 parameters)."""
    from wsi_ai.knowledge.registry import load_registry

    prepped, _ = _prepare_only(tmp_path, _synthetic_environ())
    before = {
        str(path.relative_to(prepped.knowledge_dir.parent))
        for path in sorted((prepped.knowledge_dir.parent).rglob("*"))
    }
    run_root = tmp_path / "run"
    registry = load_registry(prepped.knowledge_dir, allow_fixtures=True)
    settings = KnowledgeSettings.from_env(_synthetic_environ())
    request = BuildRequest(
        settings=settings,
        embedder_key="fake:hash-v1",
        device="cpu",
        registry=registry,
        raw_dirs=(prepped.raw_root,),
        normalized_dir=run_root / "normalized",
        indexes_dir=run_root / "indexes",
        gpu_lease=False,
        environ=_synthetic_environ(),
    )
    result = build_index(request)
    assert result.status == "built"
    after = {
        str(path.relative_to(prepped.knowledge_dir.parent))
        for path in sorted((prepped.knowledge_dir.parent).rglob("*"))
    }
    assert after == before
    assert not (run_root / "indexes" / "active.json").exists()
    assert (run_root / "indexes" / result.index_id / "index_manifest.json").is_file()


def test_plan_build_dry_run_writes_nothing(tmp_path: Path) -> None:
    """``plan_build`` answers identities/counts/reuse with no file created."""
    from wsi_ai.knowledge.index_build import plan_build

    prepped, request = _prepare_only(tmp_path, _synthetic_environ())

    def _snapshot() -> dict[str, float]:
        return {
            str(path): path.stat().st_mtime_ns
            for path in sorted(request.indexes_dir.parent.rglob("*"))
            if path.is_file()
        }

    frozen = _snapshot()
    planned = plan_build(request)
    assert planned.counts["n_sources"] > 0
    assert planned.counts["n_chunks"] > 0
    assert planned.reuse_candidate is None
    assert _snapshot() == frozen
    written = [
        path
        for path in sorted(request.indexes_dir.parent.rglob("*"))
        if path.is_file() and path.parent.name not in ("raw",)
    ]
    assert [path for path in written if "normalized" in path.parts] == []
    assert [path for path in written if "indexes" in path.parts] == []
    result = build_index(request)
    assert result.status == "built"
    assert (planned.index_id, planned.vectors_id) == (result.index_id, result.vectors_id)
