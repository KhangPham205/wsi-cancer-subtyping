"""Torch-free heatmap renderer: manifest geometry, normalisation, colour, PNG (Phase 10, D-04..D-07).

Import rule (D-04, tested in a subprocess): this module and its package may import only the standard
library, numpy, Pillow, cv2 (cv2 only for the colour table in ``colormaps``) and the torch-free
``wsi_ai.inference.results``. It must never pull in torch, timm or scipy, so the FastAPI process can render
without loading a deep-learning stack. The manifest is consumed duck-typed (``PatchManifest`` is imported for
type checking only).

``attention.h5`` is read in exactly one place, ``wsi_ai.inference.results.load_attention_arrays`` (Phase 9, 09-06);
:func:`load_attention` and :func:`load_inference_attention` wrap it and open no HDF5 file themselves (D-06).

Everything here is deterministic: no randomness, no timestamps, and PNG output without metadata chunks,
so two renders of the same array are byte-identical.
"""

from __future__ import annotations

import io
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
from PIL import Image, ImageDraw

from wsi_ai.inference.results import (
    ATTN_ATTENTION,
    ATTN_CLASS_CONTRIBUTION,
    ATTN_LOGITS,
    INFERENCE_ATTENTION,
    INFERENCE_DIRNAME,
    INFERENCE_ID_PATTERN,
    inference_dir,
    load_attention_arrays,
)

from .colormaps import lut

if TYPE_CHECKING:  # pragma: no cover - typing only, keeps wsi_ai.imaging out of the import graph
    from wsi_ai.imaging.patch_manifest import PatchManifest

HEATMAP_RENDERER_VERSION = "heatmap-1.0.0"

HEATMAP_ERROR_REASONS: tuple[str, ...] = (
    "attention_missing",
    "attention_invalid",
    "manifest_missing",
    "manifest_mismatch",
    "grid_misaligned",
    "no_class_contribution",
)

#: Upper bound on cols x rows of one grid (T-10-04-02): a tampered manifest cannot request a huge image.
MAX_GRID_CELLS = 16_777_216


class HeatmapError(ValueError):
    """A heatmap precondition failed; ``reason`` is one of ``HEATMAP_ERROR_REASONS``."""

    def __init__(self, reason: str, message: str = "") -> None:
        if reason not in HEATMAP_ERROR_REASONS:
            raise ValueError(f"Unknown heatmap error reason {reason!r}; expected one of {HEATMAP_ERROR_REASONS}.")
        self.reason = reason
        super().__init__(message or reason)


@dataclass(frozen=True)
class HeatmapGrid:
    """Patch grid in level-0 pixels: ``cols`` x ``rows`` cells of ``cell_w`` x ``cell_h`` from the origin."""

    origin_x: int
    origin_y: int
    cell_w: int
    cell_h: int
    cols: int
    rows: int
    level0_width: int
    level0_height: int
    footprint_w: int
    footprint_h: int

    @property
    def overlap(self) -> bool:
        """True when patches overlap (stride smaller than the patch footprint)."""
        return self.cell_w < self.footprint_w or self.cell_h < self.footprint_h

    def to_dict(self) -> dict[str, Any]:
        """The ``grid`` block of ``attention-summary/1`` (D-13)."""
        return {
            "origin_x": self.origin_x,
            "origin_y": self.origin_y,
            "cell_w": self.cell_w,
            "cell_h": self.cell_h,
            "cols": self.cols,
            "rows": self.rows,
            "level0_width": self.level0_width,
            "level0_height": self.level0_height,
            "footprint_w": self.footprint_w,
            "footprint_h": self.footprint_h,
            "overlap": self.overlap,
        }


@dataclass(frozen=True, eq=False)
class AttentionData:
    """Per-patch attention (and optional class contribution) aligned to manifest row order (D-05)."""

    attention: np.ndarray
    x_level0: np.ndarray
    y_level0: np.ndarray
    width_level0: np.ndarray
    height_level0: np.ndarray
    class_contribution: np.ndarray | None = None
    logits: np.ndarray | None = None
    class_names: list[str] | None = None
    pipeline_version: str | None = None


