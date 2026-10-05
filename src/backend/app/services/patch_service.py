"""Patch grid generation, preview, and persistence service.

Bridges ``wsi_ai.imaging.patch_sampling`` with the backend's ``SlideManager``.
Generates deterministic patch grids, reads individual patches from the
original SVS via OpenSlide, and persists patch coordinates to HDF5 + JSON
manifest.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from app.errors import ExtractionConfigError, PatchCountLimitExceededError, PatchNotFoundError
from app.schemas.tissue import (
    BoundaryPolicy,
    ExtractionResolutionMode,
    PatchExtractionParams,
    PatchGridPreviewResponse,
    PatchPreviewInfo,
    PatchRecordSummary,
    ROISpec,
)
from app.services.slide_manager import SlideManager
from app.services.tissue_service import CachedMask, TissueService
from wsi_ai.imaging.coordinate_transform import validate_roi
from wsi_ai.imaging.patch_extraction import (
    BoundaryPolicy as AiBoundaryPolicy,
    ExtractionResolutionMode as AiExtractionMode,
    PatchCountLimitError,
    PatchExtractionConfig,
    PatchRecord,
    read_patch,
)
from wsi_ai.imaging.patch_manifest import compute_extraction_id, write_patch_manifest
from wsi_ai.imaging.patch_sampling import PatchGridConfig, PatchGridResult, generate_patch_grid

logger = logging.getLogger(__name__)

MAX_RESPONSE_PATCHES = 5000
"""Hard limit on patches returned in a single API response."""


@dataclass
class CachedGrid:
    """In-memory cached patch grid."""

    extraction_id: str
    slide_id: str
    result: PatchGridResult
    config: PatchExtractionConfig
    resolution_mode: ExtractionResolutionMode


class PatchService:
    def __init__(self, processed_dir: Path) -> None:
        self.processed_dir = processed_dir
        self._cache: dict[str, CachedGrid] = {}  # extraction_id → CachedGrid

    # --------------------------------------------------------------- grid preview
    def generate_grid_preview(
        self,
        manager: SlideManager,
        tissue_service: TissueService,
        slide_id: str,
        params: PatchExtractionParams,
        roi: ROISpec | None,
        tissue_mask_id: str | None,
    ) -> PatchGridPreviewResponse:
        """Generate a patch-grid preview (metadata only, no image reading)."""
        # Get slide metadata.
        with manager.lease(slide_id) as entry:
            with entry.lock:
                slide_w, slide_h = entry.osr.dimensions
                level_downsamples = [float(d) for d in entry.osr.level_downsamples]
                slide_mpp_x = _get_mpp(entry.osr, "x")
                slide_mpp_y = _get_mpp(entry.osr, "y")

        # Build extraction config.
        config = _to_ai_config(params)

        # Build ROI.
        ai_roi = None
        if roi is not None:
            ai_roi = validate_roi(roi.x, roi.y, roi.width, roi.height)

        # Get tissue mask if provided.
        tissue_mask = None
        if tissue_mask_id is not None:
            cached_mask = tissue_service.get_mask(tissue_mask_id)
            tissue_mask = cached_mask.result

        # Generate grid.
        grid_config = PatchGridConfig(extraction=config, roi=ai_roi)
        try:
            result = generate_patch_grid(
                grid_config,
                slide_w,
                slide_h,
                level_downsamples,
                slide_mpp_x=slide_mpp_x,
                slide_mpp_y=slide_mpp_y,
                tissue_mask=tissue_mask,
            )
        except PatchCountLimitError as exc:
            # Must precede the generic ValueError branch (it is a ValueError).
            raise PatchCountLimitExceededError(str(exc)) from exc
        except ValueError as exc:
            raise ExtractionConfigError(str(exc)) from exc

        # Build extraction_id.
        extraction_id = compute_extraction_id(
            slide_id,
            config,
            ai_roi,
            tissue_mask_id,
            mpp_tolerance_applied=result.mpp_tolerance_applied,
        )

        # Cache.
        cached = CachedGrid(
            extraction_id=extraction_id,
            slide_id=slide_id,
            result=result,
            config=config,
            resolution_mode=params.resolution_mode,
        )
        self._cache[extraction_id] = cached

        # Build response (truncate if needed).
        patches_summary = [
            _to_summary(p) for p in result.patches[:MAX_RESPONSE_PATCHES]
        ]
        truncated = len(result.patches) > MAX_RESPONSE_PATCHES

        return PatchGridPreviewResponse(
            extraction_id=extraction_id,
            slide_id=slide_id,
            total_candidates=result.total_candidates,
            accepted_count=result.accepted_count,
            rejected_count=result.rejected_count,
            footprint_w=result.footprint_w,
            footprint_h=result.footprint_h,
            stride_x=result.stride_x,
            stride_y=result.stride_y,
            native_level=result.native_level,
            native_level_downsample=result.native_level_downsample,
            resolution_mode=params.resolution_mode,
            target_mpp_x=params.target_mpp_x,
            target_mpp_y=params.target_mpp_y,
            actual_mpp_x=slide_mpp_x,
            actual_mpp_y=slide_mpp_y,
            effective_mpp_x=result.effective_mpp_x,
            effective_mpp_y=result.effective_mpp_y,
            mpp_tolerance_applied=result.mpp_tolerance_applied,
            roi=roi,
            patches=patches_summary,
            truncated=truncated,
        )

    # --------------------------------------------------------------- patch preview
    def get_patch_preview(
        self,
        manager: SlideManager,
        slide_id: str,
        patch_id: str,
        extraction_id: str | None = None,
    ) -> tuple[bytes, PatchPreviewInfo]:
        """Read a single patch from the original SVS and return JPEG + metadata."""
        # Find the patch record.
        patch_record = self._find_patch(extraction_id, slide_id, patch_id)

        # Read the patch from the original SVS.
        with manager.lease(slide_id) as entry:
            with entry.lock:
                img = read_patch(entry.osr, patch_record, _get_config_for_patch(patch_record))

        # Encode as JPEG.
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        jpeg_bytes = buf.getvalue()

        # Determine if this is a native-level fallback.
        native_fallback = (
            patch_record.target_mpp_x is None
            and patch_record.actual_mpp_x is not None
        )

        info = PatchPreviewInfo(
            patch_id=patch_id,
            x_level0=patch_record.x_level0,
            y_level0=patch_record.y_level0,
            width_level0=patch_record.width_level0,
            height_level0=patch_record.height_level0,
            output_width=patch_record.output_width,
            output_height=patch_record.output_height,
            native_level=patch_record.native_level,
            estimated_tissue_fraction=patch_record.estimated_tissue_fraction,
            accepted=patch_record.accepted,
            target_mpp_x=patch_record.target_mpp_x,
            target_mpp_y=patch_record.target_mpp_y,
            actual_mpp_x=patch_record.actual_mpp_x,
            actual_mpp_y=patch_record.actual_mpp_y,
            resolution_mode="native_level" if native_fallback else "target_mpp",
            native_level_fallback=native_fallback,
        )

        return jpeg_bytes, info

    # --------------------------------------------------------------- persistence
    def persist_extraction(
        self,
        manager: SlideManager,
        slide_id: str,
        extraction_id: str,
        tissue_mask_id: str | None = None,
    ) -> Path:
        """Persist patch coordinates and manifest to disk (HDF5 + JSON).

        Delegates to ``wsi_ai.imaging.patch_manifest`` so batch scripts and the
        Phase 3 feature extractor read/write the identical format.
        """
        cached = self._cache.get(extraction_id)
        if cached is None:
            raise PatchNotFoundError(f"Extraction '{extraction_id}' not found.")

        with manager.lease(slide_id) as entry:
            with entry.lock:
                slide_w, slide_h = entry.osr.dimensions
                slide_version = str(manager.registry.file_version(entry.record.abs_path))

        out_dir = self.processed_dir / slide_id / extraction_id
        return write_patch_manifest(
            out_dir,
            slide_id=slide_id,
            slide_version=slide_version,
            slide_width=slide_w,
            slide_height=slide_h,
            extraction_id=extraction_id,
            tissue_mask_id=tissue_mask_id,
            config=cached.config,
            result=cached.result,
        )

    # --------------------------------------------------------------- internals
    def _find_patch(
        self, extraction_id: str | None, slide_id: str, patch_id: str
    ) -> PatchRecord:
        if extraction_id is not None:
            cached = self._cache.get(extraction_id)
            if cached is not None:
                for p in cached.result.patches:
                    if p.patch_id == patch_id:
                        return p

        # Search all grids for this slide.
        for cached in self._cache.values():
            if cached.slide_id != slide_id:
                continue
            for p in cached.result.patches:
                if p.patch_id == patch_id:
                    return p

        raise PatchNotFoundError(f"Patch '{patch_id}' not found for slide '{slide_id}'.")


# --------------------------------------------------------------------------- #
# Internal helpers
# --------------------------------------------------------------------------- #
def _to_ai_config(params: PatchExtractionParams) -> PatchExtractionConfig:
    return PatchExtractionConfig(
        output_width=params.output_width,
        output_height=params.output_height,
        resolution_mode=AiExtractionMode(params.resolution_mode.value),
        target_mpp_x=params.target_mpp_x,
        target_mpp_y=params.target_mpp_y,
        native_level=params.native_level,
        stride_x=params.stride_x,
        stride_y=params.stride_y,
        min_tissue_fraction=params.min_tissue_fraction,
        boundary_policy=AiBoundaryPolicy(params.boundary_policy.value),
        max_patch_count=params.max_patch_count,
        allow_upsampling=params.allow_upsampling,
        mpp_tolerance=params.mpp_tolerance,
    )


def _get_config_for_patch(patch: PatchRecord) -> PatchExtractionConfig:
    """Reconstruct a minimal config for reading a patch."""
    return PatchExtractionConfig(
        output_width=patch.output_width,
        output_height=patch.output_height,
    )


def _to_summary(p: PatchRecord) -> PatchRecordSummary:
    return PatchRecordSummary(
        patch_id=p.patch_id,
        x_level0=p.x_level0,
        y_level0=p.y_level0,
        width_level0=p.width_level0,
        height_level0=p.height_level0,
        output_width=p.output_width,
        output_height=p.output_height,
        native_level=p.native_level,
        native_level_downsample=p.native_level_downsample,
        estimated_tissue_fraction=p.estimated_tissue_fraction,
        accepted=p.accepted,
        target_mpp_x=p.target_mpp_x,
        target_mpp_y=p.target_mpp_y,
        actual_mpp_x=p.actual_mpp_x,
        actual_mpp_y=p.actual_mpp_y,
    )


def _get_mpp(osr, axis: str) -> float | None:
    import openslide

    key = getattr(openslide, f"PROPERTY_NAME_MPP_{axis.upper()}", f"openslide.mpp-{axis}")
    val = osr.properties.get(key)
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None
