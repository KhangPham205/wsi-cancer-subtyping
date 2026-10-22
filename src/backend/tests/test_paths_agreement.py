"""Path agreement between builders, helpers and CLIs (14-01 D-17; D-13 joins in Task 3).

Every test Settings builder must resolve every data directory under tmp;
nothing may point at the repo ``data/`` or ``knowledge/`` trees except the
reviewed read-only ``REAL_WEIGHTS`` exception (passed explicitly, only by
``requires_weights`` or live tests, and never written).
"""

from __future__ import annotations

from pathlib import Path

from tests.settings_factory import make_test_data_dirs, settings_kwargs
from wsi_ai.runtime.paths import repo_root

REPO_ROOT = repo_root()
REAL_WEIGHTS = REPO_ROOT / "data" / "models" / "encoders"


def _assert_outside_repo_trees(path: Path) -> None:
    resolved = Path(path).resolve()
    assert not resolved.is_relative_to((REPO_ROOT / "data").resolve()), f"{resolved} lies under repo data/"
    assert not resolved.is_relative_to((REPO_ROOT / "knowledge").resolve()), (
        f"{resolved} lies under repo knowledge/"
    )


def test_settings_builders_isolate_all_data_dirs(tmp_path):
    """No builder-resolved directory lies under repo data/ or knowledge/ (R-40)."""
    data_dir = tmp_path / "raw"
    data_dir.mkdir()
    kwargs = settings_kwargs(tmp_path, data_dir)
    for key in ("data_dir", "processed_dir", "models_dir", "encoder_weights_dir", "jobs_dir"):
        resolved = Path(kwargs[key]).resolve()
        assert resolved.is_relative_to(tmp_path.resolve()), f"{key}={resolved} escapes tmp"
        _assert_outside_repo_trees(resolved)
    # The factory default never uses the reviewed read-only exception.
    assert Path(kwargs["encoder_weights_dir"]).resolve() != REAL_WEIGHTS.resolve()
    # The extra tmp data dirs (assistant, audit, indexes, fixture knowledge copy).
    extra = make_test_data_dirs(tmp_path)
    assert set(extra) == {"assistant", "audit", "indexes", "knowledge"}
    for name, path in extra.items():
        assert path.resolve().is_relative_to(tmp_path.resolve()), f"{name}={path} escapes tmp"
        _assert_outside_repo_trees(path)
    # The fixture knowledge copy materialised (or an empty dir when unresolvable).
    assert extra["knowledge"].is_dir()