# --------------------------------------------------------------------------------------
# attention.h5 reading (the single reader is wsi_ai.inference.results.load_attention_arrays)
# --------------------------------------------------------------------------------------

#: Largest tolerated deviation of ``sum(attention)`` from 1 (softmax weights, float32 storage).
ATTENTION_SUM_TOLERANCE = 1e-3

_ATTENTION_DATASETS = (
    ATTN_ATTENTION,
    "patch_index",
    "x_level0",
    "y_level0",
    "width_level0",
    "height_level0",
    ATTN_CLASS_CONTRIBUTION,
    ATTN_LOGITS,
)


def _vector(arrays: Mapping[str, Any], name: str, dtype: Any, n: int | None) -> np.ndarray:
    raw = arrays.get(name)
    if raw is None:
        raise HeatmapError("attention_invalid", f"attention.h5 has no '{name}' dataset.")
    arr = np.asarray(raw)
    if arr.ndim != 1 or (n is not None and arr.shape[0] != n):
        raise HeatmapError("attention_invalid", f"'{name}' has shape {tuple(arr.shape)}, expected ({n},).")
    if arr.dtype.kind not in "fiu":
        raise HeatmapError("attention_invalid", f"'{name}' is not numeric.")
    if arr.dtype.kind == "f" and not np.all(np.isfinite(arr)):
        raise HeatmapError("attention_invalid", f"'{name}' holds non-finite values.")
    return arr.astype(dtype)


def _class_names_from_attrs(attrs: Mapping[str, Any]) -> list[str] | None:
    raw = attrs.get("class_names")
    if raw is None:
        return None
    try:
        names = json.loads(raw) if isinstance(raw, str) else list(raw)
    except (TypeError, ValueError) as exc:
        raise HeatmapError("attention_invalid", "The class_names attribute is not a JSON list.") from exc
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise HeatmapError("attention_invalid", "The class_names attribute is not a list of strings.")
    return names


def _attention_from_arrays(arrays: Mapping[str, Any]) -> AttentionData:
    """Validate the arrays of one ``attention.h5`` and build :class:`AttentionData` (D-06)."""
    attention = _vector(arrays, ATTN_ATTENTION, np.float32, None)
    n = int(attention.shape[0])
    if n == 0:
        raise HeatmapError("attention_invalid", "The attention vector is empty.")
    patch_index = _vector(arrays, "patch_index", np.int64, n)
    if not np.array_equal(patch_index, np.arange(n, dtype=np.int64)):
        raise HeatmapError("attention_invalid", "patch_index is not arange(N); rows are not in manifest order.")
    if abs(float(attention.astype(np.float64).sum()) - 1.0) > ATTENTION_SUM_TOLERANCE:
        raise HeatmapError("attention_invalid", "The attention weights do not sum to 1.")
    if np.any(attention < 0):
        raise HeatmapError("attention_invalid", "The attention weights must be non-negative.")
    coords = {
        name: _vector(arrays, name, np.int64, n) for name in ("x_level0", "y_level0", "width_level0", "height_level0")
    }

    attrs = arrays.get("attrs") if isinstance(arrays.get("attrs"), Mapping) else {}
    class_names = _class_names_from_attrs(attrs)
    contribution: np.ndarray | None = None
    if arrays.get(ATTN_CLASS_CONTRIBUTION) is not None:
        contribution = np.asarray(arrays[ATTN_CLASS_CONTRIBUTION])
        if contribution.ndim != 2 or contribution.shape[0] != n or contribution.shape[1] < 1:
            raise HeatmapError("attention_invalid", f"class_contribution has shape {tuple(contribution.shape)}.")
        if contribution.dtype.kind != "f" or not np.all(np.isfinite(contribution)):
            raise HeatmapError("attention_invalid", "class_contribution is not finite float data.")
        contribution = contribution.astype(np.float32)
        if class_names is not None and len(class_names) != contribution.shape[1]:
            raise HeatmapError("attention_invalid", "class_names does not match the class_contribution columns.")
    logits: np.ndarray | None = None
    if arrays.get(ATTN_LOGITS) is not None:
        logits = _vector(arrays, ATTN_LOGITS, np.float32, None)
        if contribution is not None and logits.shape[0] != contribution.shape[1]:
            raise HeatmapError("attention_invalid", "logits does not match the class_contribution columns.")
    pipeline_version = attrs.get("pipeline_version")
    return AttentionData(
        attention=attention,
        x_level0=coords["x_level0"],
        y_level0=coords["y_level0"],
        width_level0=coords["width_level0"],
        height_level0=coords["height_level0"],
        class_contribution=contribution,
        logits=logits,
        class_names=class_names,
        pipeline_version=pipeline_version if isinstance(pipeline_version, str) else None,
    )


