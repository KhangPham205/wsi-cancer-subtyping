"""FastAPI dependency accessors for app-scoped services."""

from __future__ import annotations

from fastapi import Request

from app.core.config import Settings
from app.services.slide_manager import SlideManager
from app.services.slide_registry import SlideRegistry
from app.services.tile_service import TileService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_registry(request: Request) -> SlideRegistry:
    return request.app.state.registry


def get_manager(request: Request) -> SlideManager:
    return request.app.state.manager


def get_tile_service(request: Request) -> TileService:
    return request.app.state.tile_service
