"""The one way backend tests build :class:`Settings` (D-17, R-40).

:func:`make_test_settings` (with :func:`settings_kwargs` for subprocess
scripts) is the only builder tests use.  Every data directory resolves under
``tmp_path``; ``knowledge_dir`` is a copy of the Phase 11/12 fixture
knowledge.  14-01 creates the factory with today's fields; 14-02 adds the
four new path fields in the same change that declares them.

The reviewed read-only exception: a test passes
``encoder_weights_dir=REAL_WEIGHTS`` explicitly, and only ``requires_weights``
or live tests do.  The factory default is always a tmp directory.

This module is deliberately not named ``test_*`` so pytest never collects it.
"""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path
from typing import Any

from app.core.config import Settings

#: The dead-port Ollama host every test points at (R-40).  There is no
#: ``Settings`` field for it yet (D-18 lands in 14-02); isolation is through
#: the ``WSI_OLLAMA_HOST`` env var set by the autouse fixture in conftest.
DEAD_OLLAMA_HOST = "http://127.0.0.1:9"

#: Extra tmp data directories the factory materialises (14-02 wires the first
#: four into new ``Settings`` fields in :func:`settings_kwargs`).
EXTRA_DATA_DIRS = ("assistant", "audit", "indexes", "knowledge")


def fixture_knowledge_src() -> Path | None:
    """The committed Phase 11/12 fixture knowledge, or None when unresolvable.

    Resolved from the installed ``wsi_ai`` package location (never from the
    CWD and never via a cross-suite ``sys.path`` hack).
    """
    spec = importlib.util.find_spec("wsi_ai")
    if spec is None or spec.origin is None:
        return None
    candidate = Path(spec.origin).parents[1] / "tests" / "fixtures" / "knowledge"
    return candidate if candidate.is_dir() else None


def make_test_data_dirs(tmp_path: Path) -> dict[str, Path]:
    """Create every extra data directory under ``tmp_path``.

    ``knowledge`` is a copy of the fixture knowledge when resolvable, else an
    empty directory.  Returns ``{name: absolute path}``.
    """
    tmp_path = Path(tmp_path)
    dirs = {name: tmp_path / name for name in EXTRA_DATA_DIRS}
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)
    src = fixture_knowledge_src()
    if src is not None:
        shutil.copytree(src, dirs["knowledge"], dirs_exist_ok=True)
    return dirs


def settings_kwargs(tmp_path: Path, data_dir: Path, **overrides: Any) -> dict[str, Any]:
    """The exact kwargs :func:`make_test_settings` passes to :class:`Settings`.

    Subprocess scripts serialise this same mapping (values render with
    ``repr``/``str``) so the guarded API process uses identical directories.
    """
    tmp_path = Path(tmp_path)
    extra = make_test_data_dirs(tmp_path)
    base: dict[str, Any] = {
        "data_dir": Path(data_dir),
        "processed_dir": tmp_path / "processed",
        "models_dir": tmp_path / "models",
        "encoder_weights_dir": tmp_path / "encoders",
        "jobs_dir": tmp_path / "jobs",
        # Phase 14 (14-02 D-18): the assistant, audit, index and knowledge
        # directories resolve under tmp; knowledge is the fixture copy.
        "assistant_dir": extra["assistant"],
        "audit_db": extra["assistant"] / "audit.sqlite3",
        "indexes_dir": extra["indexes"],
        "knowledge_dir": extra["knowledge"],
        "auth_db": tmp_path / "auth" / "auth.sqlite3",
        "ai_worker_enabled": False,
        "max_open_slides": 2,
        "openslide_cache_bytes": 0,
        "cors_origins": "*",
    }
    base.update(overrides)
    return base


def make_test_settings(tmp_path: Path, data_dir: Path, **overrides: Any) -> Settings:
    """Build an isolated :class:`Settings` (every directory under ``tmp_path``)."""
    return Settings(**settings_kwargs(tmp_path, data_dir, **overrides))


def assistant_tmp_kwargs(tmp_path: Path) -> dict[str, Any]:
    """The four Phase 14 path settings under ``tmp_path`` (R-40).

    For test sites that cannot use :func:`make_test_settings` (subprocess
    scripts, seeded roots, real-data apps): spread this into the ``Settings``
    kwargs so the lifespan assistant store never touches the real
    ``data/assistant`` tree. The knowledge dir is the fixture copy.
    """
    extra = make_test_data_dirs(tmp_path)
    return {
        "assistant_dir": extra["assistant"],
        "audit_db": extra["assistant"] / "audit.sqlite3",
        "indexes_dir": extra["indexes"],
        "knowledge_dir": extra["knowledge"],
    }
