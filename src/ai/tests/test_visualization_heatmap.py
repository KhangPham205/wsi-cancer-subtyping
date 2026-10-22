"""Phase 10 (10-04): torch-free heatmap renderer ``wsi_ai.visualization`` (D-04..D-07)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

import wsi_ai.visualization.heatmap as hm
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


def _attention(n: int = 6, c: int = 2, names=("LUAD", "LUSC"), with_contribution: bool = True):
    rng = np.random.default_rng(0)
    attention = np.full(n, 1.0 / n, dtype=np.float32)
    contribution = rng.normal(size=(n, c)).astype(np.float32) if with_contribution else None
    return hm.AttentionData(
        attention=attention,
        x_level0=np.arange(n, dtype=np.int64) * 256,
        y_level0=np.zeros(n, dtype=np.int64),
        width_level0=np.full(n, 256, dtype=np.int64),
        height_level0=np.full(n, 256, dtype=np.int64),
        class_contribution=contribution,
        class_names=list(names) if with_contribution else None,
    )


def test_rank_norm_ties_and_single() -> None:
    np.testing.assert_allclose(normalize([1, 2, 2, 3], "rank"), [0.0, 0.5, 0.5, 1.0])
    np.testing.assert_allclose(normalize([7.0], "rank"), [1.0])
    assert normalize([1, 2, 3], "rank").dtype == np.float32


def test_linear_norm_constant() -> None:
    np.testing.assert_allclose(normalize([4.0, 4.0, 4.0], "linear"), [1.0, 1.0, 1.0])
    np.testing.assert_allclose(normalize([0, 5, 10], "linear"), [0.0, 0.5, 1.0])
    with pytest.raises(ValueError):
        normalize([1, 2], "zscore")  # type: ignore[arg-type]


def test_descending_rank_tiebreak() -> None:
    np.testing.assert_array_equal(descending_rank([0.2, 0.5, 0.5, 0.1]), [3, 1, 2, 4])
    assert descending_rank([0.2, 0.5]).dtype == np.int64


def test_concentration_uniform_and_peaked() -> None:
    stats = hm.concentration(np.full(100, 0.01))
    assert stats["n"] == 100
    assert stats["effective_patches"] == pytest.approx(100.0)
    assert stats["effective_fraction"] == pytest.approx(1.0)
    assert stats["top10_mass"] == pytest.approx(0.10)
    assert stats["uniform_attention"] == pytest.approx(0.01)
    assert stats["near_uniform"] is True

    peaked = np.full(100, 0.1 / 99)
    peaked[7] = 0.9
    stats = hm.concentration(peaked)
    assert stats["near_uniform"] is False
    assert stats["max_attention"] == pytest.approx(0.9)
    assert stats["effective_patches"] < 2.0


def test_top_pct_mask() -> None:
    def kept(n: int, pct: float) -> int:
        return int(top_pct_mask(descending_rank(np.arange(n, dtype=float)), pct).sum())

    assert kept(10, 10) == 1
    assert kept(11, 10) == 2
    assert kept(10, 100) == 10
    assert kept(5, 50) == 3
    with pytest.raises(ValueError):
        top_pct_mask(descending_rank([1.0, 2.0]), 0)


def test_top_bottom_k_deterministic() -> None:
    values = np.array([0.5, 0.9, 0.9, 0.1, 0.1, 0.3])
    np.testing.assert_array_equal(hm.top_k(values, 3), [1, 2, 0])
    np.testing.assert_array_equal(hm.bottom_k(values, 3), [3, 4, 5])
    assert len(hm.top_k(values, 100)) == 6 and len(hm.bottom_k(values, 100)) == 6
    np.testing.assert_array_equal(hm.top_k(values, 4), hm.top_k(values, 4))
    assert hm.top_k(values, 2).dtype == np.int64


def test_contribution_margin_binary_and_multiclass() -> None:
    att = _attention(n=5, c=2)
    values, kind = hm.layer_values(att, "contribution:LUSC")
    assert kind == "contribution"
    np.testing.assert_allclose(values, att.class_contribution[:, 1] - att.class_contribution[:, 0], atol=1e-6)
    assert values.dtype == np.float32

    att3 = _attention(n=5, c=3, names=("A", "B", "C"))
    values, kind = hm.layer_values(att3, "contribution:A")
    c = att3.class_contribution
    np.testing.assert_allclose(values, c[:, 0] - (c[:, 1] + c[:, 2]) / 2.0, atol=1e-6)
    assert kind == "contribution"

    values, kind = hm.layer_values(att, "attention")
    assert kind == "attention"
    np.testing.assert_allclose(values, att.attention)


def test_unknown_contribution_class_raises() -> None:
    att = _attention()
    with pytest.raises(ValueError):
        hm.layer_values(att, "contribution:XYZ")
    with pytest.raises(ValueError):
        hm.layer_values(att, "saliency")
    bare = _attention(with_contribution=False)
    with pytest.raises(HeatmapError) as info:
        hm.layer_values(bare, "contribution:LUAD")
    assert info.value.reason == "no_class_contribution"


def test_contribution_values01_symmetric_linear() -> None:
    out = hm.contribution_values01(np.array([-2.0, 0.0, 1.0, 2.0]))
    np.testing.assert_allclose(out, [0.0, 0.5, 0.75, 1.0])
    np.testing.assert_allclose(hm.contribution_values01(np.zeros(4)), [0.5] * 4)
    assert out.dtype == np.float32


def test_legend_nine_stops() -> None:
    info = hm.legend("viridis")
    assert info["cmap"] == "viridis"
    stops = info["stops"]
    assert len(stops) == 9
    for stop in stops:
        assert len(stop) == 7 and stop[0] == "#" and stop == stop.lower()
    first = np.array([int(stops[0][i : i + 2], 16) for i in (1, 3, 5)])
    assert np.abs(first - np.array([68, 1, 84])).max() <= 2
    for i, stop in enumerate(stops):
        idx = round(i * 255 / 8)
        assert stop == "#%02x%02x%02x" % tuple(int(v) for v in VIRIDIS_RGB[idx])
    assert hm.legend("puor")["stops"][0] == "#7f3b08"
    with pytest.raises(ValueError):
        hm.legend("jet")  # type: ignore[arg-type]


def test_puor_direction() -> None:
    assert np.abs(PUOR_RGB[0].astype(int) - np.array([127, 59, 8])).max() <= 1
    assert np.abs(PUOR_RGB[255].astype(int) - np.array([45, 0, 75])).max() <= 1
    assert np.abs(PUOR_RGB[128].astype(int) - np.array([247, 247, 247])).max() <= 3


def test_grid_overlap_stride_cell() -> None:
    manifest = _manifest([0, 23, 46, 69], [0, 0, 0, 0], stride={"x": 23, "y": 23}, footprint=(32, 32))
    grid = grid_from_manifest(manifest)
    assert grid.cell_w == 23 and grid.footprint_w == 32
    assert grid.overlap is True


def test_grid_roi_origin() -> None:
    manifest = _manifest(
        [4056, 4056 + 507, 4056, 4056 + 507],
        [1014, 1014, 1014 + 507, 1014 + 507],
        stride={"x": 507, "y": 507},
        footprint=(507, 507),
        dims=(100000, 80000),
    )
    grid = grid_from_manifest(manifest)
    assert (grid.origin_x, grid.origin_y) == (4056, 1014)
    assert (grid.cols, grid.rows) == (2, 2)
    cells = cell_indices(grid, manifest.x_level0, manifest.y_level0)
    np.testing.assert_array_equal(cells, [0, 1, 2, 3])


def test_grid_misaligned_raises() -> None:
    manifest = _manifest([0, 256, 300], [0, 0, 0], stride={"x": 256, "y": 256})
    with pytest.raises(HeatmapError) as info:
        grid_from_manifest(manifest)
    assert info.value.reason == "grid_misaligned"


def test_grid_duplicate_cells_raise() -> None:
    manifest = _manifest([0, 256, 256], [0, 0, 0], stride={"x": 256, "y": 256})
    with pytest.raises(HeatmapError) as info:
        grid_from_manifest(manifest)
    assert info.value.reason == "grid_misaligned"


def test_grid_empty_manifest_is_mismatch() -> None:
    with pytest.raises(HeatmapError) as info:
        grid_from_manifest(_manifest([], [], stride={"x": 256, "y": 256}))
    assert info.value.reason == "manifest_mismatch"


def _overview_inputs():
    thumb = Image.new("RGB", (512, 512), (128, 128, 128))
    grid = hm.HeatmapGrid(
        origin_x=256,
        origin_y=256,
        cell_w=64,
        cell_h=64,
        cols=16,
        rows=16,
        level0_width=2048,
        level0_height=2048,
        footprint_w=64,
        footprint_h=64,
    )
    rgba = np.zeros((16, 16, 4), dtype=np.uint8)
    rgba[8, 8, :3] = VIRIDIS_RGB[255]
    rgba[8, 8, 3] = 255
    return thumb, grid, rgba


def test_compose_overview_alignment() -> None:
    thumb, grid, rgba = _overview_inputs()
    out = hm.compose_overview(thumb, (2048, 2048), grid, rgba)
    assert out.mode == "RGB"
    assert out.size == thumb.size
    scale = 512 / 2048
    centre = (round((256 + 64 * 8 + 32) * scale), round((256 + 64 * 8 + 32) * scale))
    assert out.getpixel(centre) != thumb.getpixel(centre)
    assert out.getpixel((10, 10)) == thumb.getpixel((10, 10))
    # alpha 0.5 blend of viridis[255] over grey 128, not an opaque paste
    blended = out.getpixel(centre)
    expected = tuple(round(0.5 * int(c) + 0.5 * 128) for c in VIRIDIS_RGB[255])
    assert all(abs(b - e) <= 2 for b, e in zip(blended, expected))
    # the input thumbnail is not modified
    assert thumb.getpixel(centre) == (128, 128, 128)


def test_compose_overview_watermark() -> None:
    thumb, grid, rgba = _overview_inputs()
    plain = hm.compose_overview(thumb, (2048, 2048), grid, rgba)
    marked = hm.compose_overview(thumb, (2048, 2048), grid, rgba, watermark="SYNTHETIC TEST FIXTURE")
    again = hm.compose_overview(thumb, (2048, 2048), grid, rgba, watermark="SYNTHETIC TEST FIXTURE")
    band = (0, 0, 512, 32)
    assert np.any(np.asarray(plain.crop(band)) != np.asarray(marked.crop(band)))
    assert np.array_equal(np.asarray(marked), np.asarray(again))
    assert marked.mode == "RGB" and marked.size == thumb.size


def test_compose_overview_accepts_numpy_thumbnail_and_rejects_bad_alpha() -> None:
    thumb, grid, rgba = _overview_inputs()
    out = hm.compose_overview(np.asarray(thumb), (2048, 2048), grid, rgba)
    assert out.size == (512, 512)
    with pytest.raises(ValueError):
        hm.compose_overview(thumb, (2048, 2048), grid, rgba, alpha=1.5)
    with pytest.raises(ValueError):
        hm.compose_overview(thumb, (0, 2048), grid, rgba)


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


# --------------------------------------------------------------------------- attention.h5 reading (10-09, D-06)
INFERENCE_ID = "inf_0123456789abcdef"
SLIDE_ID = "slide_0123456789abcdef"


def _write_attention_file(
    processed: Path,
    *,
    n: int = 6,
    attention=None,
    patch_index=None,
    contribution: bool = False,
    class_names=("LUAD", "LUSC"),
    pipeline_version: str | None = "1.1.0",
) -> Path:
    import h5py

    directory = processed / SLIDE_ID / "inference" / INFERENCE_ID
    directory.mkdir(parents=True)
    weights = np.full(n, 1.0 / n, dtype=np.float32) if attention is None else np.asarray(attention, dtype=np.float32)
    path = directory / "attention.h5"
    with h5py.File(str(path), "w") as f:
        f.create_dataset("attention", data=weights)
        f.create_dataset("patch_index", data=np.arange(n, dtype=np.int64) if patch_index is None else patch_index)
        f.create_dataset("x_level0", data=np.arange(n, dtype=np.int64) * 256)
        f.create_dataset("y_level0", data=np.zeros(n, dtype=np.int64))
        f.create_dataset("width_level0", data=np.full(n, 256, dtype=np.int64))
        f.create_dataset("height_level0", data=np.full(n, 256, dtype=np.int64))
        if contribution:
            logits = np.asarray([0.8, -0.5], dtype=np.float32)
            f.create_dataset("class_contribution", data=np.tile(logits / n, (n, 1)).astype(np.float32))
            f.create_dataset("logits", data=logits)
            f.attrs["class_names"] = json.dumps(list(class_names))
        if pipeline_version is not None:
            f.attrs["pipeline_version"] = pipeline_version
    return path


def _attention_manifest(n: int = 6, *, x=None):
    xs = np.arange(n, dtype=np.int64) * 256 if x is None else np.asarray(x, dtype=np.int64)
    return SimpleNamespace(
        x_level0=xs,
        y_level0=np.zeros(n, dtype=np.int64),
        width_level0=np.full(n, 256, dtype=np.int64),
        height_level0=np.full(n, 256, dtype=np.int64),
        patch_count=n,
    )


def test_load_attention_v10_and_v11(tmp_path: Path) -> None:
    v10 = hm.load_attention(_write_attention_file(tmp_path / "v10", pipeline_version=None))
    assert v10.class_contribution is None and v10.logits is None and v10.class_names is None
    assert v10.pipeline_version is None
    assert v10.attention.dtype == np.float32 and v10.x_level0.dtype == np.int64

    v11 = hm.load_attention(_write_attention_file(tmp_path / "v11", contribution=True))
    assert v11.class_names == ["LUAD", "LUSC"]
    assert v11.class_contribution is not None and v11.class_contribution.shape == (6, 2)
    assert np.allclose(v11.logits, [0.8, -0.5]) and v11.pipeline_version == "1.1.0"
    # the id-based entry point returns the same data
    again = hm.load_inference_attention(tmp_path / "v11", SLIDE_ID, INFERENCE_ID)
    assert np.array_equal(again.attention, v11.attention)


def test_check_alignment_mismatch(tmp_path: Path) -> None:
    att = hm.load_attention(_write_attention_file(tmp_path))
    hm.check_alignment(att, _attention_manifest())  # aligned: no error

    with pytest.raises(HeatmapError) as shifted:
        hm.check_alignment(att, _attention_manifest(x=[0, 256, 512, 769, 1024, 1280]))
    assert shifted.value.reason == "manifest_mismatch"

    with pytest.raises(HeatmapError) as longer:
        hm.check_alignment(att, _attention_manifest(7))
    assert longer.value.reason == "manifest_mismatch"

    truncated = hm.load_attention(_write_attention_file(tmp_path / "short", n=5))
    with pytest.raises(HeatmapError) as short:
        hm.check_alignment(truncated, _attention_manifest(6))
    assert short.value.reason == "manifest_mismatch"


@pytest.mark.parametrize(
    "options",
    [
        {"attention": [0.15, 0.15, 0.15, 0.15, 0.15, 0.15]},  # sums to 0.9
        {"attention": [float("nan"), 0.2, 0.2, 0.2, 0.2, 0.2]},
        {"patch_index": np.asarray([0, 1, 2, 3, 5, 4], dtype=np.int64)},
        {"contribution": True, "class_names": ("LUAD", "LUSC", "OTHER")},
    ],
    ids=["sum_0.9", "nan", "patch_index", "class_names_mismatch"],
)
def test_load_attention_rejects_invalid(tmp_path: Path, options) -> None:
    path = _write_attention_file(tmp_path, **options)
    with pytest.raises(HeatmapError) as excinfo:
        hm.load_attention(path)
    assert excinfo.value.reason == "attention_invalid"


def test_load_attention_missing_and_non_canonical_paths(tmp_path: Path) -> None:
    with pytest.raises(HeatmapError) as missing:
        hm.load_inference_attention(tmp_path, SLIDE_ID, INFERENCE_ID)
    assert missing.value.reason == "attention_missing"
    with pytest.raises(HeatmapError) as unknown:
        hm.load_inference_attention(tmp_path, "../escape", INFERENCE_ID)
    assert unknown.value.reason == "attention_missing"
    with pytest.raises(HeatmapError) as bad_id:
        hm.load_inference_attention(tmp_path, SLIDE_ID, "inf_not_hex")
    assert bad_id.value.reason == "attention_missing"
    with pytest.raises(HeatmapError) as elsewhere:
        hm.load_attention(tmp_path / "attention.h5")
    assert elsewhere.value.reason == "attention_invalid"
    garbage = tmp_path / "bad" / SLIDE_ID / "inference" / INFERENCE_ID
    garbage.mkdir(parents=True)
    (garbage / "attention.h5").write_bytes(b"not an hdf5 file")
    with pytest.raises(HeatmapError) as unreadable:
        hm.load_attention(garbage / "attention.h5")
    assert unreadable.value.reason == "attention_invalid"


def test_single_attention_reader() -> None:
    root = AI_ROOT / "wsi_ai"
    openers = []
    for source in sorted(root.rglob("*.py")):
        text = source.read_text(encoding="utf-8")
        if "h5py.File" in text and ("attention.h5" in text or "INFERENCE_ATTENTION" in text):
            # the writers (pipeline, synthetic fixture) open the file with mode "w"; readers open it with "r"
            reads = [line for line in text.splitlines() if "h5py.File" in line and ", \"r\"" in line]
            if reads:
                openers.append(source.relative_to(root).as_posix())
    assert openers == ["inference/results.py"]
    heatmap_source = (root / "visualization" / "heatmap.py").read_text(encoding="utf-8")
    assert "import h5py" not in heatmap_source and "h5py.File(" not in heatmap_source
