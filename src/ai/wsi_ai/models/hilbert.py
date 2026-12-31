"""Hilbert-curve ordering of integer grid cells (Phase 20B-01, MambaMIL).

A state-space mixer reads its bag as a sequence, so the order of the patches matters. Patches that are close on
the slide should be close in the sequence; a Hilbert curve over the patch grid gives that locality (unlike a
row-major raster, which jumps a full row width at every line break).

Input is the ``[N, 2]`` int64 ``(row, col)`` grid cells of ``wsi_ai.models.coords.grid_coords`` (19-S1 D4: one
patch per cell, non-negative, per-bag origin). The curve order is the smallest power of two covering the bag's
grid, so the index depends only on the cells, never on the input row order: permuting the rows permutes the
indices with them, and ``hilbert_order`` returns the same patch sequence (19-S1 D12 (2)).

Torch-free (NumPy only), so the API process may import it.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from wsi_ai.models.coords import CoordinateGridError

# 2**31 cells per side is far beyond any slide grid and keeps every intermediate inside int64.
MAX_CURVE_BITS = 31


def curve_bits(coords: Any) -> int:
    """The smallest ``p`` with ``2**p`` > every row and column of ``coords`` (at least 1)."""
    cells = _as_cells(coords)
    if cells.shape[0] == 0:
        return 1
    side = int(cells.max()) + 1
    bits = max(1, int(side - 1).bit_length())
    if bits > MAX_CURVE_BITS:
        raise CoordinateGridError(f"grid side {side} exceeds the Hilbert limit 2**{MAX_CURVE_BITS}")
    return bits


def hilbert_index(coords: Any, bits: int | None = None) -> np.ndarray:
    """The distance of each ``(row, col)`` cell along a Hilbert curve of ``2**bits`` cells per side, int64 ``[N]``.

    Vectorised form of the classic ``xy2d`` algorithm (x = column, y = row). ``bits`` defaults to
    :func:`curve_bits` of the same cells.
    """
    cells = _as_cells(coords)
    if bits is None:
        bits = curve_bits(cells)
    if not 1 <= int(bits) <= MAX_CURVE_BITS:
        raise ValueError(f"bits must be in [1, {MAX_CURVE_BITS}], got {bits}")
    n = np.int64(1) << np.int64(bits)
    if cells.shape[0] and int(cells.max()) >= int(n):
        raise CoordinateGridError(f"a cell lies outside the 2**{bits} Hilbert grid")
    x = cells[:, 1].copy()
    y = cells[:, 0].copy()
    d = np.zeros(cells.shape[0], dtype=np.int64)
    s = n >> 1
    while s > 0:
        rx = ((x & s) > 0).astype(np.int64)
        ry = ((y & s) > 0).astype(np.int64)
        d += s * s * ((3 * rx) ^ ry)
        # rotate the quadrant so the sub-curve is in standard orientation
        flip = (ry == 0) & (rx == 1)
        x = np.where(flip, s - 1 - x, x)
        y = np.where(flip, s - 1 - y, y)
        swap = ry == 0
        x, y = np.where(swap, y, x), np.where(swap, x, y)
        s >>= 1
    return d


def hilbert_order(coords: Any) -> np.ndarray:
    """The permutation ``perm`` (int64 ``[N]``) that sorts the patches along the Hilbert curve.

    ``tokens[perm]`` is the Hilbert sequence; ``inverse_permutation(perm)`` restores the input order. Cells are
    unique (19-S1 D4), so the order is total and independent of the input row order.
    """
    idx = hilbert_index(coords)
    if np.unique(idx).shape[0] != idx.shape[0]:
        raise CoordinateGridError("two patches share one grid cell; a Hilbert order needs unique cells")
    return np.argsort(idx, kind="stable").astype(np.int64)


def inverse_permutation(perm: Any) -> np.ndarray:
    """``inv`` with ``inv[perm] == arange(N)``."""
    p = np.asarray(perm, dtype=np.int64)
    inv = np.empty_like(p)
    inv[p] = np.arange(p.shape[0], dtype=np.int64)
    return inv


def _as_cells(coords: Any) -> np.ndarray:
    try:
        cells = np.asarray(coords)
    except (TypeError, ValueError):
        raise CoordinateGridError("coords must be an [N, 2] integer array") from None
    if cells.ndim != 2 or cells.shape[1] != 2:
        raise CoordinateGridError(f"coords must have shape [N, 2], got {tuple(cells.shape)}")
    if cells.shape[0] and not np.issubdtype(cells.dtype, np.integer):
        raise CoordinateGridError("coords must be integer grid cells (19-S1 D4), not floats")
    cells = cells.astype(np.int64, copy=False)
    if cells.shape[0] and int(cells.min()) < 0:
        raise CoordinateGridError("grid cells must be non-negative")
    return cells
