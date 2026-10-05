"""Shared Phase 2 patch-manifest reader/writer."""

from __future__ import annotations

import json

import h5py
import numpy as np
import pytest
from wsi_ai.imaging.patch_extraction import PatchExtractionConfig, read_patch
from wsi_ai.imaging.patch_manifest import (
    MANIFEST_FILENAME,
    PATCHES_H5_FILENAME,
    PatchManifestError,
    list_patch_manifests,
    load_patch_manifest,
)


def test_roundtrip_and_row_order(manifest, slide_path):
    assert manifest.patch_count == 16  # 1024x1024 slide, 256px non-overlapping
    assert manifest.patch_ids[0] == "p000000"
    # Row-major grid order.
    assert list(manifest.x_level0[:4]) == [0, 256, 512, 768]
    assert list(manifest.y_level0[:4]) == [0, 0, 0, 0]
    assert manifest.metadata["coordinate_system"] == "level0_wsi_pixels"
    assert manifest.read_config().output_width == 256


def test_patch_record_reads_same_pixels_as_phase2(manifest, slide_path):
    import openslide

    osr = openslide.OpenSlide(str(slide_path))
    try:
        rec = manifest.patch_record(5)
        img = read_patch(osr, rec, PatchExtractionConfig(output_width=256, output_height=256))
        direct = osr.read_region((int(manifest.x_level0[5]), int(manifest.y_level0[5])), 0, (256, 256))
    finally:
        osr.close()
    assert np.array_equal(np.asarray(img), np.asarray(direct.convert("RGB")))


def test_fingerprint_is_stable_and_content_sensitive(manifest):
    reloaded = load_patch_manifest(manifest.directory)
    assert reloaded.fingerprint == manifest.fingerprint
    with h5py.File(manifest.directory / PATCHES_H5_FILENAME, "r+") as f:
        f["x_level0"][0] = 1
    changed = load_patch_manifest(manifest.directory)
    assert changed.fingerprint != manifest.fingerprint


def test_publish_leaves_no_temporary_directories(manifest, processed_dir):
    slide_dir = processed_dir / manifest.slide_id
    assert [p.name for p in slide_dir.iterdir()] == [manifest.extraction_id]


def test_list_patch_manifests_ignores_temp_and_foreign(manifest, processed_dir):
    slide_dir = processed_dir / manifest.slide_id
    (slide_dir / ".ext_0000000000000000.tmp-abc").mkdir()
    (slide_dir / "features").mkdir()
    found = list_patch_manifests(processed_dir, manifest.slide_id)
    assert [m["extraction_id"] for m in found] == [manifest.extraction_id]
    assert list_patch_manifests(processed_dir, "slide_0000000000000000") == []


def test_missing_files_rejected(manifest):
    (manifest.directory / PATCHES_H5_FILENAME).unlink()
    with pytest.raises(PatchManifestError):
        load_patch_manifest(manifest.directory)


def test_count_mismatch_rejected(manifest):
    path = manifest.directory / MANIFEST_FILENAME
    meta = json.loads(path.read_text())
    meta["patch_count"] = 99
    path.write_text(json.dumps(meta))
    with pytest.raises(PatchManifestError, match="declares 99"):
        load_patch_manifest(manifest.directory)


def test_wrong_coordinate_system_rejected(manifest):
    path = manifest.directory / MANIFEST_FILENAME
    meta = json.loads(path.read_text())
    meta["coordinate_system"] = "mask_pixels"
    path.write_text(json.dumps(meta))
    with pytest.raises(PatchManifestError, match="coordinate system"):
        load_patch_manifest(manifest.directory)


def test_rewrite_replaces_atomically(slide_path, data_dir, processed_dir):
    from conftest import build_manifest

    first = build_manifest(slide_path, data_dir, processed_dir)
    second = build_manifest(slide_path, data_dir, processed_dir)
    assert first.extraction_id == second.extraction_id
    assert second.fingerprint == first.fingerprint
    assert len(list((processed_dir / first.slide_id).iterdir())) == 1


def _build_target_mode_manifest(tmp_path, slide_mpp):
    """Write a manifest for a target_mpp=0.5 extraction of a synthetic slide at ``slide_mpp``."""
    from wsi_ai.imaging.patch_extraction import ExtractionResolutionMode
    from wsi_ai.imaging.patch_manifest import compute_extraction_id, write_patch_manifest
    from wsi_ai.imaging.patch_sampling import PatchGridConfig, generate_patch_grid

    config = PatchExtractionConfig(
        resolution_mode=ExtractionResolutionMode.TARGET_MPP,
        target_mpp_x=0.5,
        target_mpp_y=0.5,
    )
    result = generate_patch_grid(
        PatchGridConfig(extraction=config), 1024, 1024, [1.0, 2.0], slide_mpp, slide_mpp
    )
    extraction_id = compute_extraction_id(
        "slide_0123456789abcdef", config, None, None,
        mpp_tolerance_applied=result.mpp_tolerance_applied,
    )
    out = write_patch_manifest(
        tmp_path / "slide_0123456789abcdef" / extraction_id,
        slide_id="slide_0123456789abcdef",
        slide_version="v1",
        slide_width=1024,
        slide_height=1024,
        extraction_id=extraction_id,
        tissue_mask_id=None,
        config=config,
        result=result,
    )
    return out, result


def test_resolution_block_written_not_in_fingerprint(tmp_path):
    out, _ = _build_target_mode_manifest(tmp_path, 0.5023)
    with_block = load_patch_manifest(out)
    res = with_block.metadata["resolution"]
    assert res["mpp_tolerance_applied"] is True
    assert res["effective_mpp_x"] == pytest.approx(0.5023)
    assert res["relative_mpp_error_x"] == pytest.approx(0.0046)
    assert res["target_mpp_x"] == 0.5 and res["mpp_tolerance"] == 0.05
    assert res["resolution_mode"] == "target_mpp"

    path = out / MANIFEST_FILENAME
    meta = json.loads(path.read_text())
    del meta["resolution"]
    path.write_text(json.dumps(meta))
    without_block = load_patch_manifest(out)
    assert without_block.fingerprint == with_block.fingerprint


def test_manifest_without_resolution_block_loads(manifest):
    path = manifest.directory / MANIFEST_FILENAME
    meta = json.loads(path.read_text())
    meta.pop("resolution", None)  # what every pre-HYG-02 manifest looks like
    path.write_text(json.dumps(meta))
    old = load_patch_manifest(manifest.directory)
    assert old.summary()["resolution"] is None
    assert old.read_config().mpp_tolerance == 0.05


def test_native_manifest_resolution_has_null_targets(manifest):
    res = manifest.metadata["resolution"]
    assert res["resolution_mode"] == "native_level"
    assert res["target_mpp_x"] is None and res["mpp_tolerance"] is None
    assert res["mpp_tolerance_applied"] is False
    assert "mpp_tolerance" not in manifest.extraction_config


def test_tolerance_manifest_extraction_config_has_mpp_tolerance(tmp_path):
    out, _ = _build_target_mode_manifest(tmp_path, 0.5023)
    loaded = load_patch_manifest(out)
    assert loaded.extraction_config["mpp_tolerance"] == 0.05
    assert loaded.read_config().mpp_tolerance == 0.05

    out2, result = _build_target_mode_manifest(tmp_path / "plain", 0.499)
    assert result.mpp_tolerance_applied is False
    assert "mpp_tolerance" not in load_patch_manifest(out2).extraction_config
