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
    # the real data/processed directory.
    return Settings(
        data_dir=data_dir,
        processed_dir=tmp_path / "processed",
        models_dir=tmp_path / "models",
        encoder_weights_dir=tmp_path / "encoders",
        jobs_dir=tmp_path / "jobs",
        ai_worker_enabled=False,
        max_open_slides=2,
        openslide_cache_bytes=0,
        cors_origins="*",
    )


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
    """
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")
    monkeypatch.setenv("WSI_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(tmp_path / "eval_locks"))
    monkeypatch.setenv("WSI_SPLITS_DIR", str(tmp_path / "splits"))
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(tmp_path))
    monkeypatch.setenv("WSI_PROCESSED_DIR", str(tmp_path / "processed"))
    monkeypatch.setenv("WSI_MODELS_DIR", str(tmp_path / "models"))
