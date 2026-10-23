"""Slide metadata and listing endpoints."""

from __future__ import annotations

from importlib import metadata

from fastapi import APIRouter, Depends

from app.api.deps import get_manager, get_registry
from app.schemas.slides import HealthResponse, SlideMetadata, SlideSummary
from app.services.slide_manager import openslide_version
from app.services.slide_manager import SlideManager
from app.services.slide_registry import SlideRegistry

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
def list_slides(registry: SlideRegistry = Depends(get_registry)) -> list[SlideSummary]:
    return registry.list_summaries()


@router.get("/slides/{slide_id}", response_model=SlideMetadata)
def get_slide(slide_id: str, manager: SlideManager = Depends(get_manager)) -> SlideMetadata:
    return manager.get_metadata(slide_id)
