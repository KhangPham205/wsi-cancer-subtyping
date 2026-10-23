"""Phase-5-owned pytest isolation for the ``experiments`` suite (D-04).

Loaded for every ``experiments/tests`` run from any CWD because ``experiments/pytest.ini``
makes this directory the pytest rootdir. It deliberately sits next to, not in,
``experiments/tests/conftest.py`` (owned by Phase 4); both coexist after the merge.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest


# ------------------------------------------------------------ test isolation (D-04)
@pytest.fixture(autouse=True)
def _isolate_wsi_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test away from the developer's real runtime state.

    No test may touch the real ``data/jobs/gpu.lock*``, ``data/eval_locks/``, split
    files or experiment run directories, and none may reach a running Ollama
    server (port 9 is the closed "discard" port). The same fixture lives in the
    three pytest suites (``src/ai``, ``src/backend``, ``experiments``); later phases
    extend it in place. Phase 7 (07-19) adds ``WSI_PROCESSED_DIR`` and ``WSI_MODELS_DIR``
    so no test reads or writes the real ``data/processed`` caches or the model registry
    (a test run must never become evidence or overwrite a registered model, R-40).
    ``WSI_EXPERIMENTS_RUNS_DIR`` is ``tmp_path`` itself so a relative
    ``output_dir: runs`` inside a test's own tmp tree stays an allowed run dir.
    15-02 pins ``WSI_ASSISTANT_DIR`` (plus ``WSI_AUDIT_DB``) under tmp: the
    benchmark scripts serve the full backend app
    (``TestClient(create_app(settings))``), whose lifespan migrates the
    assistant store at ``settings.assistant_db_path``; without this pin the
    unset ``assistant_dir`` falls back to the non-overridable
    ``data_root()`` — the real repo ``data/`` — and a run materialises a
    transient real ``data/assistant/assistant.sqlite3`` (R-40).
    """
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")
    monkeypatch.setenv("WSI_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(tmp_path / "eval_locks"))
    monkeypatch.setenv("WSI_SPLITS_DIR", str(tmp_path / "splits"))
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(tmp_path))
    monkeypatch.setenv("WSI_PROCESSED_DIR", str(tmp_path / "processed"))
    monkeypatch.setenv("WSI_MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("WSI_ASSISTANT_DIR", str(tmp_path / "assistant"))
    monkeypatch.setenv("WSI_AUDIT_DB", str(tmp_path / "assistant" / "audit.sqlite3"))


# --------------------------------------------- Phase 17 production-store guard (17-05, D-52, F-06, R-40)
_PRODUCTION_STORES = (
    "data/assistant",
    "data/jobs",
    "data/eval_locks/rag_gold_v1",
    "data/eval_locks/safety_v1",
)
# Runtime files of a concurrently running dev backend, excluded exactly as in the src/ai guard (14-01 D-17):
# live GPU lock and dispatcher state, job logs, and SQLite WAL sidecars (mtime/shm noise; a real write shows
# in the owning database file once checkpointed).
_PRODUCTION_STORE_EXCLUDED_NAMES = frozenset({"dispatcher.json", "gpu.lock", "gpu.lock.json"})
_PRODUCTION_STORE_EXCLUDED_DIRS = frozenset({"logs"})
_PRODUCTION_STORE_SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


def _production_store_snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    """``{repo-relative posix path: (size, mtime_ns, sha256)}`` for the real production stores under ``root``.

    Covers ``data/assistant/``, ``data/jobs/`` and the RAG/safety test locks ``data/eval_locks/rag_gold_v1/`` and
    ``data/eval_locks/safety_v1/``. A missing directory contributes no entries. The content hash (1 MiB blocks)
    catches a same-size, same-mtime rewrite that the ``(size, mtime_ns)`` snapshot of the src/ai guard cannot.
    """
    snapshot: dict[str, tuple[int, int, str]] = {}
    for rel in _PRODUCTION_STORES:
        base = root / rel
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            parts = path.relative_to(base).parts
            if any(part in _PRODUCTION_STORE_EXCLUDED_DIRS for part in parts):
                continue
            if path.name in _PRODUCTION_STORE_EXCLUDED_NAMES or path.name.endswith(
                _PRODUCTION_STORE_SQLITE_SIDECARS
            ):
                continue
            if not (path.is_file() or path.is_symlink()):
                continue
            stat = path.lstat()
            digest = hashlib.sha256()
            if path.is_file() and not path.is_symlink():
                with path.open("rb") as handle:
                    for block in iter(lambda: handle.read(1 << 20), b""):
                        digest.update(block)
            else:
                digest.update(os.readlink(path).encode("utf-8", "surrogateescape"))
            snapshot[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns, digest.hexdigest())
    return snapshot


@pytest.fixture(scope="session", autouse=True)
def _real_production_stores_unchanged():
    """Fail the session if any test or eval command changed the real production stores (D-52, R-40).

    The real assistant audit store, the jobs store and the RAG/safety test locks are never opened for writing
    by a test: ``_isolate_wsi_env`` redirects the ``WSI_*`` directories to ``tmp_path``. The paths come from
    ``repo_root()``, never the CWD.
    """
    from wsi_ai.runtime.paths import repo_root

    root = repo_root()
    before = _production_store_snapshot(root)
    yield
    after = _production_store_snapshot(root)
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if changed:
        raise AssertionError(f"tests changed the real production stores: {', '.join(changed)}")
