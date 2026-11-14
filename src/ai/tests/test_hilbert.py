"""Hilbert-curve ordering of grid cells (Phase 20B-01).

Synthetic coordinates only. No torch here (the module is NumPy-only).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from wsi_ai.models.coords import CoordinateGridError
from wsi_ai.models.hilbert import curve_bits, hilbert_index, hilbert_order, inverse_permutation

SRC_AI = Path(__file__).resolve().parents[1]


def _full_grid(side: int) -> np.ndarray:
    return np.stack(np.meshgrid(np.arange(side), np.arange(side), indexing="ij")).reshape(2, -1).T


def test_index_is_bijection_on_power_of_two_grid():
    cells = _full_grid(4)
    idx = hilbert_index(cells)
    assert idx.dtype == np.int64
    assert sorted(idx.tolist()) == list(range(16))


def test_consecutive_hilbert_cells_are_four_neighbours():
    for side in (2, 4, 8):
        cells = _full_grid(side)
        seq = cells[hilbert_order(cells)]
        manhattan = np.abs(np.diff(seq, axis=0)).sum(axis=1)
        assert bool((manhattan == 1).all()), f"side {side}: max step {manhattan.max()}"


def test_sparse_subset_hilbert_beats_raster_locality():
    rng = np.random.default_rng(0)
    grid = _full_grid(16)
    cells = grid[rng.choice(len(grid), size=60, replace=False)]
    hilbert_step = np.linalg.norm(np.diff(cells[hilbert_order(cells)].astype(float), axis=0), axis=1).mean()
    raster = np.lexsort((cells[:, 1], cells[:, 0]))
    raster_step = np.linalg.norm(np.diff(cells[raster].astype(float), axis=0), axis=1).mean()
    assert hilbert_step < raster_step, (hilbert_step, raster_step)


def test_order_is_independent_of_input_row_order():
    rng = np.random.default_rng(7)
    grid = _full_grid(8)
    cells = grid[rng.choice(len(grid), size=40, replace=False)]
    first = [tuple(row) for row in cells[hilbert_order(cells)]]
    shuffle = rng.permutation(len(cells))
    second = [tuple(row) for row in cells[shuffle][hilbert_order(cells[shuffle])]]
    assert first == second


def test_inverse_permutation():
    rng = np.random.default_rng(3)
    perm = rng.permutation(25)
    inv = inverse_permutation(perm)
    assert np.array_equal(inv[perm], np.arange(25))
    assert np.array_equal(perm[inv], np.arange(25))


def test_curve_bits_covers_grid():
    assert curve_bits(np.zeros((0, 2), dtype=np.int64)) == 1
    assert curve_bits(np.array([[0, 0], [3, 2]])) == 2
    assert curve_bits(np.array([[0, 0], [4, 0]])) == 3


def test_errors():
    with pytest.raises(CoordinateGridError):
        hilbert_order(np.array([[0.5, 0.0], [1.0, 1.0]]))  # non-integer dtype
    with pytest.raises(CoordinateGridError):
        hilbert_order(np.array([[-1, 0], [1, 1]]))  # negative cell
    with pytest.raises(CoordinateGridError):
        hilbert_order(np.array([[0, 0, 0], [1, 1, 1]]))  # wrong shape
    with pytest.raises(CoordinateGridError):
        hilbert_order(np.array([0, 1, 2]))  # not 2-D
    with pytest.raises(CoordinateGridError):
        hilbert_order(np.array([[0, 0], [0, 0], [1, 1]]))  # duplicate cells


def test_hilbert_is_torch_free():
    proc = subprocess.run(
        [sys.executable, "-c", "import wsi_ai.models.hilbert, sys; assert 'torch' not in sys.modules; print('OK')"],
        capture_output=True, text=True, cwd=SRC_AI,
    )
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stderr[-2000:]
