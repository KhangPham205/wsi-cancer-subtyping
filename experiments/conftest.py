"""Phase-5-owned pytest isolation for the ``experiments`` suite (D-04).

Loaded for every ``experiments/tests`` run from any CWD because ``experiments/pytest.ini``
makes this directory the pytest rootdir. It deliberately sits next to, not in,
``experiments/tests/conftest.py`` (owned by Phase 4); both coexist after the merge.
"""

from __future__ import annotations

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
