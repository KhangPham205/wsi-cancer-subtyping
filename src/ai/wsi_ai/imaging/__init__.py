"""Image-processing subpackage: tissue detection, coordinates, patches."""

from wsi_ai.imaging.coordinate_transform import (
    level0_to_mask_coords,
    mask_to_level0_coords,
    clip_roi_to_bounds,
    validate_roi,
)
from wsi_ai.imaging.tissue_detection import (
    TissueDetectionConfig,
    TissueMaskResult,
    detect_tissue,
)
from wsi_ai.imaging.patch_extraction import (
    PatchExtractionConfig,
    PatchRecord,
    ExtractionResolutionMode,
    compute_level0_footprint,
    select_native_level,
)
from wsi_ai.imaging.patch_sampling import (
    PatchGridConfig,
    generate_patch_grid,
    compute_tissue_fractions,
)

__all__ = [
    "level0_to_mask_coords",
    "mask_to_level0_coords",
    "clip_roi_to_bounds",
    "validate_roi",
    "TissueDetectionConfig",
    "TissueMaskResult",
    "detect_tissue",
    "PatchExtractionConfig",
    "PatchRecord",
    "ExtractionResolutionMode",
    "compute_level0_footprint",
    "select_native_level",
    "PatchGridConfig",
    "generate_patch_grid",
    "compute_tissue_fractions",
]
