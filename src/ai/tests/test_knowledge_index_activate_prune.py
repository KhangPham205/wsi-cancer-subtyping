"""Index activation and pruning (KB-05, D-40; 11-26 Tasks 1-2).

Task 1 ships the ``activate_index`` lifecycle; Task 2 adds the refusals, the
prune protections with tmp clean-up and the invalid-entry flag.  Every test
builds synthetic indexes in tmp dirs through the operator paths — never the
production indexes dir.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from wsi_ai.knowledge.errors import ActivationError
from wsi_ai.knowledge.index_files import ACTIVE_SCHEMA
from wsi_ai.knowledge.index_store import activate_index
from wsi_ai.knowledge.testing.synthetic import build_synthetic_index


def _environ() -> dict[str, str]:
    return {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}


def test_activate_writes_active_json_atomic(tmp_path: Path) -> None:
    """Two activations: the pointer is atomic and records the previous id (D-40)."""
    built = build_synthetic_index(tmp_path / "kb")
    environ = _environ()
    first = activate_index(
        built.indexes_dir,
        built.index_id,
        knowledge_dir=built.knowledge_dir,
        note="first",
        by="tester",
        environ=environ,
    )
    assert first["index_id"] == built.index_id
    pointer = json.loads((built.indexes_dir / "active.json").read_bytes())
    assert pointer["schema_version"] == ACTIVE_SCHEMA
    assert pointer["index_id"] == built.index_id
    assert pointer["previous_index_id"] is None
    assert pointer["activated_by"] == "tester"
    assert pointer["note"] == "first"
    assert pointer["activated_at"].endswith("Z")

    second = activate_index(
        built.indexes_dir,
        built.index_id,
        knowledge_dir=built.knowledge_dir,
        note="second",
        environ=environ,
    )
    assert second["previous_index_id"] == built.index_id
    assert (
        json.loads((built.indexes_dir / "active.json").read_bytes())["note"] == "second"
    )
    leftovers = [
        path.name
        for path in built.indexes_dir.iterdir()
        if path.name.startswith(".tmp-active") or path.name.endswith(".tmp")
    ]
    assert leftovers == []


def test_synthetic_activation_tmp_dir_with_switch(tmp_path: Path) -> None:
    """build_synthetic_index(activate=True) activates inside its own tmp indexes dir (D-42)."""
    built = build_synthetic_index(tmp_path / "kb", activate=True)
    pointer = json.loads((built.indexes_dir / "active.json").read_bytes())
    assert pointer["schema_version"] == ACTIVE_SCHEMA
    assert pointer["index_id"] == built.index_id


def test_activate_refuses_fixture_in_production_dir(tmp_path: Path) -> None:
    """A synthetic index is refused when indexes_dir IS the production default (D-40, T-11-76)."""
    built = build_synthetic_index(tmp_path / "kb")
    environ = {
        **_environ(),
        "WSI_INDEXES_DIR": str(built.indexes_dir),
    }
    with pytest.raises(ActivationError) as caught:
        activate_index(
            built.indexes_dir,
            built.index_id,
            knowledge_dir=built.knowledge_dir,
            environ=environ,
        )
    assert caught.value.reason == "index_contains_fixture"
    assert not (built.indexes_dir / "active.json").exists()


def _rewrite_manifest(index_dir: Path, mutate) -> None:
    path = index_dir / "index_manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def test_activate_refuses_evalfixture_everywhere(tmp_path: Path) -> None:
    """An evalfixture-bearing manifest is refused even in a tmp dir with the switch (R-32)."""
    built = build_synthetic_index(tmp_path / "kb")
    _rewrite_manifest(
        built.indexes_dir / built.index_id,
        lambda data: data["sources"].update({"evalfixture_probe": {}}),
    )
    with pytest.raises(ActivationError) as caught:
        activate_index(
            built.indexes_dir,
            built.index_id,
            knowledge_dir=built.knowledge_dir,
            environ=_environ(),
        )
    assert caught.value.reason == "index_contains_fixture"
    assert not (built.indexes_dir / "active.json").exists()


def test_activate_refuses_failed_audits(tmp_path: Path) -> None:
    """A verified index whose stored audits fail never activates (D-40, T-11-77)."""
    built = build_synthetic_index(tmp_path / "kb")

    def _fail_audits(data) -> None:
        data["audits"]["passed"] = False
        data["audits"]["dosage_chunks"] = 3

    _rewrite_manifest(built.indexes_dir / built.index_id, _fail_audits)
    with pytest.raises(ActivationError) as caught:
        activate_index(
            built.indexes_dir,
            built.index_id,
            knowledge_dir=built.knowledge_dir,
            environ=_environ(),
        )
    assert caught.value.reason == "verify_failed"
    assert not (built.indexes_dir / "active.json").exists()


def _copy_index(src: Path, dest: Path) -> None:
    shutil.copytree(src, dest)


@pytest.mark.parametrize("kind", ["tmp", "verifying"])
def test_public_reader_rejects_tmp_and_verifying_activate(
    tmp_path: Path, kind: str
) -> None:
    """activate_index refuses a `.tmp-*` name and a `verifying` manifest (D-39 checks 1-2)."""
    from wsi_ai.knowledge.index_files import INDEX_ID_PATTERN

    assert INDEX_ID_PATTERN is not None  # the pattern gate every public reader shares
    built = build_synthetic_index(tmp_path / "kb")
    root = tmp_path / "indexes"
    root.mkdir()
    if kind == "tmp":
        bad_id = f".tmp-{built.index_id}-1234abcd"
        _copy_index(built.indexes_dir / built.index_id, root / bad_id)
    else:
        bad_id = built.index_id[:-1] + ("0" if built.index_id[-1] != "0" else "1")
        _copy_index(built.indexes_dir / built.index_id, root / bad_id)
        _rewrite_manifest(
            root / bad_id,
            lambda data: data.update(status="verifying", index_id=bad_id),
        )
    with pytest.raises(ActivationError) as caught:
        activate_index(
            root, bad_id, knowledge_dir=built.knowledge_dir, environ=_environ()
        )
    assert caught.value.reason == "verify_failed"


def _fabricate_sibling(built, root: Path, index_id: str, created_at: str) -> Path:
    """A prune-visible sibling: copied files, manifest re-pointed at the new name (D-39: list only)."""
    dest = root / index_id
    _copy_index(built.indexes_dir / built.index_id, dest)

    def _repoint(data) -> None:
        data["index_id"] = index_id
        data["runtime"]["created_at"] = created_at

    _rewrite_manifest(dest, _repoint)
    return dest


def _prune_settings(pinned_index_id: str | None):
    from types import SimpleNamespace

    return SimpleNamespace(pinned_index_id=pinned_index_id)


def test_prune_dry_run_default(tmp_path: Path) -> None:
    """prune_indexes is a dry run unless apply: nothing is deleted (D-40, T-11-78)."""
    from wsi_ai.knowledge.index_store import prune_indexes

    built = build_synthetic_index(tmp_path / "kb")
    before = sorted(path.name for path in built.indexes_dir.iterdir())
    report = prune_indexes(built.indexes_dir, settings=_prune_settings(None))
    assert set(report) >= {"kept", "protected", "would_remove", "tmp_removed", "invalid"}
    assert "removed" not in report
    assert report["would_remove"] == []
    assert built.index_id in report["kept"]
    after = sorted(path.name for path in built.indexes_dir.iterdir())
    assert after == before


def test_prune_protects_active_pinned_keep_external(tmp_path: Path, monkeypatch) -> None:
    """Active, pinned, --protect-file/external and the N newest survive; the rest is listed (D-40)."""
    import wsi_ai.knowledge.index_store as index_store

    from wsi_ai.knowledge.index_store import prune_indexes

    built = build_synthetic_index(tmp_path / "kb")
    root = built.indexes_dir
    real_created = json.loads(
        (root / built.index_id / "index_manifest.json").read_bytes()
    )["runtime"]["created_at"]
    old = _fabricate_sibling(built, root, "idx_0000000000000001", "2020-01-01T00:00:00Z")
    pinned = _fabricate_sibling(built, root, "idx_0000000000000002", "2020-02-01T00:00:00Z")
    external = _fabricate_sibling(built, root, "idx_0000000000000003", "2020-03-01T00:00:00Z")
    newest = _fabricate_sibling(built, root, "idx_ffffffffffffffff", "2999-01-01T00:00:00Z")
    assert real_created > "2020-03-01T00:00:00Z"
    assert old.is_dir() and pinned.is_dir() and external.is_dir() and newest.is_dir()

    activate_index(
        root, built.index_id, knowledge_dir=built.knowledge_dir, environ=_environ()
    )
    protect_file = tmp_path / "protect.txt"
    protect_file.write_text(f"# operator pins\n\n{external.name}\n", encoding="utf-8")
    monkeypatch.setattr(
        index_store,
        "external_reference_ids",
        lambda settings: {external.name},
    )
    report = prune_indexes(
        root,
        keep=1,
        protect=(newest.name,),
        protect_file=protect_file,
        settings=_prune_settings(pinned.name),
    )
    assert report["would_remove"] == [old.name]
    assert set(report["protected"]) >= {
        built.index_id,
        pinned.name,
        external.name,
        newest.name,
    }
    assert old.is_dir()  # dry run deletes nothing

    applied = prune_indexes(
        root,
        keep=1,
        protect=(newest.name,),
        protect_file=protect_file,
        settings=_prune_settings(pinned.name),
        apply=True,
    )
    assert applied["removed"] == [old.name]
    assert not old.exists()
    assert (root / built.index_id).is_dir()


def test_clean_tmp_skips_held_lock(tmp_path: Path) -> None:
    """--clean-tmp removes old .tmp-idx_* and free .lock-* but keeps a held lock (D-40)."""
    from wsi_ai.knowledge.index_store import prune_indexes
    from wsi_ai.runtime.filelock import FileLock

    built = build_synthetic_index(tmp_path / "kb")
    root = built.indexes_dir
    stale_tmp = root / f".tmp-{built.index_id}-1234abcd"
    stale_tmp.mkdir()
    (stale_tmp / "partial.bin").write_bytes(b"crash leftover")
    ancient = 1_000_000.0
    os.utime(stale_tmp, (ancient, ancient))
    free_lock = root / ".lock-free"
    free_lock.write_bytes(b"")
    os.utime(free_lock, (ancient, ancient))
    held_lock = root / ".lock-held"
    holder = FileLock(held_lock)
    assert holder.try_acquire()
    try:
        report = prune_indexes(
            root, clean_tmp=True, settings=_prune_settings(None), apply=True
        )
    finally:
        holder.release()
    assert stale_tmp.name in report["tmp_removed"]
    assert free_lock.name in report["tmp_removed"]
    assert held_lock.name not in report["tmp_removed"]
    assert not stale_tmp.exists()
    assert not free_lock.exists()
    assert held_lock.exists()


def test_remove_invalid_only_with_flag(tmp_path: Path) -> None:
    """Invalid pattern-named entries are listed always but removed only with --remove-invalid (D-40)."""
    from wsi_ai.knowledge.index_store import prune_indexes

    built = build_synthetic_index(tmp_path / "kb")
    root = built.indexes_dir
    broken = root / "idx_00000000000000ff"
    broken.mkdir()
    (broken / "index_manifest.json").write_text("not json\n", encoding="utf-8")

    dry = prune_indexes(root, settings=_prune_settings(None))
    assert broken.name in dry["invalid"]
    assert dry["would_remove"] == []
    assert broken.is_dir()

    kept = prune_indexes(root, settings=_prune_settings(None), apply=True)
    assert "removed" in kept
    assert broken.name in kept["invalid"]
    assert broken.is_dir()

    gone = prune_indexes(
        root, settings=_prune_settings(None), apply=True, remove_invalid=True
    )
    assert broken.name in gone["removed"]
    assert not broken.exists()
