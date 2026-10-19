"""Phase 10 (10-04): torch-free heatmap renderer ``wsi_ai.visualization`` (D-04..D-07)."""

from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from wsi_ai.visualization import (
    HEATMAP_RENDERER_VERSION,
    PUOR_RGB,
    VIRIDIS_RGB,
    HeatmapError,
    cell_indices,
    descending_rank,
    encode_png,
    grid_from_manifest,
    lut,
    normalize,
    render_rgba,
    top_pct_mask,
)

AI_ROOT = Path(__file__).resolve().parents[1]


def _manifest(
    xs,
    ys,
    *,
    stride=None,
    footprint=(256, 256),
    config_stride=None,
    dims=(46000, 32914),
):
    metadata: dict = {
        "footprint": {"width": footprint[0], "height": footprint[1]},
        "original_dimensions": {"width": dims[0], "height": dims[1]},
        "extraction_config": {},
    }
    if stride is not None:
        metadata["stride"] = stride
    if config_stride is not None:
        metadata["extraction_config"] = {"stride_x": config_stride[0], "stride_y": config_stride[1]}
    n = len(xs)
    return SimpleNamespace(
        metadata=metadata,
        x_level0=np.asarray(xs, dtype=np.int64),
        y_level0=np.asarray(ys, dtype=np.int64),
        width_level0=np.full(n, footprint[0], dtype=np.int64),
        height_level0=np.full(n, footprint[1], dtype=np.int64),
        patch_ids=[f"p{i:06d}" for i in range(n)],
        patch_count=n,
    )


def _small_manifest():
    """A 4 x 3 grid at origin (2560, 1024) with cell 256, one patch missing from the corner."""
    xs, ys = [], []
    for row in range(3):
        for col in range(4):
            if (row, col) == (2, 3):
                continue
            xs.append(2560 + 256 * col)
            ys.append(1024 + 256 * row)
    return _manifest(xs, ys, stride={"x": 256, "y": 256})


def test_grid_from_manifest_basic() -> None:
    grid = grid_from_manifest(_small_manifest())
    assert (grid.origin_x, grid.origin_y) == (2560, 1024)
    assert (grid.cell_w, grid.cell_h) == (256, 256)
    assert (grid.cols, grid.rows) == (4, 3)
    assert (grid.level0_width, grid.level0_height) == (46000, 32914)
    assert (grid.footprint_w, grid.footprint_h) == (256, 256)
    assert grid.overlap is False
    assert grid.to_dict()["origin_x"] == 2560
    assert grid.to_dict()["overlap"] is False


def test_grid_stride_dict_format() -> None:
    xs, ys = [0, 100, 200], [0, 0, 0]
    # stride dict wins over extraction_config and footprint
    m = _manifest(xs, ys, stride={"x": 100, "y": 50}, config_stride=(7, 7), footprint=(32, 32))
    g = grid_from_manifest(m)
    assert (g.cell_w, g.cell_h) == (100, 50)
    # integer stride is accepted
    g = grid_from_manifest(_manifest(xs, ys, stride=100, footprint=(32, 32)))
    assert (g.cell_w, g.cell_h) == (100, 100)
    # no stride key: extraction_config stride_x/y
    g = grid_from_manifest(_manifest(xs, ys, config_stride=(100, 100), footprint=(32, 32)))
    assert (g.cell_w, g.cell_h) == (100, 100)
    # neither: footprint
    g = grid_from_manifest(_manifest([0, 32, 64], [0, 0, 0], footprint=(32, 32)))
    assert (g.cell_w, g.cell_h) == (32, 32)


def test_render_png_size_alpha_and_top_colour() -> None:
    manifest = _small_manifest()
    grid = grid_from_manifest(manifest)
    cells = cell_indices(grid, manifest.x_level0, manifest.y_level0)
    values = np.arange(manifest.patch_count, dtype=np.float64)
    values01 = normalize(values, "rank")
    top_index = int(np.argmax(values))
    rgba = render_rgba(grid, cells, values01, np.ones(manifest.patch_count, dtype=bool), "viridis")
    assert rgba.shape == (grid.rows, grid.cols, 4) and rgba.dtype == np.uint8

    first = encode_png(rgba)
    assert first == encode_png(rgba.copy())
    image = Image.open(io.BytesIO(first))
    assert image.mode == "RGBA"
    assert image.size == (grid.cols, grid.rows)
    pixels = np.asarray(image)
    assert pixels[2, 3, 3] == 0  # the missing corner cell stays transparent
    top_row, top_col = divmod(int(cells[top_index]), grid.cols)
    assert pixels[top_row, top_col, 3] == 255
    assert tuple(int(c) for c in pixels[top_row, top_col, :3]) == tuple(int(c) for c in VIRIDIS_RGB[255])
    assert not image.info.get("text")


def test_render_rgba_mask_leaves_filtered_cells_transparent() -> None:
    manifest = _small_manifest()
    grid = grid_from_manifest(manifest)
    cells = cell_indices(grid, manifest.x_level0, manifest.y_level0)
    values = np.arange(manifest.patch_count, dtype=np.float64)
    mask = top_pct_mask(descending_rank(values), 20)
    rgba = render_rgba(grid, cells, normalize(values, "rank"), mask, "viridis")
    assert int((rgba[..., 3] == 255).sum()) == int(mask.sum())


def test_viridis_endpoints() -> None:
    assert np.abs(VIRIDIS_RGB[0].astype(int) - np.array([68, 1, 84])).max() <= 2
    assert np.abs(VIRIDIS_RGB[255].astype(int) - np.array([253, 231, 37])).max() <= 2
    assert VIRIDIS_RGB.shape == (256, 3) and VIRIDIS_RGB.dtype == np.uint8
    assert PUOR_RGB.shape == (256, 3) and PUOR_RGB.dtype == np.uint8


def test_lut_rejects_unknown_map() -> None:
    assert lut("viridis") is VIRIDIS_RGB
    assert lut("puor") is PUOR_RGB
    for bad in ("jet", "rainbow", "gray", ""):
        with pytest.raises(ValueError):
            lut(bad)  # type: ignore[arg-type]


def test_heatmap_error_rejects_unknown_reason() -> None:
    assert HeatmapError("grid_misaligned").reason == "grid_misaligned"
    with pytest.raises(ValueError):
        HeatmapError("not_a_reason")


def test_renderer_version_pinned() -> None:
    assert HEATMAP_RENDERER_VERSION == "heatmap-1.0.0"


def test_visualization_import_is_torch_free() -> None:
    code = (
        "import sys; import wsi_ai.visualization; "
        "import wsi_ai.privacy, wsi_ai.datasets.tcga_nsclc, wsi_ai.models.model_card, wsi_ai.inference.results; "
        "bad = [m for m in ('torch', 'timm', 'scipy') if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    result = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]
