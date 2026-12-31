"""Slide metadata and listing endpoints."""

from __future__ import annotations

from importlib import metadata

from fastapi import APIRouter, Depends, Header, Response

from app.api.deps import get_analysis_service, get_manager, get_registry, get_thumbnail_service
from app.schemas.slides import HealthResponse, SlideMetadata, SlideSummary
from app.services.analysis_service import AnalysisService
from app.services.slide_manager import openslide_version
from app.services.slide_manager import SlideManager
from app.services.slide_registry import SlideRegistry
from app.services.thumbnail_service import ThumbnailService

router = APIRouter(tags=["slides"])


def _app_version() -> str:
    """Installed ``wsi-backend`` version; the honest "unknown" when it is not installed."""
    try:
        return metadata.version("wsi-backend")
    except metadata.PackageNotFoundError:
        return "unknown"


@router.get("/health", response_model=HealthResponse)
def health(registry: SlideRegistry = Depends(get_registry)) -> HealthResponse:
    summaries = registry.list_summaries()
    return HealthResponse(
        openslide_version=openslide_version(),
        slides_count=len(summaries),
        app_version=_app_version(),
        data_dir_ok=registry.data_dir.is_dir(),
    )


@router.get("/slides", response_model=list[SlideSummary])
def list_slides(
    registry: SlideRegistry = Depends(get_registry),
    analysis: AnalysisService = Depends(get_analysis_service),
) -> list[SlideSummary]:
    return analysis.with_analysis_states(registry.list_summaries())


@router.get("/slides/{slide_id}", response_model=SlideMetadata)
def get_slide(slide_id: str, manager: SlideManager = Depends(get_manager)) -> SlideMetadata:
    return manager.get_metadata(slide_id)


@router.get("/slides/{slide_id}/thumbnail.jpg")
def get_thumbnail(
    slide_id: str,
    thumbnails: ThumbnailService = Depends(get_thumbnail_service),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
) -> Response:
    """Small image of the tissue, from the slide pyramid only (never the embedded label or macro photo)."""
    # "no-cache" revalidates on every use, so a replaced slide file never keeps its old picture.
    headers = {"Cache-Control": "no-cache"}
    if if_none_match and if_none_match == thumbnails.etag(slide_id):
        return Response(status_code=304, headers={**headers, "ETag": if_none_match})
    body, etag = thumbnails.thumbnail(slide_id)
    return Response(content=body, media_type="image/jpeg", headers={**headers, "ETag": etag})