def _safe_slide_id(slide_id: Any) -> bool:
    return isinstance(slide_id, str) and slide_id not in ("", ".", "..") and Path(slide_id).name == slide_id


def load_inference_attention(processed_dir: Path, slide_id: str, inference_id: str) -> AttentionData:
    """The validated attention of one stored inference (D-06); wraps the one ``attention.h5`` reader.

    Raises ``HeatmapError("attention_missing")`` for an unknown inference or a missing file and
    ``HeatmapError("attention_invalid")`` for an unreadable or malformed one.
    """
    if not isinstance(inference_id, str) or not INFERENCE_ID_PATTERN.fullmatch(inference_id) or not _safe_slide_id(slide_id):
        raise HeatmapError("attention_missing", "No such inference.")
    path = inference_dir(Path(processed_dir), slide_id, inference_id) / INFERENCE_ATTENTION
    if not path.is_file():
        raise HeatmapError("attention_missing", "This inference has no attention.h5.")
    arrays = load_attention_arrays(Path(processed_dir), slide_id, inference_id, _ATTENTION_DATASETS)
    if arrays is None:
        raise HeatmapError("attention_invalid", "attention.h5 is unreadable.")
    return _attention_from_arrays(arrays)


def load_attention(path: Path | str) -> AttentionData:
    """Read the ``attention.h5`` at ``path`` (D-06); the path must follow the canonical layout.

    ``<processed>/<slide_id>/inference/<inference_id>/attention.h5`` is the only accepted shape, because the
    one reader (``load_attention_arrays``) is addressed by ids; any other path raises ``attention_invalid``.
    """
    target = Path(path)
    parent = target.parent
    layout = (
        target.name == INFERENCE_ATTENTION
        and INFERENCE_ID_PATTERN.fullmatch(parent.name) is not None
        and parent.parent.name == INFERENCE_DIRNAME
        and _safe_slide_id(parent.parent.parent.name)
    )
    if not layout:
        raise HeatmapError("attention_invalid", "attention.h5 is not at <processed>/<slide_id>/inference/<id>/.")
    return load_inference_attention(parent.parent.parent.parent, parent.parent.parent.name, parent.name)


def check_alignment(att: AttentionData, manifest: PatchManifest) -> None:
    """Raise ``HeatmapError("manifest_mismatch")`` unless ``att`` has the manifest's patch count and coordinates (D-06)."""
    x = np.asarray(manifest.x_level0, dtype=np.int64).reshape(-1)
    y = np.asarray(manifest.y_level0, dtype=np.int64).reshape(-1)
    n = int(att.attention.shape[0])
    if n != int(x.size) or n != int(y.size):
        raise HeatmapError("manifest_mismatch", f"attention has {n} rows, the manifest {int(x.size)}.")
    if not (np.array_equal(att.x_level0, x) and np.array_equal(att.y_level0, y)):
        raise HeatmapError("manifest_mismatch", "attention coordinates differ from the manifest coordinates.")


# --------------------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------------------


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        return None
    return int(value) if int(value) > 0 else None


def _pair(first: Any, second: Any) -> tuple[int, int] | None:
    a, b = _positive_int(first), _positive_int(second)
    return (a, b) if a is not None and b is not None else None


def _cell_size(metadata: Mapping[str, Any]) -> tuple[int, int]:
    """Cell size: ``stride`` ({x, y} dict or int), else ``extraction_config`` stride_x/y, else footprint."""
    stride = metadata.get("stride")
    found: tuple[int, int] | None = None
    if isinstance(stride, Mapping):
        found = _pair(stride.get("x"), stride.get("y"))
    elif _positive_int(stride) is not None:
        found = (int(stride), int(stride))
    if found is None:
        config = metadata.get("extraction_config")
        if isinstance(config, Mapping):
            found = _pair(config.get("stride_x"), config.get("stride_y"))
    if found is None:
        footprint = metadata.get("footprint")
        if isinstance(footprint, Mapping):
            found = _pair(footprint.get("width"), footprint.get("height"))
    if found is None:
        raise HeatmapError("manifest_mismatch", "The manifest carries no usable stride or footprint.")
    return found


