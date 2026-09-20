"""Coordinate transformations between WSI coordinate systems.

Canonical coordinate system
---------------------------
All persistent spatial coordinates use **native level-0 WSI pixels**:
origin top-left, x right, y down. This matches the Phase 1 convention.

Coordinate systems distinguished here:
  A. Native level-0 image coordinates  — the canonical system.
  B. Native pyramid-level coordinates  — level N pixels (downsampled).
  C. Tissue-mask pixel coordinates     — mask array indices.
  D. Patch output pixels               — extracted patch image dimensions.
  E. OpenSeadragon viewport coordinates — handled in the frontend.
  F. Browser viewer-element coordinates — handled in the frontend.

This module provides explicit, tested conversions for A↔B and A↔C.
E and F are frontend concerns and not handled here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

import numpy as np


class ROI(NamedTuple):
    """Rectangular region of interest in native level-0 WSI pixels."""

    x: int
    y: int
    width: int
    height: int

    @property
    def x2(self) -> int:
        return self.x + self.width

    @property
    def y2(self) -> int:
        return self.y + self.height

    def area(self) -> int:
        return self.width * self.height


@dataclass(frozen=True)
class MaskScale:
    """Scale factors mapping mask pixels to level-0 WSI pixels.

    ``level0_x = mask_x * scale_x``
    ``level0_y = mask_y * scale_y``
    """

    scale_x: float
    scale_y: float

    def __post_init__(self) -> None:
        if self.scale_x <= 0 or self.scale_y <= 0:
            raise ValueError(f"Mask scales must be positive, got ({self.scale_x}, {self.scale_y}).")


# --------------------------------------------------------------------------- #
# Level-0 ↔ mask coordinate conversion
# --------------------------------------------------------------------------- #
def mask_to_level0_scale(
    level0_width: int,
    level0_height: int,
    mask_width: int,
    mask_height: int,
) -> MaskScale:
    """Compute the scale factor from mask pixels to level-0 pixels.

    The mask covers the *entire* level-0 extent, so:
        scale_x = level0_width / mask_width
        scale_y = level0_height / mask_height
    """
    _validate_positive_dims(level0_width, level0_height, "level0")
    _validate_positive_dims(mask_width, mask_height, "mask")
    return MaskScale(
        scale_x=level0_width / mask_width,
        scale_y=level0_height / mask_height,
    )


def mask_to_level0_coords(
    mask_x: float,
    mask_y: float,
    scale: MaskScale,
) -> tuple[float, float]:
    """Convert mask pixel coordinates to level-0 WSI pixel coordinates."""
    return mask_x * scale.scale_x, mask_y * scale.scale_y


def level0_to_mask_coords(
    level0_x: float,
    level0_y: float,
    scale: MaskScale,
) -> tuple[float, float]:
    """Convert level-0 WSI pixel coordinates to mask pixel coordinates."""
    return level0_x / scale.scale_x, level0_y / scale.scale_y


def level0_region_to_mask_region(
    roi: ROI,
    scale: MaskScale,
    mask_width: int,
    mask_height: int,
) -> tuple[int, int, int, int]:
    """Map a level-0 ROI to mask pixel bounds (x, y, w, h), clipped to mask.

    Returns integer mask coordinates suitable for array slicing.
    """
    mx0 = int(np.floor(roi.x / scale.scale_x))
    my0 = int(np.floor(roi.y / scale.scale_y))
    mx1 = int(np.ceil(roi.x2 / scale.scale_x))
    my1 = int(np.ceil(roi.y2 / scale.scale_y))
    # Clip to mask bounds.
    mx0 = max(0, min(mx0, mask_width))
    my0 = max(0, min(my0, mask_height))
    mx1 = max(0, min(mx1, mask_width))
    my1 = max(0, min(my1, mask_height))
    return mx0, my0, max(0, mx1 - mx0), max(0, my1 - my0)


# --------------------------------------------------------------------------- #
# Level-0 ↔ native pyramid level
# --------------------------------------------------------------------------- #
def level0_to_native_level_coords(
    level0_x: float,
    level0_y: float,
    downsample: float,
) -> tuple[float, float]:
    """Convert level-0 coordinates to coordinates at a native pyramid level.

    ``downsample`` is the actual downsample factor for that level
    (from ``OpenSlide.level_downsamples``), which may be non-integer.
    """
    if downsample <= 0:
        raise ValueError(f"Downsample must be positive, got {downsample}.")
    return level0_x / downsample, level0_y / downsample


def native_level_to_level0_coords(
    level_x: float,
    level_y: float,
    downsample: float,
) -> tuple[float, float]:
    """Convert native pyramid-level coordinates back to level-0."""
    if downsample <= 0:
        raise ValueError(f"Downsample must be positive, got {downsample}.")
    return level_x * downsample, level_y * downsample


# --------------------------------------------------------------------------- #
# ROI validation and clipping
# --------------------------------------------------------------------------- #
def validate_roi(x: int, y: int, width: int, height: int) -> ROI:
    """Validate an ROI and return a typed ``ROI``.

    Rejects NaN, infinity, negative dimensions, or zero/negative area.
    """
    for name, val in [("x", x), ("y", y), ("width", width), ("height", height)]:
        if not np.isfinite(val):
            raise ValueError(f"ROI {name} is not finite: {val}.")
    if width <= 0 or height <= 0:
        raise ValueError(f"ROI width and height must be positive, got ({width}, {height}).")
    if x < 0 or y < 0:
        raise ValueError(f"ROI x and y must be non-negative, got ({x}, {y}).")
    return ROI(x=int(x), y=int(y), width=int(width), height=int(height))


def clip_roi_to_bounds(
    x: int,
    y: int,
    width: int,
    height: int,
    bounds_width: int,
    bounds_height: int,
) -> ROI | None:
    """Clip a rectangular region to the slide bounds.

    Returns ``None`` if the clipped region has zero or negative area
    (the rectangle is entirely outside the bounds).
    """
    _validate_positive_dims(bounds_width, bounds_height, "bounds")

    x0 = max(0, int(x))
    y0 = max(0, int(y))
    x1 = min(int(bounds_width), int(x + width))
    y1 = min(int(bounds_height), int(y + height))

    w = x1 - x0
    h = y1 - y0
    if w <= 0 or h <= 0:
        return None
    return ROI(x=x0, y=y0, width=w, height=h)


# --------------------------------------------------------------------------- #
# Internal helpers
# --------------------------------------------------------------------------- #
def _validate_positive_dims(w: int, h: int, name: str) -> None:
    if w <= 0 or h <= 0:
        raise ValueError(f"{name} dimensions must be positive, got ({w}, {h}).")
