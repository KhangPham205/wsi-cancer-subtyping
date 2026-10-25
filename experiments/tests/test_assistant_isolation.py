"""The experiments suite never touches the real ``data/assistant`` tree (15-02, R-40).

Root cause of the transient real ``data/assistant/assistant.sqlite3`` seen in
15-01 and reproduced in 15-02: the benchmark scripts serve the full backend
app (``TestClient(create_app(settings))`` in
``benchmarks/heatmap_overhead.py``), whose lifespan migrates the assistant
store at ``settings.assistant_db_path``. The script builds ``Settings``
without ``assistant_dir``, and the unset value falls back to the
non-overridable ``wsi_ai.runtime.paths.data_root()`` — the real repo
``data/`` — because this suite's isolation fixture never set
``WSI_ASSISTANT_DIR``. The fixture now pins it (plus ``WSI_AUDIT_DB``) under
the per-test tmp dir; these tests pin that invariant and prove the store
migration lands in tmp.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_ASSISTANT_DIR = REPO_ROOT / "data" / "assistant"


def _real_assistant_files() -> set[str]:
    if not REAL_ASSISTANT_DIR.is_dir():
        return set()
    return {
        path.relative_to(REPO_ROOT).as_posix()
        for path in REAL_ASSISTANT_DIR.rglob("*")
        if path.is_file()
    }


def test_isolation_fixture_pins_assistant_under_tmp(tmp_path: Path) -> None:
    assistant_dir = os.environ.get("WSI_ASSISTANT_DIR")
    assert assistant_dir, "the autouse isolation fixture must set WSI_ASSISTANT_DIR"
    resolved = Path(assistant_dir)
    assert resolved.is_absolute()
    assert tmp_path in resolved.parents
    assert REAL_ASSISTANT_DIR not in (resolved, *resolved.parents)


def test_default_settings_resolve_assistant_under_tmp(tmp_path: Path) -> None:
    from app.core.config import Settings

    settings = Settings()
    assert settings.assistant_db_path.parent == Path(os.environ["WSI_ASSISTANT_DIR"])
    assert tmp_path in settings.assistant_db_path.parents
    assert REAL_ASSISTANT_DIR not in settings.assistant_db_path.parents


def test_assistant_store_migration_lands_in_tmp(tmp_path: Path) -> None:
    from app.core.config import Settings
    from wsi_ai.workers.assistant_store import AssistantStore

    before = _real_assistant_files()
    settings = Settings()
    AssistantStore(settings.assistant_db_path)
    assert settings.assistant_db_path.is_file()
    assert tmp_path in settings.assistant_db_path.parents
    assert _real_assistant_files() == before


@pytest.fixture(scope="module", autouse=True)
def _no_real_assistant_leftovers():
    """Fail loudly if any test in this module materialises the real tree."""
    before = _real_assistant_files()
    yield
    assert _real_assistant_files() == before
