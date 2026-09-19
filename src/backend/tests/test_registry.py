"""Slide registry: discovery, stable IDs, path safety, symlinks."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.errors import SlideNotFoundError
from app.services.slide_registry import SlideRegistry
from tests.conftest import make_corrupt_svs, make_pyramidal_tiff


def test_discovery_finds_supported(data_dir: Path, wsi_path: Path) -> None:
    reg = SlideRegistry(data_dir)
    records = reg.discover()
    assert len(records) == 1
    assert records[0].abs_path == wsi_path.resolve()
    assert records[0].display_name == "sample"


def test_discovery_skips_unsupported(data_dir: Path, wsi_path: Path) -> None:
    (data_dir / "notes.txt").write_text("ignore me")
    (data_dir / "image.png").write_bytes(b"\x89PNG")
    reg = SlideRegistry(data_dir)
    assert len(reg.discover()) == 1


def test_stable_id_across_instances(data_dir: Path, wsi_path: Path) -> None:
    r1 = SlideRegistry(data_dir).discover()
    r2 = SlideRegistry(data_dir).discover()
    assert r1[0].slide_id == r2[0].slide_id
    # Opaque: no path components, fixed prefix.
    assert r1[0].slide_id.startswith("slide_")
    assert "/" not in r1[0].slide_id and "\\" not in r1[0].slide_id


def test_unknown_slide_id_raises(data_dir: Path, wsi_path: Path) -> None:
    reg = SlideRegistry(data_dir)
    with pytest.raises(SlideNotFoundError):
        reg.resolve("slide_deadbeefdeadbeef")


def test_symlink_escape_skipped(data_dir: Path, wsi_path: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.tif"
    outside.write_bytes(b"secret")
    link = data_dir / "escape.tif"
    os.symlink(outside, link)
    reg = SlideRegistry(data_dir)
    ids = {r.slide_id for r in reg.discover()}
    assert link.name not in {r.display_name for r in reg.discover()}
    # The real slide is still discovered; the escaping symlink is not.
    assert len(reg.discover()) == 1
    assert "escape" not in ids


def test_missing_slide_after_delete(data_dir: Path, wsi_path: Path) -> None:
    reg = SlideRegistry(data_dir)
    rec = reg.discover()[0]
    wsi_path.unlink()
    with pytest.raises(SlideNotFoundError):
        reg.resolve(rec.slide_id)


def test_corrupt_svs_listed_but_unopenable(data_dir: Path) -> None:
    # A .svs with garbage is discovered (stat-only) but will fail on open.
    make_corrupt_svs(data_dir / "broken.svs")
    reg = SlideRegistry(data_dir)
    records = reg.discover()
    assert len(records) == 1
    assert records[0].display_name == "broken"
