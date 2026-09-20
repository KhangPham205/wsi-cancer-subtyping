"""Patch grid generation, preview, and persistence service.

Bridges ``wsi_ai.imaging.patch_sampling`` with the backend's ``SlideManager``.
Generates deterministic patch grids, reads individual patches from the
original SVS via OpenSlide, and persists patch coordinates to HDF5 + JSON
manifest.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from app.errors import ExtractionConfigError, PatchNotFoundError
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
from wsi_ai.imaging.coordinate_transform import ROI, validate_roi
from wsi_ai.imaging.patch_extraction import (
    BoundaryPolicy as AiBoundaryPolicy,
    ExtractionResolutionMode as AiExtractionMode,
    PatchExtractionConfig,
    PatchRecord,
    read_patch,
)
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
        except ValueError as exc:
            raise ExtractionConfigError(str(exc)) from exc

        # Build extraction_id.
        extraction_id = _compute_extraction_id(slide_id, config, ai_roi, tissue_mask_id)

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
        """Persist patch coordinates and manifest to disk (HDF5 + JSON)."""
        cached = self._cache.get(extraction_id)
        if cached is None:
            raise PatchNotFoundError(f"Extraction '{extraction_id}' not found.")

        with manager.lease(slide_id) as entry:
            with entry.lock:
                slide_w, slide_h = entry.osr.dimensions
                slide_version = str(manager.registry.file_version(entry.record.abs_path))

        result = cached.result
        config = cached.config

        # Output directory.
        out_dir = self.processed_dir / slide_id / extraction_id
        out_dir.mkdir(parents=True, exist_ok=True)

        # Write HDF5 patch coordinates.
        import h5py

        h5_path = out_dir / "patches.h5"
        n = len(result.patches)
        with h5py.File(str(h5_path), "w") as f:
            dt = h5py.special_dtype(vlen=str)
            ds_ids = f.create_dataset("patch_id", (n,), dtype=dt)
            ds_x = f.create_dataset("x_level0", (n,), dtype="int64")
            ds_y = f.create_dataset("y_level0", (n,), dtype="int64")
            ds_w = f.create_dataset("width_level0", (n,), dtype="int64")
            ds_h = f.create_dataset("height_level0", (n,), dtype="int64")
            ds_ow = f.create_dataset("output_width", (n,), dtype="int32")
            ds_oh = f.create_dataset("output_height", (n,), dtype="int32")
            ds_tf = f.create_dataset("tissue_fraction", (n,), dtype="float32")
            ds_acc = f.create_dataset("accepted", (n,), dtype="bool")

            for i, p in enumerate(result.patches):
                ds_ids[i] = p.patch_id
                ds_x[i] = p.x_level0
                ds_y[i] = p.y_level0
                ds_w[i] = p.width_level0
                ds_h[i] = p.height_level0
                ds_ow[i] = p.output_width
                ds_oh[i] = p.output_height
                ds_tf[i] = p.estimated_tissue_fraction
                ds_acc[i] = p.accepted

        # Write manifest JSON.
        manifest = {
            "slide_id": slide_id,
            "slide_version": slide_version,
            "extraction_id": extraction_id,
            "original_dimensions": {"width": slide_w, "height": slide_h},
            "tissue_mask_id": tissue_mask_id,
            "extraction_config": {
                "output_width": config.output_width,
                "output_height": config.output_height,
                "resolution_mode": cached.resolution_mode.value,
                "target_mpp_x": config.target_mpp_x,
                "target_mpp_y": config.target_mpp_y,
                "native_level": config.native_level,
                "stride_x": config.stride_x,
                "stride_y": config.stride_y,
                "min_tissue_fraction": config.min_tissue_fraction,
                "boundary_policy": config.boundary_policy.value,
                "max_patch_count": config.max_patch_count,
            },
            "footprint": {"width": result.footprint_w, "height": result.footprint_h},
            "stride": {"x": result.stride_x, "y": result.stride_y},
            "native_level": result.native_level,
            "native_level_downsample": result.native_level_downsample,
            "roi": {
                "x": result.roi.x, "y": result.roi.y,
                "width": result.roi.width, "height": result.roi.height,
            } if result.roi else None,
            "coordinate_system": "level0_wsi_pixels",
            "extraction_algorithm": "patch_extraction_v1",
            "algorithm_version": "1.0.0",
            "patch_count": len(result.patches),
            "total_candidates": result.total_candidates,
            "accepted_count": result.accepted_count,
            "rejected_count": result.rejected_count,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "files": {
                "patches_h5": "patches.h5",
                "manifest": "patch_manifest.json",
            },
        }
        manifest_path = out_dir / "patch_manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2))

        return out_dir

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


def _compute_extraction_id(
    slide_id: str,
    config: PatchExtractionConfig,
    roi: ROI | None,
    tissue_mask_id: str | None,
) -> str:
    raw = f"{slide_id}|{config.cache_key()}|{roi}|{tissue_mask_id}"
    return "ext_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
