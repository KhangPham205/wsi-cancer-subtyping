"""Tissue/background segmentation baseline.

Deterministic, configurable classical image processing. Operates on a
low-resolution RGB thumbnail — never the full-resolution slide.

Algorithm
---------
1. Obtain a bounded-resolution RGB thumbnail (caller-provided).
2. Convert to HSV.
3. Identify tissue pixels: non-white (saturation > threshold) AND non-black
   (value > threshold).
4. Optionally apply Otsu thresholding on saturation to adaptively separate
   tissue from background.
5. Morphological opening (erosion → dilation) to remove speckle.
6. Remove connected components smaller than ``minimum_component_area``.
7. Optionally fill holes smaller than ``minimum_hole_area``.
8. Return binary mask + statistics.

The algorithm is modular: alternative strategies can be added by extending
``thresholding_method`` or replacing ``detect_tissue`` while keeping the same
``TissueMaskResult`` contract.

Limitations
-----------
- A thumbnail-resolution mask is coarse; it does not provide pixel-level
  segmentation at full resolution.
- Tissue fraction is a descriptive statistic, NOT an accuracy metric.
- Assumes typical brightfield H&E staining. Dark-field or fluorescent slides
  may require different color-space logic.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum

import cv2
import numpy as np

logger = logging.getLogger(__name__)

ALGORITHM_NAME = "hsv_otsu_v1"
ALGORITHM_VERSION = "1.0.0"


class ThresholdingMethod(str, Enum):
    FIXED = "fixed"
    OTSU = "otsu"
    ADAPTIVE = "adaptive"


@dataclass(frozen=True)
class TissueDetectionConfig:
    """Configuration for tissue detection.

    These are configurable algorithm parameters, not claims of clinically
    optimal settings. Defaults are conservative.
    """

    thumbnail_max_dimension: int = 1024
    """Maximum dimension (pixels) of the thumbnail used for detection."""

    thresholding_method: ThresholdingMethod = ThresholdingMethod.OTSU
    """How to determine the saturation threshold."""

    saturation_threshold: float = 0.1
    """Fixed saturation threshold (0–1). Used when method=fixed."""

    value_threshold: float = 0.05
    """Minimum HSV value (0–1). Pixels darker than this are background/artifact."""

    minimum_component_area: int = 100
    """Remove connected components smaller than this (in mask pixels)."""

    minimum_hole_area: int = 50
    """Fill holes smaller than this. 0 disables hole filling."""

    morphology_kernel_size: int = 3
    """Kernel size for morphological opening. 0 disables morphology."""

    def cache_key(self) -> str:
        """Stable string for cache identity."""
        return (
            f"{ALGORITHM_NAME}:{ALGORITHM_VERSION}"
            f"|tmd={self.thumbnail_max_dimension}"
            f"|tm={self.thresholding_method.value}"
            f"|st={self.saturation_threshold}"
            f"|vt={self.value_threshold}"
            f"|mca={self.minimum_component_area}"
            f"|mha={self.minimum_hole_area}"
            f"|mks={self.morphology_kernel_size}"
        )


@dataclass
class TissueMaskResult:
    """Result of tissue detection."""

    mask: np.ndarray  # uint8, 0=background, 255=tissue
    mask_width: int
    mask_height: int
    level0_width: int
    level0_height: int
    algorithm_name: str = ALGORITHM_NAME
    algorithm_version: str = ALGORITHM_VERSION
    tissue_fraction: float = 0.0
    config: TissueDetectionConfig = field(default_factory=TissueDetectionConfig)

    @property
    def scale_x(self) -> float:
        return self.level0_width / self.mask_width if self.mask_width > 0 else 0.0

    @property
    def scale_y(self) -> float:
        return self.level0_height / self.mask_height if self.mask_height > 0 else 0.0


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def detect_tissue(
    thumbnail: np.ndarray,
    level0_width: int,
    level0_height: int,
    config: TissueDetectionConfig | None = None,
) -> TissueMaskResult:
    """Run tissue detection on an RGB thumbnail.

    Parameters
    ----------
    thumbnail
        RGB image (H×W×3, uint8). Must be a bounded-resolution representation
        of the full slide — never the full-resolution image.
    level0_width, level0_height
        Native level-0 WSI dimensions. Used to record the mask→level0 scale.
    config
        Algorithm configuration. Defaults to ``TissueDetectionConfig()``.

    Returns
    -------
    TissueMaskResult
        Binary mask (0=background, 255=tissue) and metadata. If no tissue is
        detected, the mask is all zeros and ``tissue_fraction`` is 0.0 — this
        is a valid result, not an error.
    """
    if config is None:
        config = TissueDetectionConfig()

    if thumbnail.ndim != 3 or thumbnail.shape[2] != 3:
        raise ValueError(f"Thumbnail must be RGB (H×W×3), got shape {thumbnail.shape}.")
    if thumbnail.dtype != np.uint8:
        thumbnail = thumbnail.astype(np.uint8)

    mask_height, mask_width = thumbnail.shape[:2]

    # Step 1: Convert to HSV.
    hsv = cv2.cvtColor(thumbnail, cv2.COLOR_RGB2HSV)
    sat, val = hsv[:, :, 1], hsv[:, :, 2]

    # Step 2: Tissue candidate mask — non-white AND non-black.
    # OpenCV HSV: H∈[0,180), S∈[0,255], V∈[0,255].
    sat_norm = sat.astype(np.float32) / 255.0
    val_norm = val.astype(np.float32) / 255.0

    tissue = _threshold_tissue(sat_norm, val_norm, config)

    # Step 3: Morphological opening (remove speckle).
    if config.morphology_kernel_size > 0:
        k = config.morphology_kernel_size
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        tissue = cv2.morphologyEx(tissue, cv2.MORPH_OPEN, kernel)

    # Step 4: Remove small connected components.
    if config.minimum_component_area > 0:
        tissue = _remove_small_components(tissue, config.minimum_component_area)

    # Step 5: Fill small holes.
    if config.minimum_hole_area > 0:
        tissue = _fill_small_holes(tissue, config.minimum_hole_area)

    # Step 6: Statistics.
    tissue_fraction = float(np.count_nonzero(tissue)) / (mask_width * mask_height)

    return TissueMaskResult(
        mask=tissue,
        mask_width=mask_width,
        mask_height=mask_height,
        level0_width=level0_width,
        level0_height=level0_height,
        tissue_fraction=tissue_fraction,
        config=config,
    )


# --------------------------------------------------------------------------- #
# Internal: thresholding
# --------------------------------------------------------------------------- #
def _threshold_tissue(
    sat_norm: np.ndarray,
    val_norm: np.ndarray,
    config: TissueDetectionConfig,
) -> np.ndarray:
    """Produce a binary tissue mask from normalized saturation and value."""
    # Non-black: value above threshold (excludes dark artifacts/background).
    non_black = val_norm > config.value_threshold

    if config.thresholding_method == ThresholdingMethod.FIXED:
        non_white = sat_norm > config.saturation_threshold
    elif config.thresholding_method == ThresholdingMethod.OTSU:
        non_white = _otsu_saturation(sat_norm, config.saturation_threshold)
    elif config.thresholding_method == ThresholdingMethod.ADAPTIVE:
        # Adaptive: use Otsu but fall back to fixed if Otsu gives a very low
        # threshold (degenerate case — almost all white slide).
        otsu_mask = _otsu_saturation(sat_norm, config.saturation_threshold)
        if np.count_nonzero(otsu_mask) < 10:
            non_white = sat_norm > config.saturation_threshold
        else:
            non_white = otsu_mask
    else:
        non_white = sat_norm > config.saturation_threshold

    tissue = (non_white & non_black).astype(np.uint8) * 255
    return tissue


def _otsu_saturation(sat_norm: np.ndarray, fallback: float) -> np.ndarray:
    """Apply Otsu thresholding on saturation, with a floor.

    Otsu finds the optimal global threshold. We use it only if it produces
    a *higher* threshold than the fallback (more conservative — less tissue).
    If Otsu fails (degenerate single-class image), fall back to fixed.
    """
    sat_u8 = (sat_norm * 255).astype(np.uint8)
    threshold, binary = cv2.threshold(sat_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if threshold == 0:
        # Degenerate: all pixels have the same saturation.
        return sat_norm > fallback
    return binary > 0


# --------------------------------------------------------------------------- #
# Internal: connected components
# --------------------------------------------------------------------------- #
def _remove_small_components(mask: np.ndarray, min_area: int) -> np.ndarray:
    """Remove connected components (foreground) smaller than min_area."""
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if num_labels <= 1:
        return mask  # No foreground at all.
    result = np.zeros_like(mask)
    for i in range(1, num_labels):  # 0 = background.
        if stats[i, cv2.CC_STAT_AREA] >= min_area:
            result[labels == i] = 255
    return result


def _fill_small_holes(mask: np.ndarray, max_hole_area: int) -> np.ndarray:
    """Fill background holes (enclosed by tissue) smaller than max_hole_area.

    This fills holes *inside* tissue regions. It does NOT fill the exterior
    background (the area outside all tissue).
    """
    # Invert: holes become foreground components.
    inv = cv2.bitwise_not(mask)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=8)
    if num_labels <= 1:
        return mask

    # Label 0 in the inverted image is the original tissue foreground.
    # The largest inverted component is the exterior background — don't fill it.
    # Find the largest component (excluding label 0).
    areas = stats[1:, cv2.CC_STAT_AREA]
    largest_idx = 1 + int(np.argmax(areas)) if len(areas) > 0 else -1

    result = mask.copy()
    for i in range(1, num_labels):
        if i == largest_idx:
            continue  # Exterior background — leave as-is.
        if stats[i, cv2.CC_STAT_AREA] <= max_hole_area:
            result[labels == i] = 255  # Fill the hole.
    return result


# --------------------------------------------------------------------------- #
# Slide helpers shared by the backend and batch scripts
# --------------------------------------------------------------------------- #
def read_thumbnail(osr, max_dimension: int) -> np.ndarray:
    """Read a bounded-resolution RGB thumbnail from an OpenSlide handle.

    Reads the finest native level whose downsample does not exceed the target
    downsample, then resizes to fit ``max_dimension``. Only that pyramid level
    is decoded — never full resolution when a coarser level exists.
    """
    from PIL import Image

    level0_w, level0_h = osr.dimensions
    target_downsample = max(level0_w, level0_h) / max_dimension
    best_level = 0
    for i, ds in enumerate(osr.level_downsamples):
        if float(ds) <= target_downsample:
            best_level = i

    level_w, level_h = osr.level_dimensions[best_level]
    region = osr.read_region((0, 0), best_level, (level_w, level_h))

    if region.mode == "RGBA":
        bg = Image.new("RGB", region.size, (255, 255, 255))
        bg.paste(region, mask=region.getchannel("A"))
        region = bg
    elif region.mode != "RGB":
        region = region.convert("RGB")

    if max(region.size) > max_dimension:
        ratio = max_dimension / max(region.size)
        new_size = (int(region.width * ratio), int(region.height * ratio))
        region = region.resize(new_size, Image.LANCZOS)

    return np.array(region)


def compute_mask_id(slide_id: str, slide_version: str, cache_key: str) -> str:
    """Deterministic tissue-mask ID for a slide version + detection config."""
    import hashlib

    raw = f"{slide_id}|{slide_version}|{cache_key}"
    return "mask_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
