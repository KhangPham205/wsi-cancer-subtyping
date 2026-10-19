"""Torch-free heatmap rendering (Phase 10). Imports only stdlib, numpy, h5py, Pillow and cv2; never torch."""

from __future__ import annotations

from .colormaps import PUOR_RGB, PUOR_STOPS, VIRIDIS_RGB, lut
from .heatmap import (
    HEATMAP_ERROR_REASONS,
    HEATMAP_RENDERER_VERSION,
    AttentionData,
    HeatmapError,
    HeatmapGrid,
    bottom_k,
    cell_indices,
    compose_overview,
    concentration,
    contribution_values01,
    descending_rank,
    encode_png,
    grid_from_manifest,
    layer_values,
    legend,
    normalize,
    render_rgba,
    top_k,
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
    "bottom_k",
    "cell_indices",
    "compose_overview",
    "concentration",
    "contribution_values01",
    "descending_rank",
    "encode_png",
    "grid_from_manifest",
    "layer_values",
    "legend",
    "lut",
    "normalize",
    "render_rgba",
    "top_k",
    "top_pct_mask",
]
