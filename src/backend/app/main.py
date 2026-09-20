"""FastAPI application factory and lifespan for the Phase 1 WSI viewer backend."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import slides, tiles, tissue, patches
from app.core.config import Settings, get_settings
from app.errors import register_exception_handlers
from app.services.slide_manager import SlideManager
from app.services.slide_registry import SlideRegistry
from app.services.tile_service import TileService
from app.services.tissue_service import TissueService
from app.services.patch_service import PatchService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        data_dir = settings.resolved_data_dir
        data_dir.mkdir(parents=True, exist_ok=True)

        registry = SlideRegistry(data_dir)
        tile_service = TileService(
            tile_size=settings.tile_size,
            overlap=settings.overlap,
            limit_bounds=settings.limit_bounds,
            jpeg_quality=settings.jpeg_quality,
        )
        manager = SlideManager(
            registry=registry,
            tile_service=tile_service,
            max_open_slides=settings.max_open_slides,
            openslide_cache_bytes=settings.openslide_cache_bytes,
        )
        processed_dir = settings.resolved_processed_dir
        processed_dir.mkdir(parents=True, exist_ok=True)
        tissue_service = TissueService(processed_dir)
        patch_service = PatchService(processed_dir)

        app.state.settings = settings
        app.state.registry = registry
        app.state.tile_service = tile_service
        app.state.manager = manager
        app.state.tissue_service = tissue_service
        app.state.patch_service = patch_service

        logger.info("WSI data dir: %s", data_dir)
        logger.info("WSI processed dir: %s", processed_dir)
        logger.info("OpenSlide handles pool: %d", settings.max_open_slides)
        yield
        manager.close_all()

    app = FastAPI(title="WSI Viewer API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "HEAD", "OPTIONS", "POST"],
        allow_headers=["*"],
    )
    app.include_router(slides.router, prefix="/api")
    app.include_router(tiles.router, prefix="/api")
    app.include_router(tissue.router, prefix="/api")
    app.include_router(patches.router, prefix="/api")
    register_exception_handlers(app)
    return app


app = create_app()
