"""Patch grid preview, extraction, and preview endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from app.api.deps import get_manager, get_patch_service, get_tissue_service
from app.schemas.tissue import (
    PatchGridPreviewRequest,
    PatchGridPreviewResponse,
    PatchPreviewInfo,
)
from app.services.patch_service import PatchService
from app.services.slide_manager import SlideManager
from app.services.tissue_service import TissueService

router = APIRouter(tags=["patches"])


class PatchExtractionResponse(BaseModel):
    """Response for persistent extraction."""

    extraction_id: str
    slide_id: str
    patch_count: int
    total_candidates: int
    accepted_count: int
    rejected_count: int
    effective_mpp_x: float | None = None
    effective_mpp_y: float | None = None
    mpp_tolerance_applied: bool = False


@router.post(
    "/slides/{slide_id}/patches/preview",
    response_model=PatchGridPreviewResponse,
)
def preview_patch_grid(
    slide_id: str,
    request: PatchGridPreviewRequest,
    manager: SlideManager = Depends(get_manager),
    tissue_service: TissueService = Depends(get_tissue_service),
    patch_service: PatchService = Depends(get_patch_service),
) -> PatchGridPreviewResponse:
    """Generate a patch-grid preview (metadata only, no image reading)."""
    return patch_service.generate_grid_preview(
        manager,
        tissue_service,
        slide_id,
        request.extraction,
        request.roi,
        request.tissue_mask_id,
    )


@router.post(
    "/slides/{slide_id}/patches/extract",
    response_model=PatchExtractionResponse,
)
def extract_patches(
    slide_id: str,
    request: PatchGridPreviewRequest,
    manager: SlideManager = Depends(get_manager),
    tissue_service: TissueService = Depends(get_tissue_service),
    patch_service: PatchService = Depends(get_patch_service),
) -> PatchExtractionResponse:
    """Run persistent patch-coordinate extraction and save to disk."""
    preview = patch_service.generate_grid_preview(
        manager,
        tissue_service,
        slide_id,
        request.extraction,
        request.roi,
        request.tissue_mask_id,
    )

    # Artifacts are published under processed_dir/<slide_id>/<extraction_id>;
    # the response carries IDs and counts only, never a filesystem path (D-14).
    patch_service.persist_extraction(
        manager,
        slide_id,
        preview.extraction_id,
        request.tissue_mask_id,
    )

    return PatchExtractionResponse(
        extraction_id=preview.extraction_id,
        slide_id=slide_id,
        patch_count=preview.accepted_count,
        total_candidates=preview.total_candidates,
        accepted_count=preview.accepted_count,
        rejected_count=preview.rejected_count,
        effective_mpp_x=preview.effective_mpp_x,
        effective_mpp_y=preview.effective_mpp_y,
        mpp_tolerance_applied=preview.mpp_tolerance_applied,
    )


@router.get(
    "/slides/{slide_id}/patches/{extraction_id}/preview/{patch_id}",
    response_class=Response,
)
def preview_patch(
    slide_id: str,
    extraction_id: str,
    patch_id: str,
    manager: SlideManager = Depends(get_manager),
    patch_service: PatchService = Depends(get_patch_service),
) -> Response:
    """Return an individual patch preview as JPEG.

    The patch is read directly from the original SVS using the same extraction
    logic as the persistent pipeline.
    """
    jpeg_bytes, info = patch_service.get_patch_preview(
        manager, slide_id, patch_id, extraction_id,
    )
    headers = {
        "Content-Type": "image/jpeg",
        "Cache-Control": "public, max-age=300, must-revalidate",
        "X-Patch-X-Level0": str(info.x_level0),
        "X-Patch-Y-Level0": str(info.y_level0),
        "X-Patch-W-Level0": str(info.width_level0),
        "X-Patch-H-Level0": str(info.height_level0),
        "X-Patch-Native-Level": str(info.native_level),
        "X-Patch-Tissue-Fraction": str(info.estimated_tissue_fraction),
        "X-Patch-Resolution-Mode": info.resolution_mode,
        "X-Patch-Native-Fallback": str(info.native_level_fallback),
    }
    return Response(content=jpeg_bytes, media_type="image/jpeg", headers=headers)