def grid_from_manifest(manifest: PatchManifest) -> HeatmapGrid:
    """Derive the cell grid from a patch manifest (D-06).

    Raises ``HeatmapError("grid_misaligned")`` when a patch is not an integer number of cells from the
    origin or two patches share a cell (they would silently overwrite each other, research Pitfall 20), and
    ``HeatmapError("manifest_mismatch")`` for an empty manifest or one without stride and footprint.
    """
    metadata = manifest.metadata
    x = np.asarray(manifest.x_level0, dtype=np.int64).reshape(-1)
    y = np.asarray(manifest.y_level0, dtype=np.int64).reshape(-1)
    n = int(x.size)
    if n == 0 or y.size != n:
        raise HeatmapError("manifest_mismatch", "The manifest has no patches or mismatched coordinate arrays.")
    cell_w, cell_h = _cell_size(metadata)
    origin_x, origin_y = int(x.min()), int(y.min())
    dx, dy = x - origin_x, y - origin_y
    if np.any(dx % cell_w) or np.any(dy % cell_h):
        raise HeatmapError("grid_misaligned", "Patch coordinates are not on a regular stride grid.")
    col, row = dx // cell_w, dy // cell_h
    cols, rows = int(col.max()) + 1, int(row.max()) + 1
    if cols * rows > MAX_GRID_CELLS:
        raise HeatmapError("manifest_mismatch", "The patch grid is implausibly large.")
    if np.unique(row * cols + col).size != n:
        raise HeatmapError("grid_misaligned", "Two patches fall into one grid cell.")

    dims = metadata.get("original_dimensions")
    level0_w = _positive_int(dims.get("width")) if isinstance(dims, Mapping) else None
    level0_h = _positive_int(dims.get("height")) if isinstance(dims, Mapping) else None
    if level0_w is None or level0_h is None:
        level0_w = int((x + np.asarray(manifest.width_level0, dtype=np.int64).reshape(-1)).max())
        level0_h = int((y + np.asarray(manifest.height_level0, dtype=np.int64).reshape(-1)).max())
    footprint = metadata.get("footprint")
    foot = _pair(footprint.get("width"), footprint.get("height")) if isinstance(footprint, Mapping) else None
    footprint_w, footprint_h = foot if foot is not None else (cell_w, cell_h)
    return HeatmapGrid(
        origin_x=origin_x,
        origin_y=origin_y,
        cell_w=cell_w,
        cell_h=cell_h,
        cols=cols,
        rows=rows,
        level0_width=int(level0_w),
        level0_height=int(level0_h),
        footprint_w=footprint_w,
        footprint_h=footprint_h,
    )


