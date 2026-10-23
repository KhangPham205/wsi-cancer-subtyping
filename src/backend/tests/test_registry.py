"""Slide registry: discovery, stable IDs, path safety, symlinks."""

from __future__ import annotations

import logging
import os
import statistics
import time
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


def test_stat_error_log_has_no_file_name(
    data_dir: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """06-REVIEW WR-08: a stat failure logs the exception class only, never a file name or a path."""
    secret = "SYNTH-secret-slide-name"
    unreadable = data_dir / f"{secret}.svs"
    unreadable.write_bytes(b"x")

    def fail(self: SlideRegistry, path: Path) -> None:
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(SlideRegistry, "_make_record", fail)
    with caplog.at_level(logging.DEBUG, logger="app.services.slide_registry"):
        assert SlideRegistry(data_dir).discover() == []
    records = [r for r in caplog.records if r.name == "app.services.slide_registry"]
    assert records, "the stat failure must still be logged"
    text = " ".join(r.getMessage() for r in records) + " " + caplog.text
    assert "PermissionError" in text
    assert secret not in text
    assert str(data_dir) not in text
    assert str(data_dir.resolve()) not in text
    assert ".svs" not in text


def test_new_slide_in_nested_dir_is_discovered_without_restart(data_dir: Path, wsi_path: Path) -> None:
    """18 D-13: a slide published into data/raw/tcga_nsclc/slides/<file_id>/ is listed by the same registry."""
    reg = SlideRegistry(data_dir)
    assert [r.display_name for r in reg.discover()] == ["sample"]

    time.sleep(0.02)  # stay clear of the filesystem timestamp granularity
    nested = data_dir / "tcga_nsclc" / "slides" / "file-0001"
    nested.mkdir(parents=True)
    make_pyramidal_tiff(nested / "x.tif", base=512, num_levels=2)

    names = {r.display_name for r in reg.discover()}
    assert names == {"sample", "x"}

    # A second slide dropped into the already known nested directory is seen too.
    time.sleep(0.02)
    make_pyramidal_tiff(nested / "y.tif", base=512, num_levels=2)
    assert {r.display_name for r in reg.discover()} == {"sample", "x", "y"}


def test_unchanged_tree_reuses_cache(data_dir: Path, wsi_path: Path) -> None:
    nested = data_dir / "cohort" / "slides"
    nested.mkdir(parents=True)
    make_pyramidal_tiff(nested / "a.tif", base=512, num_levels=2)
    reg = SlideRegistry(data_dir)
    first = reg.discover()
    assert reg.discover() is first


def test_symlinked_directory_is_not_entered_by_signature(data_dir: Path, wsi_path: Path, tmp_path: Path) -> None:
    """The signature never follows a directory symlink: a change behind the link does not re-key the cache."""
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    os.symlink(outside, data_dir / "linked", target_is_directory=True)
    reg = SlideRegistry(data_dir)
    before = reg._tree_signature()
    time.sleep(0.02)
    (outside / "sub").mkdir()
    assert reg._tree_signature() == before


def test_tree_signature_cost_is_bounded(tmp_path: Path) -> None:
    """300 nested directories: the signature stays well under 50 ms (median of 5 calls)."""
    root = tmp_path / "many"
    for i in range(30):
        for j in range(10):
            (root / f"c{i:02d}" / f"s{j:02d}").mkdir(parents=True)
    reg = SlideRegistry(root)
    reg._tree_signature()  # warm the dentry cache
    timings = []
    for _ in range(5):
        t0 = time.perf_counter()
        reg._tree_signature()
        timings.append(time.perf_counter() - t0)
    assert statistics.median(timings) < 0.05
