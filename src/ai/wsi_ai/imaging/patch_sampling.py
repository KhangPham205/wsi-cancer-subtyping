"""Tissue-aware patch-grid generation.

Generates a deterministic grid of candidate patch positions over a slide or
ROI, then filters by tissue fraction using a summed-area table (integral
image) for efficient coverage queries.

The grid is deterministic: for the same slide, ROI, tissue mask, and
extraction configuration, repeated runs produce the same patch-coordinate
sequence. No random sampling.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

import numpy as np

from wsi_ai.imaging.coordinate_transform import ROI, clip_roi_to_bounds, validate_roi
from wsi_ai.imaging.patch_extraction import (
    PatchCountLimitError,
    PatchExtractionConfig,
    PatchRecord,
    compute_stride,
    resolve_level0_footprint,
)
from wsi_ai.imaging.tissue_detection import TissueMaskResult

ALGORITHM_NAME = "patch_grid_v1"
ALGORITHM_VERSION = "1.0.0"


@dataclass(frozen=True)
class PatchGridConfig:
    """Configuration for patch-grid generation."""

    extraction: PatchExtractionConfig
    """Patch extraction parameters."""

    roi: ROI | None = None
    """Region of interest. None = full slide."""

    max_grid_patches: int = 200_000
    """Hard limit on candidate patches before tissue filtering (exceeding it raises)."""


@dataclass
class PatchGridResult:
    """Result of patch-grid generation."""

    patches: list[PatchRecord]
    total_candidates: int
    accepted_count: int
    rejected_count: int
    footprint_w: int
    footprint_h: int
    stride_x: int
    stride_y: int
    native_level: int
    native_level_downsample: float
    roi: ROI | None = None
    mpp_tolerance: float | None = None
    """The tolerance in force (target_mpp mode only; None in native_level mode)."""
    mpp_tolerance_applied: bool = False
    """True if the tolerance changed the geometry (clamped footprint)."""
    slide_mpp_x: float | None = None
    slide_mpp_y: float | None = None
    effective_mpp_x: float | None = None
    effective_mpp_y: float | None = None

    @property
    def patch_count(self) -> int:
        return len(self.patches)


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def generate_patch_grid(
    grid_config: PatchGridConfig,
    slide_width: int,
    slide_height: int,
    level_downsamples: list[float],
    slide_mpp_x: float | None = None,
    slide_mpp_y: float | None = None,
    tissue_mask: TissueMaskResult | None = None,
) -> PatchGridResult:
    """Generate a deterministic, tissue-filtered patch grid.

    Parameters
    ----------
    grid_config
        Grid + extraction configuration.
    slide_width, slide_height
        Native level-0 slide dimensions.
    level_downsamples
        OpenSlide native pyramid level downsamples.
    slide_mpp_x, slide_mpp_y
        Slide MPP metadata (required for target_mpp mode).
    tissue_mask
        Tissue detection result. If None, all patches have tissue_fraction=1.0.
    """
    config = grid_config.extraction

    # Determine the region to cover.
    if grid_config.roi is not None:
        region = grid_config.roi
    else:
        region = ROI(x=0, y=0, width=slide_width, height=slide_height)

    # Compute footprint and native level.
    resolution = resolve_level0_footprint(
        config, slide_mpp_x, slide_mpp_y, level_downsamples
    )
    fp_w, fp_h, native_level, native_ds = resolution.as_tuple()
    if fp_w <= 0 or fp_h <= 0:
        raise ValueError(f"Patch footprint must be positive, got ({fp_w}, {fp_h}).")

    sx, sy = compute_stride(config, fp_w, fp_h)

    # Generate grid positions.
    positions = _grid_positions(region, fp_w, fp_h, sx, sy, slide_width, slide_height,
                                config.boundary_policy, grid_config.max_grid_patches)

    total_candidates = len(positions)

    # Compute tissue fractions.
    if tissue_mask is not None:
        sat = _build_sat(tissue_mask.mask)
        tissue_fractions = _compute_fractions_batch(
            positions, fp_w, fp_h, sat, tissue_mask
        )
    else:
        tissue_fractions = [1.0] * total_candidates

    # Build patch records.
    patches: list[PatchRecord] = []
    accepted = 0
    rejected = 0

    for i, (px, py) in enumerate(positions):
        tf = tissue_fractions[i]
        is_accepted = tf >= config.min_tissue_fraction

        patch = PatchRecord(
            patch_id=f"p{i:06d}",
            x_level0=px,
            y_level0=py,
            width_level0=fp_w,
            height_level0=fp_h,
            output_width=config.output_width,
            output_height=config.output_height,
            native_level=native_level,
            native_level_downsample=native_ds,
            estimated_tissue_fraction=tf,
            accepted=is_accepted,
            target_mpp_x=config.target_mpp_x if config.resolution_mode.value == "target_mpp" else None,
            target_mpp_y=config.target_mpp_y if config.resolution_mode.value == "target_mpp" else None,
            actual_mpp_x=slide_mpp_x,
            actual_mpp_y=slide_mpp_y,
        )

        if is_accepted:
            patches.append(patch)
            accepted += 1
        else:
            rejected += 1

    if accepted > config.max_patch_count:
        raise PatchCountLimitError("max_patch_count", config.max_patch_count, accepted)

    return PatchGridResult(
        patches=patches,
        total_candidates=total_candidates,
        accepted_count=accepted,
        rejected_count=rejected,
        footprint_w=fp_w,
        footprint_h=fp_h,
        stride_x=sx,
        stride_y=sy,
        native_level=native_level,
        native_level_downsample=native_ds,
        roi=grid_config.roi,
        mpp_tolerance=(
            config.mpp_tolerance if config.resolution_mode.value == "target_mpp" else None
        ),
        mpp_tolerance_applied=resolution.mpp_tolerance_applied,
        slide_mpp_x=resolution.slide_mpp_x,
        slide_mpp_y=resolution.slide_mpp_y,
        effective_mpp_x=resolution.effective_mpp_x,
        effective_mpp_y=resolution.effective_mpp_y,
    )


def compute_tissue_fractions(
    positions: list[tuple[int, int]],
    footprint_w: int,
    footprint_h: int,
    tissue_mask: TissueMaskResult,
) -> list[float]:
    """Compute tissue fraction for a list of patch positions.

    Uses a summed-area table for O(1) per-patch queries.
    """
    sat = _build_sat(tissue_mask.mask)
    return _compute_fractions_batch(positions, footprint_w, footprint_h, sat, tissue_mask)


# --------------------------------------------------------------------------- #
# Internal: grid positions
# --------------------------------------------------------------------------- #
def _grid_positions(
    region: ROI,
    fp_w: int,
    fp_h: int,
    sx: int,
    sy: int,
    slide_w: int,
    slide_h: int,
    boundary_policy,
    max_patches: int,
) -> list[tuple[int, int]]:
    """Generate deterministic (x, y) grid positions in row-major order."""
    positions: list[tuple[int, int]] = []

    # Start positions aligned to the region origin.
    x0 = region.x
    y0 = region.y
    x_end = region.x + region.width
    y_end = region.y + region.height

    y = y0
    while y + fp_h <= y_end or (boundary_policy.value == "pad" and y < y_end):
        x = x0
        while x + fp_w <= x_end or (boundary_policy.value == "pad" and x < x_end):
            # Check slide bounds.
            if boundary_policy.value == "skip":
                if x + fp_w > slide_w or y + fp_h > slide_h:
                    break

            if len(positions) >= max_patches:
                # Never truncate silently: a partial grid would look complete.
                raise PatchCountLimitError(
                    "max_grid_patches",
                    max_patches,
                    _analytic_candidate_count(
                        region, fp_w, fp_h, sx, sy, slide_w, slide_h, boundary_policy
                    ),
                )
            positions.append((x, y))
            x += sx
        y += sy

    return positions


def _analytic_candidate_count(
    region: ROI,
    fp_w: int,
    fp_h: int,
    sx: int,
    sy: int,
    slide_w: int,
    slide_h: int,
    boundary_policy,
) -> int:
    """Candidate count of the grid (columns x rows) without enumerating it."""

    def axis(start: int, end: int, fp: int, stride: int, limit: int) -> int:
        if boundary_policy.value == "pad":
            span = end - start
            return 0 if span <= 0 else -(-span // stride)
        avail = min(end, limit) - fp - start
        return 0 if avail < 0 else avail // stride + 1

    cols = axis(region.x, region.x + region.width, fp_w, sx, slide_w)
    rows = axis(region.y, region.y + region.height, fp_h, sy, slide_h)
    return cols * rows


# --------------------------------------------------------------------------- #
# Internal: summed-area table for tissue fraction
# --------------------------------------------------------------------------- #
def _build_sat(mask: np.ndarray) -> np.ndarray:
    """Build a summed-area table (integral image) of the binary mask.

    Mask values: 0 or 255. We normalize to 0/1 before integrating.
    """
    binary = (mask > 0).astype(np.float64)
    sat = np.zeros((binary.shape[0] + 1, binary.shape[1] + 1), dtype=np.float64)
    sat[1:, 1:] = np.cumsum(np.cumsum(binary, axis=0), axis=1)
    return sat


def _compute_fractions_batch(
    positions: list[tuple[int, int]],
    fp_w: int,
    fp_h: int,
    sat: np.ndarray,
    tissue_mask: TissueMaskResult,
) -> list[float]:
    """Compute tissue fraction for each patch using the SAT.

    The patch at (x_level0, y_level0) with footprint (fp_w, fp_h) maps to
    a region in the mask. We use the SAT to compute the tissue pixel count
    in O(1) per patch.
    """
    scale_x = tissue_mask.scale_x
    scale_y = tissue_mask.scale_y
    mask_h, mask_w = tissue_mask.mask.shape[:2]

    fractions: list[float] = []
    for px, py in positions:
        # Map level-0 footprint to mask pixel bounds.
        mx0 = int(px / scale_x)
        my0 = int(py / scale_y)
        mx1 = int((px + fp_w) / scale_x)
        my1 = int((py + fp_h) / scale_y)

        # Clip to mask bounds.
        mx0 = max(0, min(mx0, mask_w))
        my0 = max(0, min(my0, mask_h))
        mx1 = max(0, min(mx1, mask_w))
        my1 = max(0, min(my1, mask_h))

        area = (mx1 - mx0) * (my1 - my0)
        if area <= 0:
            fractions.append(0.0)
            continue

        # SAT query: sum of tissue pixels in [my0:my1, mx0:mx1].
        tissue_count = (
            sat[my1, mx1] - sat[my0, mx1] - sat[my1, mx0] + sat[my0, mx0]
        )
        fractions.append(tissue_count / area)

    return fractions