def cell_indices(grid: HeatmapGrid, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Row-major cell index ``row * cols + col`` (int64) for level-0 patch origins ``x``, ``y``."""
    xs = np.asarray(x, dtype=np.int64).reshape(-1)
    ys = np.asarray(y, dtype=np.int64).reshape(-1)
    dx, dy = xs - grid.origin_x, ys - grid.origin_y
    if np.any(dx % grid.cell_w) or np.any(dy % grid.cell_h):
        raise HeatmapError("grid_misaligned", "Patch coordinates are not on the grid.")
    col, row = dx // grid.cell_w, dy // grid.cell_h
    if np.any((col < 0) | (col >= grid.cols) | (row < 0) | (row >= grid.rows)):
        raise HeatmapError("grid_misaligned", "A patch lies outside the grid.")
    return (row * grid.cols + col).astype(np.int64)


# --------------------------------------------------------------------------------------
# Normalisation and ranking
# --------------------------------------------------------------------------------------


def _as_finite_vector(values: Any, name: str = "values") -> np.ndarray:
    arr = np.asarray(values, dtype=np.float64).reshape(-1)
    if arr.size and not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} must be finite.")
    return arr


def normalize(values: Any, method: Literal["rank", "linear"]) -> np.ndarray:
    """Map ``values`` to float32 in [0, 1] (D-06).

    ``rank``: average-tie ascending rank ``(r - 1) / (N - 1)``, 1.0 when N = 1.
    ``linear``: min-max, 1.0 when the input is constant.
    """
    if method not in ("rank", "linear"):
        raise ValueError(f"Unknown normalisation {method!r}; expected 'rank' or 'linear'.")
    v = _as_finite_vector(values)
    n = int(v.size)
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    if method == "linear":
        span = float(v.max() - v.min())
        if span == 0.0:
            return np.ones(n, dtype=np.float32)
        return ((v - v.min()) / span).astype(np.float32)
    if n == 1:
        return np.ones(1, dtype=np.float32)
    order = np.argsort(v, kind="stable")
    sorted_v = v[order]
    change = np.flatnonzero(np.diff(sorted_v) != 0) + 1
    starts = np.concatenate(([0], change))
    ends = np.concatenate((change, [n]))
    average_rank = (starts + ends + 1) / 2.0  # mean of the 1-based ranks starts+1 .. ends
    ranks = np.empty(n, dtype=np.float64)
    ranks[order] = np.repeat(average_rank, ends - starts)
    return ((ranks - 1.0) / (n - 1.0)).astype(np.float32)


def descending_rank(values: Any) -> np.ndarray:
    """1-based rank (int64), 1 = highest value; ties go to the lower patch index (D-06)."""
    v = _as_finite_vector(values)
    n = int(v.size)
    order = np.lexsort((np.arange(n), -v))
    ranks = np.empty(n, dtype=np.int64)
    ranks[order] = np.arange(1, n + 1, dtype=np.int64)
    return ranks


def top_pct_mask(desc_rank: Any, top_pct: float) -> np.ndarray:
    """Boolean mask keeping ``rank <= ceil(N * top_pct / 100)`` (D-06)."""
    pct = float(top_pct)
    if not 0.0 < pct <= 100.0:
        raise ValueError(f"top_pct must be in (0, 100], got {top_pct}.")
    ranks = np.asarray(desc_rank, dtype=np.int64).reshape(-1)
    keep = math.ceil(round(ranks.size * pct / 100.0, 9))
    return ranks <= keep


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------


def render_rgba(
    grid: HeatmapGrid,
    cells: Any,
    values01: Any,
    mask: Any,
    cmap: Literal["viridis", "puor"],
) -> np.ndarray:
    """Cell image ``uint8 [rows, cols, 4]``: RGB from the colour table, alpha 255 only for drawn cells.

    Empty cells and cells excluded by ``mask`` stay fully transparent (alpha 0). ``mask=None`` draws all.
    """
    table = lut(cmap)
    idx = np.asarray(cells, dtype=np.int64).reshape(-1)
    v = _as_finite_vector(values01, "values01")
    if v.size != idx.size:
        raise ValueError("cells and values01 must have the same length.")
    keep = np.ones(idx.size, dtype=bool) if mask is None else np.asarray(mask, dtype=bool).reshape(-1)
    if keep.size != idx.size:
        raise ValueError("mask must have the same length as cells.")
    total = grid.rows * grid.cols
    if idx.size and (idx.min() < 0 or idx.max() >= total):
        raise HeatmapError("grid_misaligned", "A cell index lies outside the grid.")
    out = np.zeros((grid.rows, grid.cols, 4), dtype=np.uint8)
    flat = out.reshape(total, 4)
    lut_index = np.rint(np.clip(v, 0.0, 1.0) * 255.0).astype(np.int64)
    flat[idx[keep], :3] = table[lut_index[keep]]
    flat[idx[keep], 3] = 255
    return out


def encode_png(rgba: np.ndarray) -> bytes:
    """Deterministic RGBA PNG bytes (Pillow, ``compress_level=6``, no text or metadata chunks)."""
    arr = np.asarray(rgba)
    if arr.dtype != np.uint8 or arr.ndim != 3 or arr.shape[2] != 4:
        raise ValueError("encode_png expects a uint8 array of shape [rows, cols, 4].")
    buffer = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(arr)).save(buffer, format="PNG", compress_level=6)
    return buffer.getvalue()


# --------------------------------------------------------------------------------------
# Statistics, layers, ranking lists and legend
# --------------------------------------------------------------------------------------

#: ``near_uniform`` threshold on ``top10_mass`` (uniform attention gives 0.10).
NEAR_UNIFORM_TOP10_MASS = 0.15


def _ceil_fraction(n: int, fraction: float) -> int:
    """``ceil(n * fraction)`` without float noise (e.g. 0.1 * 30 is not 3.0000000000000004)."""
    return math.ceil(round(n * fraction, 9))


def concentration(attention: Any) -> dict[str, Any]:
    """How concentrated an attention vector is (D-06).

    Keys: ``n``, ``effective_patches`` (``1 / sum a^2`` on the normalised vector), ``effective_fraction``,
    ``top10_mass`` (mass of the top ``ceil(0.1 N)`` patches over the total), ``max_attention``,
    ``uniform_attention`` (``1 / N``) and ``near_uniform`` (``top10_mass < 0.15``). ``near_uniform`` is a
    display heuristic, not a validated statistic: it only decides whether the UI warns that the map is flat.
    """
    a = _as_finite_vector(attention, "attention")
    n = int(a.size)
    if n == 0:
        raise ValueError("attention must not be empty.")
    if np.any(a < 0):
        raise ValueError("attention must be non-negative.")
    total = float(a.sum())
    if total <= 0.0:
        raise ValueError("attention must have a positive sum.")
    p = a / total
    effective = 1.0 / float(np.sum(p * p))
    top_n = max(1, _ceil_fraction(n, 0.1))
    top10_mass = float(np.sort(p)[::-1][:top_n].sum())
    return {
        "n": n,
        "effective_patches": effective,
        "effective_fraction": effective / n,
        "top10_mass": top10_mass,
        "max_attention": float(a.max()),
        "uniform_attention": 1.0 / n,
        "near_uniform": bool(top10_mass < NEAR_UNIFORM_TOP10_MASS),
    }


def layer_values(att: AttentionData, layer: str) -> tuple[np.ndarray, Literal["attention", "contribution"]]:
    """Per-patch values for ``"attention"`` or ``"contribution:<class>"`` (D-06).

    The contribution is the margin ``c[:, k] - mean_{j != k} c[:, j]`` in raw logit space (never scaled by
    a calibration temperature, research F11): the signed LUAD-vs-LUSC difference when C = 2. An unknown layer
    or class raises ``ValueError``; a missing contribution raises ``HeatmapError("no_class_contribution")``.
    """
    if layer == "attention":
        return np.asarray(att.attention, dtype=np.float32), "attention"
    prefix = "contribution:"
    if not isinstance(layer, str) or not layer.startswith(prefix) or len(layer) == len(prefix):
        raise ValueError(f"Unknown layer {layer!r}; expected 'attention' or 'contribution:<class>'.")
    if att.class_contribution is None:
        raise HeatmapError("no_class_contribution", "This inference has no per-class contribution.")
    contribution = np.asarray(att.class_contribution, dtype=np.float64)
    names = att.class_names
    if contribution.ndim != 2 or names is None or len(names) != contribution.shape[1]:
        raise HeatmapError("attention_invalid", "class_contribution and class_names are inconsistent.")
    class_name = layer[len(prefix) :]
    if class_name not in names:
        raise ValueError(f"Unknown class {class_name!r}; expected one of {list(names)}.")
    if contribution.shape[1] < 2:
        raise ValueError("A contribution margin needs at least two classes.")
    k = list(names).index(class_name)
    others = np.delete(contribution, k, axis=1)
    return (contribution[:, k] - others.mean(axis=1)).astype(np.float32), "contribution"


def contribution_values01(values: Any) -> np.ndarray:
    """Symmetric-linear scale ``0.5 + 0.5 * v / max|v|`` (all 0.5 when ``max|v| == 0``), the one D-07 rule."""
    v = _as_finite_vector(values)
    peak = float(np.abs(v).max()) if v.size else 0.0
    if peak == 0.0:
        return np.full(v.size, 0.5, dtype=np.float32)
    return (0.5 + 0.5 * v / peak).astype(np.float32)


def top_k(values: Any, k: int) -> np.ndarray:
    """Indices of the ``k`` highest values, ordered by ``(-value, index)``; ``k > N`` returns all N."""
    if int(k) < 0:
        raise ValueError("k must be non-negative.")
    v = _as_finite_vector(values)
    order = np.lexsort((np.arange(v.size), -v))
    return order[: int(k)].astype(np.int64)


def bottom_k(values: Any, k: int) -> np.ndarray:
    """Indices of the ``k`` lowest values, ordered by ``(value, index)``; ``k > N`` returns all N."""
    if int(k) < 0:
        raise ValueError("k must be non-negative.")
    v = _as_finite_vector(values)
    order = np.lexsort((np.arange(v.size), v))
    return order[: int(k)].astype(np.int64)


def legend(cmap: Literal["viridis", "puor"]) -> dict[str, Any]:
    """Nine ``#rrggbb`` stops sampled at LUT indices ``round(i * 255 / 8)`` for ``i`` in 0..8 (D-06)."""
    table = lut(cmap)
    stops = []
    for i in range(9):
        r, g, b = (int(c) for c in table[round(i * 255 / 8)])
        stops.append(f"#{r:02x}{g:02x}{b:02x}")
    return {"cmap": cmap, "stops": stops}


# --------------------------------------------------------------------------------------
# Overview composite
# --------------------------------------------------------------------------------------

#: Fixed top-left offset of the watermark text on the overview, in thumbnail pixels.
WATERMARK_OFFSET = (8, 8)
WATERMARK_COLOUR = (255, 0, 0)


def compose_overview(
    thumbnail: Image.Image | np.ndarray,
    level0_size: tuple[int, int],
    grid: HeatmapGrid,
    rgba: np.ndarray,
    *,
    alpha: float = 0.5,
    watermark: str | None = None,
) -> Image.Image:
    """Blend the cell image over a slide thumbnail (D-06); returns a new RGB image of the thumbnail size.

    With ``s = thumbnail_width / level0_width`` the ``cols x rows`` RGBA cell image is resized with NEAREST to
    ``(round(cols * cell_w * s), round(rows * cell_h * s))``, its alpha is multiplied by ``alpha`` and it is
    pasted at ``(round(origin_x * s), round(origin_y * s))``. ``watermark`` (for synthetic fixtures) is drawn
    in red with Pillow's default bitmap font at a fixed offset. No randomness and no timestamps.
    """
    if not 0.0 <= float(alpha) <= 1.0:
        raise ValueError(f"alpha must be in [0, 1], got {alpha}.")
    level0_w, level0_h = int(level0_size[0]), int(level0_size[1])
    if level0_w <= 0 or level0_h <= 0:
        raise ValueError("level0_size must be positive.")
    cells = np.asarray(rgba)
    if cells.dtype != np.uint8 or cells.ndim != 3 or cells.shape != (grid.rows, grid.cols, 4):
        raise ValueError("rgba must be a uint8 array of shape [grid.rows, grid.cols, 4].")
    base = thumbnail if isinstance(thumbnail, Image.Image) else Image.fromarray(np.asarray(thumbnail))
    canvas = base.convert("RGB")  # always a copy: the caller's image is never modified
    if canvas.width <= 0 or canvas.height <= 0:
        raise ValueError("thumbnail must not be empty.")
    scale = canvas.width / level0_w
    size = (max(1, round(grid.cols * grid.cell_w * scale)), max(1, round(grid.rows * grid.cell_h * scale)))
    layer = Image.fromarray(np.ascontiguousarray(cells)).resize(size, Image.Resampling.NEAREST)
    layer_arr = np.asarray(layer)
    mask = Image.fromarray(np.rint(layer_arr[..., 3] * float(alpha)).astype(np.uint8))
    canvas.paste(
        Image.fromarray(np.ascontiguousarray(layer_arr[..., :3])),
        (round(grid.origin_x * scale), round(grid.origin_y * scale)),
        mask,
    )
    if watermark:
        ImageDraw.Draw(canvas).text(WATERMARK_OFFSET, watermark, fill=WATERMARK_COLOUR)
    return canvas
