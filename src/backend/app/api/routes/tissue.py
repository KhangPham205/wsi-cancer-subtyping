"""Tissue mask generation and retrieval endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from app.api.deps import get_manager, get_tissue_service
from app.schemas.tissue import TissueDetectionParams, TissueMaskMetadata
from app.services.slide_manager import SlideManager
from app.services.tissue_service import TissueService

router = APIRouter(tags=["tissue"])


@router.post(
    "/slides/{slide_id}/tissue-mask",
    response_model=TissueMaskMetadata,
)
def generate_tissue_mask(
    slide_id: str,
    params: TissueDetectionParams | None = None,
    manager: SlideManager = Depends(get_manager),
    tissue_service: TissueService = Depends(get_tissue_service),
) -> TissueMaskMetadata:
    """Generate or retrieve a cached tissue mask for a slide."""
    if params is None:
        params = TissueDetectionParams()
    cached = tissue_service.generate_mask(manager, slide_id, params)
    return cached.metadata


@router.get(
    "/slides/{slide_id}/tissue-mask/{mask_id}",
    response_model=TissueMaskMetadata,
)
def get_tissue_mask(
    slide_id: str,
    mask_id: str,
    tissue_service: TissueService = Depends(get_tissue_service),
) -> TissueMaskMetadata:
    """Retrieve tissue-mask metadata by ID."""
    cached = tissue_service.get_mask(mask_id)
    if cached.slide_id != slide_id:
        from app.errors import TissueMaskNotFoundError

        raise TissueMaskNotFoundError(f"Mask '{mask_id}' does not belong to slide '{slide_id}'.")
    return cached.metadata


@router.get("/slides/{slide_id}/tissue-mask/{mask_id}/overlay")
def get_tissue_overlay(
    slide_id: str,
    mask_id: str,
    tissue_service: TissueService = Depends(get_tissue_service),
) -> Response:
    """Return the tissue-mask overlay as a transparent PNG.

    The overlay covers the entire level-0 extent at mask resolution.
    It is aligned with the WSI viewer via OpenSeadragon's overlay API.
    """
    cached = tissue_service.get_mask(mask_id)
    if cached.slide_id != slide_id:
        from app.errors import TissueMaskNotFoundError

        raise TissueMaskNotFoundError(f"Mask '{mask_id}' does not belong to slide '{slide_id}'.")
    return Response(
        content=cached.overlay_png,
        media_type="image/png",
        headers={
            "Cache-Control": "public, max-age=300, must-revalidate",
            "X-Mask-Width": str(cached.result.mask_width),
            "X-Mask-Height": str(cached.result.mask_height),
            "X-Level0-Width": str(cached.result.level0_width),
            "X-Level0-Height": str(cached.result.level0_height),
        },
    )
