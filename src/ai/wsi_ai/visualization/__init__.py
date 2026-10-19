"""Torch-free heatmap rendering (Phase 10). Imports only stdlib, numpy, h5py, Pillow and cv2; never torch."""

from __future__ import annotations

from .colormaps import PUOR_RGB, PUOR_STOPS, VIRIDIS_RGB, lut
from .heatmap import (
    HEATMAP_ERROR_REASONS,
    HEATMAP_RENDERER_VERSION,
    AttentionData,
    HeatmapError,
    HeatmapGrid,
    cell_indices,
    descending_rank,
    encode_png,
    grid_from_manifest,
    normalize,
    render_rgba,
    top_pct_mask,
)

__all__ = [
    "HEATMAP_ERROR_REASONS",
    "HEATMAP_RENDERER_VERSION",
    "PUOR_RGB",
    "PUOR_STOPS",
    "VIRIDIS_RGB",
    "AttentionData",
    "HeatmapError",
    "HeatmapGrid",
    "cell_indices",
    "descending_rank",
    "encode_png",
    "grid_from_manifest",
    "lut",
    "normalize",
    "render_rgba",
    "top_pct_mask",
]
