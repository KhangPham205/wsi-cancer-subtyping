"""The R-40 production-store snapshot behind ``experiments/conftest.py`` (17-05, D-52).

``_real_production_stores_unchanged`` fails the whole session when any test or eval command changed the real
``data/assistant``, ``data/jobs`` or the RAG/safety test locks. These tests pin the snapshot helper on a tmp tree,
so the guard itself cannot silently stop seeing a change (it is the safety net of every later Phase 17 test).

The helper is loaded by file path, not ``import conftest``: ``experiments/tests/conftest.py`` already owns that module
name inside the session.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def _helper():
    spec = importlib.util.spec_from_file_location("_wsi_experiments_root_conftest", _CONFTEST)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._production_store_snapshot


def _write(root: Path, rel: str, data: bytes) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_store_snapshot_detects_changed_file(tmp_path: Path) -> None:
    snapshot = _helper()
    target = _write(tmp_path, "data/assistant/audit.sqlite3", b"aaaa")
    before = snapshot(tmp_path)
    mtime_ns = target.stat().st_mtime_ns
    target.write_bytes(b"bbbb")  # same size, different bytes
    import os

    os.utime(target, ns=(mtime_ns, mtime_ns))  # and the same mtime: only the hash can tell
    after = snapshot(tmp_path)
    assert before.keys() == after.keys()
    assert before != after


def test_store_snapshot_detects_added_and_removed_files(tmp_path: Path) -> None:
    snapshot = _helper()
    _write(tmp_path, "data/jobs/jobs.sqlite3", b"db")
    _write(tmp_path, "data/eval_locks/rag_gold_v1/lock.json", b"{}")
    _write(tmp_path, "data/eval_locks/safety_v1/lock.json", b"{}")
    before = snapshot(tmp_path)
    assert set(before) == {
        "data/jobs/jobs.sqlite3",
        "data/eval_locks/rag_gold_v1/lock.json",
        "data/eval_locks/safety_v1/lock.json",
    }

    added = _write(tmp_path, "data/jobs/job_new.json", b"{}")
    assert set(snapshot(tmp_path)) == set(before) | {"data/jobs/job_new.json"}
    added.unlink()
    (tmp_path / "data/jobs/jobs.sqlite3").unlink()
    assert set(snapshot(tmp_path)) == set(before) - {"data/jobs/jobs.sqlite3"}


def test_store_snapshot_paths_are_repo_relative(tmp_path: Path) -> None:
    snapshot = _helper()
    _write(tmp_path, "data/assistant/audit.sqlite3", b"x")
    _write(tmp_path, "data/eval_locks/rag_gold_v1/lock.json", b"y")
    _write(tmp_path, "data/processed/not_guarded.bin", b"z")  # outside the guarded stores
    _write(tmp_path, "data/eval_locks/tcga_nsclc_luad_lusc/other.json", b"w")  # an unrelated lock
    keys = snapshot(tmp_path)
    assert set(keys) == {"data/assistant/audit.sqlite3", "data/eval_locks/rag_gold_v1/lock.json"}
    for key in keys:
        assert not Path(key).is_absolute()
        assert key.startswith("data/") and "\\" not in key
        size, mtime_ns, digest = keys[key]
        assert isinstance(size, int) and isinstance(mtime_ns, int) and len(digest) == 64
    assert snapshot(tmp_path / "missing") == {}
