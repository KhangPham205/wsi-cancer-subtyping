"""Shared pytest fixtures and synthetic WSI helpers.

We avoid requiring a multi-gigabyte Aperio SVS for unit tests by generating a
small pyramidal TIFF that OpenSlide opens via its generic-tiff driver. This
exercises the real OpenSlide + DeepZoom stack (open, metadata, DZI, tiles)
without patient data. A separate module tests against a genuine SVS if present.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


# --------------------------------------------------------------- WSI fixtures
def make_pyramidal_tiff(path: Path, base: int = 4096, num_levels: int = 4) -> Path:
    """Write a small pyramidal RGB TIFF that OpenSlide opens via generic-tiff.

    Sub-resolution IFDs are marked with NewSubfileType=1 (reduced-resolution),
    the classic multi-IFD pyramid layout. OpenSlide reads these as native levels;
    even if a given OpenSlide build only sees level 0, DeepZoomGenerator still
    synthesizes Deep Zoom levels, so all tests remain valid.
    """
    import tifffile

    yy, xx = np.mgrid[0:base, 0:base]
    arr = np.empty((base, base, 3), dtype=np.uint8)
    arr[..., 0] = (xx * 255 // base).astype(np.uint8)
    arr[..., 1] = (yy * 255 // base).astype(np.uint8)
    arr[..., 2] = ((xx + yy) * 255 // (2 * base)).astype(np.uint8)

    with tifffile.TiffWriter(str(path)) as tif:
        tif.write(arr, photometric="rgb", tile=(256, 256))
        for i in range(1, num_levels):
            f = 2 ** i
            tif.write(arr[::f, ::f, :], photometric="rgb", tile=(256, 256), subfiletype=1)
    return path


def make_corrupt_svs(path: Path) -> Path:
    path.write_bytes(b"NOT A VALID SVS FILE - CORRUPT CONTENT FOR TESTING")
    return path


# --------------------------------------------------------------- pytest fixtures
@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    d = tmp_path / "raw"
    d.mkdir()
    return d


@pytest.fixture
def wsi_path(data_dir: Path) -> Path:
    return make_pyramidal_tiff(data_dir / "sample.tif", base=4096, num_levels=4)


@pytest.fixture
def settings(data_dir: Path, tmp_path: Path) -> Settings:
    # processed_dir must be isolated too, otherwise tests write artifacts into
    # the real data/processed directory. Delegates to the one test builder
    # (14-01 D-17); identical values to the inlined version it replaces.
    from tests.settings_factory import make_test_settings

    return make_test_settings(tmp_path, data_dir)


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def slide_id(client, wsi_path) -> str:
    """ID of the (single) registered slide, via the API."""
    resp = client.get("/api/slides")
    assert resp.status_code == 200, resp.text
    slides = resp.json()
    assert slides, "No slides discovered"
    return slides[0]["slide_id"]


# ------------------------------------------------------------ test isolation (D-04)
@pytest.fixture(autouse=True)
def _isolate_wsi_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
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
    14-01 (D-17) strips any inherited ``WSI_ALLOW_SYNTHETIC_CORPUS`` except for
    ``ollama``-marked tests, which set it explicitly when they need it.
    """
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")
    monkeypatch.setenv("WSI_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(tmp_path / "eval_locks"))
    monkeypatch.setenv("WSI_SPLITS_DIR", str(tmp_path / "splits"))
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(tmp_path))
    monkeypatch.setenv("WSI_PROCESSED_DIR", str(tmp_path / "processed"))
    monkeypatch.setenv("WSI_MODELS_DIR", str(tmp_path / "models"))
    if request.node.get_closest_marker("ollama") is None:
        monkeypatch.delenv("WSI_ALLOW_SYNTHETIC_CORPUS", raising=False)


# --------------------------------------------- 14-01 D-17 real-state guard (R-40)
_REAL_STATE_ROOTS = ("data/assistant", "data/jobs")
_REAL_STATE_EXCLUDED_NAMES = frozenset({"dispatcher.json", "gpu.lock", "gpu.lock.json"})
_REAL_STATE_EXCLUDED_DIRS = frozenset({"logs"})
# SQLite sidecars: a read-only open of a WAL-mode DB (this snapshot's own) rewrites -shm,
# so their mtimes are noise; real writes still show in the owning DB's #rows fingerprint.
_REAL_STATE_SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


def _real_state_snapshot() -> dict[str, tuple[int, int] | str]:
    """Listing + mtimes plus read-only SQLite fingerprints of the real state dirs.

    Keys are repo-relative paths; values are ``(size, mtime_ns)`` or, for
    ``*.sqlite3*`` files, ``(row-count/max-rowid fingerprint)``.  Runtime
    files of a concurrently running dev backend are excluded by name.
    Missing roots snapshot as empty (this host may not have them).
    """
    import sqlite3

    root = Path(__file__).resolve().parents[3]
    snapshot: dict[str, tuple[int, int] | str] = {}
    for rel in _REAL_STATE_ROOTS:
        base = root / rel
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if any(part in _REAL_STATE_EXCLUDED_DIRS for part in path.relative_to(base).parts):
                continue
            if path.name in _REAL_STATE_EXCLUDED_NAMES:
                continue
            if path.name.endswith(_REAL_STATE_SQLITE_SIDECARS):
                continue
            if not (path.is_file() or path.is_symlink()):
                continue
            key = path.relative_to(root).as_posix()
            stat = path.lstat()
            snapshot[key] = (stat.st_size, stat.st_mtime_ns)
            if path.suffixes and path.suffixes[0] == ".sqlite3" and path.is_file():
                try:
                    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
                    try:
                        tables = [
                            row[0]
                            for row in conn.execute(
                                "SELECT name FROM sqlite_master WHERE type='table'"
                            ).fetchall()
                        ]
                        parts = []
                        for table in sorted(tables):
                            count = conn.execute(
                                f'SELECT COUNT(*) FROM "{table}"'  # noqa: S608 - table names come from sqlite_master, never user input
                            ).fetchone()[0]
                            try:
                                maximum = conn.execute(
                                    f'SELECT MAX(rowid) FROM "{table}"'  # noqa: S608 - see above
                                ).fetchone()[0]
                            except Exception:
                                maximum = None
                            parts.append(f"{table}:{count}:{maximum}")
                        snapshot[key + "#rows"] = ";".join(parts)
                    finally:
                        conn.close()
                except Exception as exc:
                    snapshot[key + "#rows"] = f"unreadable:{type(exc).__name__}"
    return snapshot


@pytest.fixture(scope="session", autouse=True)
def _real_assistant_jobs_state_unchanged():
    """Fail the session if any test changed the real data/assistant or data/jobs (R-40, 14-01 D-17)."""
    before = _real_state_snapshot()
    yield
    after = _real_state_snapshot()
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if changed:
        raise AssertionError(f"tests changed the real assistant/jobs state: {', '.join(changed)}")
