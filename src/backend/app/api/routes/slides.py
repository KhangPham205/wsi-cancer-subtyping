"""Slide metadata and listing endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_manager, get_registry, get_settings
from app.schemas.slides import HealthResponse, SlideMetadata, SlideSummary
from app.services.slide_manager import openslide_version
from app.services.slide_manager import SlideManager
from app.services.slide_registry import SlideRegistry
from app.core.config import Settings

router = APIRouter(tags=["slides"])


@router.get("/health", response_model=HealthResponse)
def health(
    registry: SlideRegistry = Depends(get_registry),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    summaries = registry.list_summaries()
    return HealthResponse(
        openslide_version=openslide_version(),
        data_dir=str(settings.resolved_data_dir),
        slides_count=len(summaries),
    )


@router.get("/slides", response_model=list[SlideSummary])
def list_slides(registry: SlideRegistry = Depends(get_registry)) -> list[SlideSummary]:
    return registry.list_summaries()


@router.get("/slides/{slide_id}", response_model=SlideMetadata)
def get_slide(slide_id: str, manager: SlideManager = Depends(get_manager)) -> SlideMetadata:
    return manager.get_metadata(slide_id)
