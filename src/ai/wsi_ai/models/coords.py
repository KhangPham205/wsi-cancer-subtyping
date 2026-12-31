"""Torch-free grid-coordinate helper for context mixers (Phase 19, 19-S1 D4).

Every context mixer (Phase 20) needs integer grid cells per patch; this is the
single function that computes them. Coordinates are level-0 WSI pixels with a
top-left origin, mapped to integer ``(row, col)`` cells relative to the bag
minimum::

    row = (y_level0 - y_min) / stride_y
    col = (x_level0 - x_min) / stride_x

A non-integer cell (division with a nonzero remainder) or two patches on one
cell raises :class:`CoordinateGridError` -- never rounded, never deduplicated
(T-19-01-02). A missing or non-positive manifest stride is refused the same
way instead of falling back to a default (T-19-01-01).

The feature cache is read through the existing
``FeatureCacheEntry.load_patch_table()`` and the level-0 stride of the source
patch manifest's top-level ``stride {x, y}`` (level-0 pixels, located via
``source_patch_manifest.extraction_id``);
``features/feature_store.py`` is frozen (ADR-72) and is not edited here.

Import rule: numpy only. This module must stay free of the deep-learning
stack and of every mixer dependency, so the FastAPI process stays
torch-free (D11).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

__all__ = [
    "CoordinateGridError",
    "MissingCoordinatesError",
    "coords_for_cache",
    "grid_coords",
    "level0_stride_for_cache",
]


class CoordinateGridError(ValueError):
    """Patch coordinates cannot be placed on an integer grid.

    Raised for a non-integer cell, two patches sharing one cell, a missing or
    non-positive stride, or coordinates that are not integer level-0 pixels.
    """


class MissingCoordinatesError(CoordinateGridError):
    """A model that requires coords was called without them (19-S1 D3).

    No silent fallback to input order: callers must compute grid cells via
    :func:`coords_for_cache` and pass them, never proceed without them.
    """


def _positive_stride(value: Any, name: str) -> int:
    """Return ``value`` as an int, refusing anything that is not a positive integer."""
    if isinstance(value, bool):
        raise CoordinateGridError(f"{name} must be a positive integer, got {value!r}.")
    if isinstance(value, (int, np.integer)):
        stride = int(value)
    else:
        raise CoordinateGridError(f"{name} must be a positive integer, got {value!r}.")
    if stride <= 0:
        raise CoordinateGridError(f"{name} must be positive, got {value!r}.")
    return stride


def _as_int64_vector(values: Any, name: str) -> np.ndarray:
    """Return ``values`` as a 1-D int64 array, refusing non-integer content."""
    arr = np.asarray(values)
    if arr.ndim != 1:
        raise CoordinateGridError(f"{name} must be a 1-D array of level-0 pixels, got shape {arr.shape}.")
    if arr.dtype.kind == "b":
        raise CoordinateGridError(f"{name} must hold integer level-0 pixels, got booleans.")
    if arr.dtype.kind == "f":
        flat = arr.reshape(-1)
        if flat.size and (not np.all(np.isfinite(flat)) or not np.all(flat == np.floor(flat))):
            raise CoordinateGridError(f"{name} holds non-integer coordinates, refusing to round.")
        return flat.astype(np.int64)
    if arr.dtype.kind not in "iu":
        raise CoordinateGridError(f"{name} must hold integer level-0 pixels, got dtype {arr.dtype}.")
    return np.ascontiguousarray(arr.reshape(-1), dtype=np.int64)


def grid_coords(x_level0: Any, y_level0: Any, stride_x: Any, stride_y: Any) -> np.ndarray:
    """Map level-0 patch origins to integer ``(row, col)`` grid cells.

    Cells are relative to the bag minimum: ``row = (y - y_min) / stride_y``,
    ``col = (x - x_min) / stride_x``. Returns an int64 array of shape
    ``[N, 2]`` with columns ``(row, col)``.

    Raises :class:`CoordinateGridError` when a patch is not an integer number
    of strides from the origin, when two patches share one cell, when a
    stride is not a positive integer, or when the coordinate vectors are
    empty-mismatched/non-integer.
    """
    sx = _positive_stride(stride_x, "stride_x")
    sy = _positive_stride(stride_y, "stride_y")
    x = _as_int64_vector(x_level0, "x_level0")
    y = _as_int64_vector(y_level0, "y_level0")
    if x.shape[0] != y.shape[0]:
        raise CoordinateGridError(
            f"x_level0 and y_level0 must have the same length, got {x.shape[0]} and {y.shape[0]}."
        )
    n = int(x.shape[0])
    if n == 0:
        return np.zeros((0, 2), dtype=np.int64)
    dx = x - x.min()
    dy = y - y.min()
    if np.any(dx % sx) or np.any(dy % sy):
        raise CoordinateGridError("Patch coordinates are not on a regular stride grid (non-integer cell).")
    col = dx // sx
    row = dy // sy
    cells = np.stack([row, col], axis=1).astype(np.int64, copy=False)
    if np.unique(cells, axis=0).shape[0] != n:
        raise CoordinateGridError("Two patches fall into one grid cell.")
    return cells


def level0_stride_for_cache(entry: Any) -> tuple[int, int]:
    """Level-0 stride for one feature cache, from the source patch manifest.

    Reads ``entry.manifest["source_patch_manifest"]["extraction_id"]`` and
    returns the top-level ``stride`` ``x``/``y`` (level-0 pixels) of
    ``<slide>/<extraction_id>/patch_manifest.json`` located at
    ``entry.directory.parent.parent / extraction_id / "patch_manifest.json"``,
    as positive ints. ``extraction_config.stride_x/y`` is never read (it is
    ``None`` on all 120 real dev manifests when unset, and output pixels when
    set). A missing id, a missing file, or a missing/``None``/non-positive/
    non-int stride raises :class:`CoordinateGridError` without naming any
    slide or GDC identifier.
    """
    manifest = getattr(entry, "manifest", None)
    if not isinstance(manifest, dict):
        raise CoordinateGridError("Feature cache manifest is missing.")
    source = manifest.get("source_patch_manifest")
    if not isinstance(source, dict):
        raise CoordinateGridError("Feature cache manifest has no source_patch_manifest.")
    ext_id = source.get("extraction_id")
    if not isinstance(ext_id, str) or not ext_id:
        raise CoordinateGridError("Feature cache manifest has no source_patch_manifest.extraction_id.")
    directory = getattr(entry, "directory", None)
    if directory is None:
        raise CoordinateGridError("Feature cache entry has no directory.")
    pm_path = Path(directory).parent.parent / ext_id / "patch_manifest.json"
    if not pm_path.is_file():
        raise CoordinateGridError("Source patch manifest file is missing next to the feature cache.")
    try:
        data = json.loads(pm_path.read_text())
    except (OSError, ValueError) as exc:
        raise CoordinateGridError("Source patch manifest is unreadable.") from exc
    if not isinstance(data, dict):
        raise CoordinateGridError("Source patch manifest has no top-level stride {x, y}.")
    stride = data.get("stride")
    if not isinstance(stride, dict):
        raise CoordinateGridError("Source patch manifest has no top-level stride {x, y}.")
    if "x" not in stride:
        raise CoordinateGridError("Source patch manifest stride is missing x.")
    if "y" not in stride:
        raise CoordinateGridError("Source patch manifest stride is missing y.")
    sx = _positive_stride(stride["x"], "stride.x")
    sy = _positive_stride(stride["y"], "stride.y")
    return sx, sy


def coords_for_cache(entry: Any) -> np.ndarray:
    """Grid cells for one feature cache, from its patch table and level-0 stride.

    Reads ``x_level0``/``y_level0`` via the existing
    ``FeatureCacheEntry.load_patch_table()`` and the level-0 stride from
    :func:`level0_stride_for_cache` (read-only; the frozen
    ``feature_store.py`` is untouched). A missing stride block or a
    missing/non-positive stride raises :class:`CoordinateGridError`.
    Never reads ``extraction_config``.
    """
    try:
        table = entry.load_patch_table()
        x = table["x_level0"]
        y = table["y_level0"]
    except (AttributeError, KeyError, TypeError) as exc:
        raise CoordinateGridError(f"Feature cache has no patch table with x_level0/y_level0: {exc}.") from exc
    sx, sy = level0_stride_for_cache(entry)
    return grid_coords(x, y, sx, sy)
