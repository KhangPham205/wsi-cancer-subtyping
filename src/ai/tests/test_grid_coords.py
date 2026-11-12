"""Grid coordinates for context mixers (Phase 19, 19-S1 D4/D12-grid).

Synthetic only: every case builds integer lattices or synthetic feature
caches in tmp dirs. Nothing here measures model quality or performance, and no
cohort data is touched.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from wsi_ai.features.feature_store import FEATURE_MANIFEST, FeatureCacheIdentity, FeatureCacheWriter
from wsi_ai.imaging.patch_manifest import PatchManifest
from wsi_ai.models.coords import (
    CoordinateGridError,
    coords_for_cache,
    grid_coords,
    level0_stride_for_cache,
)

AI_ROOT = Path(__file__).resolve().parents[1]
COORDS_SOURCE = AI_ROOT / "wsi_ai" / "models" / "coords.py"

PATCH_CFG = {
    "output_width": 256,
    "output_height": 256,
    "resolution_mode": "native_level",
    "target_mpp_x": None,
    "target_mpp_y": None,
    "native_level": 0,
    "stride_x": 256,
    "stride_y": 256,
    "min_tissue_fraction": 0.0,
    "boundary_policy": "skip",
    "max_patch_count": 100_000,
}


def _manifest(
    slide_id: str,
    xs: np.ndarray,
    ys: np.ndarray,
    *,
    extraction_id: str = "ext_" + "c" * 16,
    fingerprint: str = "c" * 64,
    config: dict | None = None,
) -> PatchManifest:
    n = int(xs.shape[0])
    return PatchManifest(
        directory=Path("/nonexistent"),
        metadata={
            "slide_id": slide_id,
            "slide_version": "1:1:1",
            "extraction_id": extraction_id,
            "extraction_config": dict(PATCH_CFG if config is None else config),
            "native_level": 0,
            "native_level_downsample": 1.0,
            "footprint": {"width": 256, "height": 256},
            "coordinate_system": "level0_wsi_pixels",
            "patch_count": n,
        },
        patch_ids=[f"p{i:06d}" for i in range(n)],
        x_level0=np.asarray(xs, dtype=np.int64),
        y_level0=np.asarray(ys, dtype=np.int64),
        width_level0=np.full(n, 256, np.int64),
        height_level0=np.full(n, 256, np.int64),
        output_width=256,
        output_height=256,
        tissue_fraction=np.ones(n, np.float32),
        _fingerprint=fingerprint,
    )


def _write_patch_manifest(
    processed: Path,
    slide_id: str,
    extraction_id: str,
    stride_x,
    stride_y,
    *,
    raw: dict | None = None,
) -> Path:
    """Write the sibling ``<slide>/<extraction_id>/patch_manifest.json`` (read-only layout)."""
    pm_dir = processed / slide_id / extraction_id
    pm_dir.mkdir(parents=True, exist_ok=True)
    payload = raw if raw is not None else {"stride": {"x": stride_x, "y": stride_y}}
    path = pm_dir / "patch_manifest.json"
    path.write_text(json.dumps(payload))
    return path


def _write_cache(
    processed: Path,
    slide_id: str,
    xs: np.ndarray,
    ys: np.ndarray,
    *,
    config: dict | None = None,
    fingerprint: str = "c" * 64,
    extraction_id: str = "ext_" + "c" * 16,
    top_stride: tuple | None = (256, 256),
    write_patch: bool = True,
    patch_raw: dict | None = None,
):
    manifest = _manifest(
        slide_id, xs, ys, extraction_id=extraction_id, config=config, fingerprint=fingerprint
    )
    identity = FeatureCacheIdentity.build(
        manifest,
        encoder_id="enc_test",
        encoder_version="0.0.1",
        encoder_weights_sha256="weights-enc_test",
        preprocessing_fingerprint="fp-enc_test",
    )
    dim = 4
    n = int(xs.shape[0])
    emb = np.arange(n * dim, dtype=np.float32).reshape(n, dim)
    with FeatureCacheWriter(processed, identity, manifest, dim, {"encoder_id": "enc_test"}) as w:
        w.write_batch(np.arange(n), emb)
        entry = w.commit({"note": "synthetic"})
    if write_patch:
        if patch_raw is not None:
            pm_dir = processed / slide_id / extraction_id
            pm_dir.mkdir(parents=True, exist_ok=True)
            (pm_dir / "patch_manifest.json").write_text(json.dumps(patch_raw))
        elif top_stride is not None:
            _write_patch_manifest(processed, slide_id, extraction_id, top_stride[0], top_stride[1])
    return entry


# --------------------------------------------------------------------------- #
# grid_coords
# --------------------------------------------------------------------------- #


def test_exact_integer_grid_on_regular_lattice() -> None:
    xs = np.array([0, 256, 512, 0, 256, 512], dtype=np.int64)
    ys = np.array([0, 0, 0, 256, 256, 256], dtype=np.int64)
    assert grid_coords(xs, ys, 256, 256).tolist() == [
        [0, 0],
        [0, 1],
        [0, 2],
        [1, 0],
        [1, 1],
        [1, 2],
    ]


def test_grid_cells_are_relative_to_bag_minimum() -> None:
    xs = np.array([1024, 1280], dtype=np.int64)
    ys = np.array([2048, 2048], dtype=np.int64)
    assert grid_coords(xs, ys, 256, 256).tolist() == [[0, 0], [0, 1]]


def test_non_integer_cell_raises() -> None:
    with pytest.raises(CoordinateGridError):
        grid_coords([0, 100], [0, 0], 256, 256)
    with pytest.raises(CoordinateGridError):
        grid_coords([0, 0], [0, 100], 256, 256)


def test_duplicate_cell_raises() -> None:
    with pytest.raises(CoordinateGridError):
        grid_coords([0, 256, 0], [0, 0, 0], 256, 256)


def test_single_patch_bag_is_origin() -> None:
    out = grid_coords([100], [200], 256, 256)
    assert out.tolist() == [[0, 0]]
    assert out.dtype == np.int64


# --------------------------------------------------------------------------- #
# coords_for_cache (19-08: level-0 stride from the source patch manifest)
# --------------------------------------------------------------------------- #


def test_coords_for_cache_reads_level0_stride_with_none_extraction_config(tmp_path: Path) -> None:
    """Real-manifest shape: top-level stride 507, ``extraction_config.stride_x/y`` None."""
    xs = np.array([0, 507, 0, 507], dtype=np.int64)
    ys = np.array([0, 0, 507, 507], dtype=np.int64)
    config = dict(PATCH_CFG)
    config["stride_x"] = None
    config["stride_y"] = None
    entry = _write_cache(
        tmp_path / "processed", "slide_test_grid", xs, ys, config=config, top_stride=(507, 507)
    )
    assert level0_stride_for_cache(entry) == (507, 507)
    assert coords_for_cache(entry).tolist() == [[0, 0], [0, 1], [1, 0], [1, 1]]


def test_coords_for_cache_ignores_extraction_config_stride(tmp_path: Path) -> None:
    """An output-pixel ``extraction_config`` stride (224) is ignored; level-0 507 wins."""
    xs = np.array([0, 507, 0, 507], dtype=np.int64)
    ys = np.array([0, 0, 507, 507], dtype=np.int64)
    config = dict(PATCH_CFG)
    config["stride_x"] = 224
    config["stride_y"] = 224
    entry = _write_cache(
        tmp_path / "processed", "slide_test_grid", xs, ys, config=config, top_stride=(507, 507)
    )
    assert level0_stride_for_cache(entry) == (507, 507)
    assert coords_for_cache(entry).tolist() == [[0, 0], [0, 1], [1, 0], [1, 1]]


def test_coords_for_cache_missing_extraction_id_raises(tmp_path: Path) -> None:
    xs = np.array([0, 507], dtype=np.int64)
    ys = np.array([0, 0], dtype=np.int64)
    entry = _write_cache(
        tmp_path / "processed", "slide_test_grid", xs, ys, top_stride=(507, 507)
    )
    entry.manifest["source_patch_manifest"] = dict(
        entry.manifest["source_patch_manifest"]
    )
    del entry.manifest["source_patch_manifest"]["extraction_id"]
    with pytest.raises(CoordinateGridError) as excinfo:
        coords_for_cache(entry)
    assert "extraction_id" in str(excinfo.value)
    assert "slide_test_grid" not in str(excinfo.value)


def test_coords_for_cache_missing_patch_manifest_file_raises(tmp_path: Path) -> None:
    xs = np.array([0, 507], dtype=np.int64)
    ys = np.array([0, 0], dtype=np.int64)
    entry = _write_cache(
        tmp_path / "processed", "slide_test_grid", xs, ys, top_stride=(507, 507), write_patch=False
    )
    with pytest.raises(CoordinateGridError) as excinfo:
        coords_for_cache(entry)
    assert "slide_test_grid" not in str(excinfo.value)


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"stride": None},
        {"stride": {"x": None, "y": 507}},
        {"stride": {"x": 507, "y": None}},
        {"stride": {"y": 507}},
        {"stride": {"x": 507}},
    ],
)
def test_coords_for_cache_missing_stride_raises(tmp_path: Path, raw) -> None:
    xs = np.array([0, 507], dtype=np.int64)
    ys = np.array([0, 0], dtype=np.int64)
    entry = _write_cache(
        tmp_path / "processed", "slide_test_grid", xs, ys, top_stride=(507, 507), patch_raw=raw
    )
    with pytest.raises(CoordinateGridError) as excinfo:
        coords_for_cache(entry)
    assert "slide_test_grid" not in str(excinfo.value)


@pytest.mark.parametrize(
    "stride_x,stride_y", [(0, 507), (507, 0), (-507, 507), (507, -1), (None, 507), (507, None)]
)
def test_coords_for_cache_non_positive_stride_raises(
    tmp_path: Path, stride_x, stride_y
) -> None:
    xs = np.array([0, 507], dtype=np.int64)
    ys = np.array([0, 0], dtype=np.int64)
    entry = _write_cache(
        tmp_path / "processed",
        "slide_test_grid",
        xs,
        ys,
        top_stride=(stride_x, stride_y),
    )
    with pytest.raises(CoordinateGridError) as excinfo:
        coords_for_cache(entry)
    assert "slide_test_grid" not in str(excinfo.value)


@pytest.mark.parametrize(
    "stride_x,stride_y",
    [("507", 507), (507.0, 507), (507.5, 507), (True, 507), (507, False), ([507], 507)],
)
def test_coords_for_cache_non_int_stride_raises(tmp_path: Path, stride_x, stride_y) -> None:
    xs = np.array([0, 507], dtype=np.int64)
    ys = np.array([0, 0], dtype=np.int64)
    entry = _write_cache(
        tmp_path / "processed",
        "slide_test_grid",
        xs,
        ys,
        top_stride=(stride_x, stride_y),
    )
    with pytest.raises(CoordinateGridError) as excinfo:
        coords_for_cache(entry)
    assert "slide_test_grid" not in str(excinfo.value)


def test_coords_for_cache_manifest_keeps_synthetic_shape(tmp_path: Path) -> None:
    """The synthetic cache carries the real manifest nesting (source_patch_manifest)."""
    xs = np.array([0, 256], dtype=np.int64)
    ys = np.array([0, 0], dtype=np.int64)
    entry = _write_cache(tmp_path / "processed", "slide_test_grid", xs, ys)
    raw = json.loads((entry.directory / FEATURE_MANIFEST).read_text())
    assert raw["source_patch_manifest"]["extraction_config"]["stride_x"] == 256
    assert raw["source_patch_manifest"]["extraction_config"]["stride_y"] == 256


# --------------------------------------------------------------------------- #
# torch-free (D11 seam)
# --------------------------------------------------------------------------- #


def test_coords_source_has_no_torch_import() -> None:
    source = COORDS_SOURCE.read_text()
    assert "import torch" not in source
    assert "from torch" not in source


def test_importing_coords_does_not_import_torch() -> None:
    code = (
        "import sys; import wsi_ai.models.coords; "
        "bad = [m for m in sys.modules if m == 'torch' or m.startswith('torch.')]; "
        "assert not bad, f'torch was imported: {bad}'"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    result = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]
