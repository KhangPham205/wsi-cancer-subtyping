"""FastAPI dependency accessors for app-scoped services."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.core.config import Settings
from app.services.slide_manager import SlideManager
from app.services.slide_registry import SlideRegistry
from app.services.tile_service import TileService
from app.services.tissue_service import TissueService
from app.services.patch_service import PatchService
from app.services.analysis_service import AnalysisService
from app.services.explainability_service import ExplainabilityService
from app.services.report_service import ReportService
from app.services.screening_service import ScreeningService
from app.services.thumbnail_service import ThumbnailService
from app.services.upload_service import UploadService
from wsi_ai.generation.safety_texts import SafetyTexts


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_registry(request: Request) -> SlideRegistry:
    return request.app.state.registry


def get_manager(request: Request) -> SlideManager:
    return request.app.state.manager


def get_upload_service(request: Request) -> UploadService:
    return request.app.state.upload_service


def get_thumbnail_service(request: Request) -> ThumbnailService:
    return request.app.state.thumbnail_service


def get_tile_service(request: Request) -> TileService:
    return request.app.state.tile_service


def get_tissue_service(request: Request) -> TissueService:
    return request.app.state.tissue_service


def get_patch_service(request: Request) -> PatchService:
    return request.app.state.patch_service


def get_analysis_service(request: Request) -> AnalysisService:
    return request.app.state.analysis_service


def get_explainability_service(request: Request) -> ExplainabilityService:
    return request.app.state.explainability_service


def get_screening_service(request: Request) -> ScreeningService:
    return request.app.state.screening_service


def get_safety_texts(request: Request) -> SafetyTexts:
    return request.app.state.safety_texts


def get_assistant_service(request: Request) -> Any:
    return request.app.state.assistant_service


def get_assistant_status_service(request: Request) -> Any | None:
    """The 14-03 status service; None until 14-03 wires it (forward seam)."""
    return getattr(request.app.state, "assistant_status", None)


def get_report_service(request: Request) -> ReportService:
    return request.app.state.report_service
