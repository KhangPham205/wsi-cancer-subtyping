"""Slide manager: LRU eviction, error cleanup, cache invalidation, metadata."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.errors import SlideCorruptedError, SlideUnsupportedError
from app.services.slide_manager import SlideManager
from app.services.slide_registry import SlideRegistry
from app.services.tile_service import TileService
from tests.conftest import make_corrupt_svs, make_pyramidal_tiff


def _build_manager(data_dir: Path, max_open: int = 2) -> tuple[SlideManager, SlideRegistry]:
    reg = SlideRegistry(data_dir)
    ts = TileService()
    mgr = SlideManager(reg, ts, max_open_slides=max_open, openslide_cache_bytes=0)
    return mgr, reg


def test_metadata_extraction(data_dir: Path, wsi_path: Path) -> None:
    mgr, reg = _build_manager(data_dir)
    sid = reg.discover()[0].slide_id
    meta = mgr.get_metadata(sid)
    assert meta.width == 4096 and meta.height == 4096
    assert meta.level_count >= 1
    assert meta.level_dimensions[0] == [4096, 4096]
    assert meta.level_downsamples[0] == pytest.approx(1.0)
    assert meta.dzi_url.endswith("/slide.dzi")
    mgr.close_all()


def test_lru_eviction(data_dir: Path) -> None:
    paths = [make_pyramidal_tiff(data_dir / f"s{i}.tif", base=2048, num_levels=2) for i in range(3)]
    mgr, reg = _build_manager(data_dir, max_open=2)
    ids = [r.slide_id for r in reg.discover()]
    for sid in ids:
        mgr.get_metadata(sid)
    # Cache must not exceed capacity; the least-recently-used slide was evicted.
    assert len(mgr._cache) <= 2
    # The two most recently used remain.
    assert ids[1] in mgr._cache and ids[2] in mgr._cache
    assert ids[0] not in mgr._cache
    mgr.close_all()


def test_cleanup_after_openslide_error(data_dir: Path) -> None:
    make_corrupt_svs(data_dir / "broken.svs")
    mgr, reg = _build_manager(data_dir)
    sid = reg.discover()[0].slide_id
    with pytest.raises((SlideUnsupportedError, SlideCorruptedError)):
        mgr.get_metadata(sid)
    # No leaked handle for the failed open.
    assert len(mgr._cache) == 0
    mgr.close_all()


def test_cache_invalidation_on_change(data_dir: Path) -> None:
    p = make_pyramidal_tiff(data_dir / "mutable.tif", base=4096, num_levels=3)
    mgr, reg = _build_manager(data_dir)
    sid = reg.discover()[0].slide_id
    meta1 = mgr.get_metadata(sid)
    assert meta1.width == 4096
    # Replace the file with a different size; mtime/size change -> new version.
    make_pyramidal_tiff(p, base=2048, num_levels=2)
    meta2 = mgr.get_metadata(sid)
    assert meta2.width == 2048
    mgr.close_all()


def test_close_all_releases_handles(data_dir: Path, wsi_path: Path) -> None:
    mgr, reg = _build_manager(data_dir)
    sid = reg.discover()[0].slide_id
    mgr.get_metadata(sid)
    assert len(mgr._cache) == 1
    mgr.close_all()
    assert len(mgr._cache) == 0
