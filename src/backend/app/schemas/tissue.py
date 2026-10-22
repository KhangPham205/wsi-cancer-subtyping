"""Pydantic schemas for tissue detection and patch extraction (Phase 2)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Tissue detection
# --------------------------------------------------------------------------- #
class ThresholdingMethod(str, Enum):
    FIXED = "fixed"
    OTSU = "otsu"
    ADAPTIVE = "adaptive"


class TissueDetectionParams(BaseModel):
    """Configurable parameters for tissue detection."""

    thumbnail_max_dimension: int = Field(default=1024, ge=64, le=8192)
    thresholding_method: ThresholdingMethod = ThresholdingMethod.OTSU
    saturation_threshold: float = Field(default=0.1, ge=0.0, le=1.0)
    value_threshold: float = Field(default=0.05, ge=0.0, le=1.0)
    minimum_component_area: int = Field(default=100, ge=0)
    minimum_hole_area: int = Field(default=50, ge=0)
    morphology_kernel_size: int = Field(default=3, ge=0, le=31)


class TissueMaskMetadata(BaseModel):
    """Metadata for a generated tissue mask."""

    mask_id: str
    slide_id: str
    slide_version: str
    mask_width: int
    mask_height: int
    level0_width: int
    level0_height: int
    mask_to_level0_scale_x: float
    mask_to_level0_scale_y: float
    algorithm_name: str
    algorithm_version: str
    processing_parameters: TissueDetectionParams
    created_at: str
    tissue_fraction: float
    overlay_url: str
    cache_key: str


# --------------------------------------------------------------------------- #
# ROI
# --------------------------------------------------------------------------- #
class ROISpec(BaseModel):
    """Rectangular ROI in native level-0 WSI pixels."""

    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)


# --------------------------------------------------------------------------- #
# Patch extraction
# --------------------------------------------------------------------------- #
class ExtractionResolutionMode(str, Enum):
    TARGET_MPP = "target_mpp"
    NATIVE_LEVEL = "native_level"


class BoundaryPolicy(str, Enum):
    SKIP = "skip"
    PAD = "pad"


class PatchExtractionParams(BaseModel):
    """Configuration for patch extraction."""

    output_width: int = Field(default=256, gt=0, le=4096)
    output_height: int = Field(default=256, gt=0, le=4096)
    resolution_mode: ExtractionResolutionMode = ExtractionResolutionMode.TARGET_MPP
    target_mpp_x: float | None = Field(default=None, gt=0)
    target_mpp_y: float | None = Field(default=None, gt=0)
    native_level: int | None = Field(default=None, ge=0)
    stride_x: int | None = Field(default=None, gt=0)
    stride_y: int | None = Field(default=None, gt=0)
    min_tissue_fraction: float = Field(default=0.0, ge=0.0, le=1.0)
    boundary_policy: BoundaryPolicy = BoundaryPolicy.SKIP
    max_patch_count: int = Field(default=100_000, gt=0, le=1_000_000)
    allow_upsampling: bool = False
    mpp_tolerance: float = Field(default=0.05, ge=0.0, le=0.10)
    """Allowed downsample shortfall in target_mpp mode (HYG-02); 0 = strict."""


class PatchGridPreviewRequest(BaseModel):
    """Request body for patch-grid preview."""

    extraction: PatchExtractionParams
    roi: ROISpec | None = None
    tissue_mask_id: str | None = None


class PatchRecordSummary(BaseModel):
    """Per-patch metadata (no image data)."""

    patch_id: str
    x_level0: int
    y_level0: int
    width_level0: int
    height_level0: int
    output_width: int
    output_height: int
    native_level: int
    native_level_downsample: float
    estimated_tissue_fraction: float
    accepted: bool
    target_mpp_x: float | None = None
    target_mpp_y: float | None = None
    actual_mpp_x: float | None = None
    actual_mpp_y: float | None = None


class PatchGridPreviewResponse(BaseModel):
    """Patch-grid preview result."""

    extraction_id: str
    slide_id: str
    total_candidates: int
    accepted_count: int
    rejected_count: int
    footprint_w: int
    footprint_h: int
    stride_x: int
    stride_y: int
    native_level: int
    native_level_downsample: float
    resolution_mode: ExtractionResolutionMode
    target_mpp_x: float | None = None
    target_mpp_y: float | None = None
    actual_mpp_x: float | None = None
    actual_mpp_y: float | None = None
    effective_mpp_x: float | None = None
    effective_mpp_y: float | None = None
    mpp_tolerance_applied: bool = False
    """True if the MPP tolerance changed the footprint (slide slightly coarser than target)."""
    roi: ROISpec | None = None
    patches: list[PatchRecordSummary]
    truncated: bool = False
    """True if patches list was truncated due to response limits."""


class PatchPreviewInfo(BaseModel):
    """Metadata for an individual patch preview."""

    patch_id: str
    x_level0: int
    y_level0: int
    width_level0: int
    height_level0: int
    output_width: int
    output_height: int
    native_level: int
    estimated_tissue_fraction: float
    accepted: bool
    target_mpp_x: float | None = None
    target_mpp_y: float | None = None
    actual_mpp_x: float | None = None
    actual_mpp_y: float | None = None
    resolution_mode: str
    native_level_fallback: bool = False
