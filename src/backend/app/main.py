"""FastAPI application factory and lifespan for the WSI backend."""

from __future__ import annotations

import importlib.metadata
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import analysis, assistant, auth, explainability, reports, screening, slides, tiles, tissue, patches, uploads
from app.auth_middleware import AccessMiddleware
from app.core.config import Settings, get_settings
from app.errors import register_exception_handlers
from app.services.slide_manager import SlideManager
from app.services.slide_registry import SlideRegistry
from app.services.thumbnail_service import ThumbnailService
from app.services.tile_service import TileService
from app.services.tissue_service import TissueService
from app.services.patch_service import PatchService
from app.services.analysis_service import AnalysisService
from app.services.auth_service import AuthService
from app.services.job_service import JobService
from app.services.explainability_service import ExplainabilityService
from app.services.render_cache import ExplainCaches
from app.services.screening_service import ScreeningService
from app.services.upload_service import UploadService
from wsi_ai.generation.safety_texts import load_safety_texts
from wsi_ai.workers.job_kinds import YIELD_MIN_PRIORITY
from wsi_ai.workers.job_store import JobStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # D-46: the packaged safety texts are loaded once, before any service, and a load
        # failure aborts startup (fail closed: no scope text is ever served as null, D-21).
        app.state.safety_texts = load_safety_texts("v0")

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
        app.state.thumbnail_service = ThumbnailService(manager)
        app.state.tissue_service = tissue_service
        app.state.patch_service = patch_service

        # Phase 3: AI jobs run in separate worker processes; the API only
        # validates, enqueues, and reports status.
        jobs_dir = settings.resolved_jobs_dir
        # Phase 14 (14-02 D-18): the synthetic-corpus switch reaches workers
        # only through the child process environment, never through a job spec.
        worker_env = {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"} if settings.allow_synthetic_corpus else {}
        job_service = JobService(
            JobStore(jobs_dir / "jobs.sqlite3"),
            jobs_dir / "logs",
            max_concurrent=settings.ai_max_concurrent_jobs,
            cpu_max_concurrent=settings.ai_max_concurrent_cpu_jobs,
            gpu_lock_path=settings.gpu_lock_path,
            yield_min_priority=YIELD_MIN_PRIORITY,
            worker_env=worker_env,
        )
        app.state.job_service = job_service
        app.state.analysis_service = AnalysisService(settings, registry, job_service)
        # Phase 14 (14-03 D-35/D-37): the status service is constructed
        # before AssistantService (preflight seam) and contacts nothing at
        # startup; its close runs first at shutdown.
        from wsi_ai.generation.safety_texts import check_text_sets_disjoint
        from wsi_ai.workers.assistant_store import AssistantStore

        from app.services.assistant_service import AssistantService
        from app.services.assistant_status import LLMStatusService

        assistant_store = AssistantStore(settings.assistant_db_path)
        check_text_sets_disjoint("safety_texts", "assistant_ui")
        app.state.assistant_store = assistant_store
        app.state.assistant_status = LLMStatusService(settings, job_service.store)
        app.state.assistant_service = AssistantService(
            settings, app.state.analysis_service, job_service, assistant_store,
            status=app.state.assistant_status,
        )
        # Phase 10 (D-10, D-17): explainability renders are cached in-process under WSI_EXPLAIN_CACHE_BYTES.
        app.state.explainability_service = ExplainabilityService(
            settings, app.state.analysis_service, manager, ExplainCaches.from_settings(settings)
        )
        # Phase 10 (D-10, D-23): the screening service shares the startup safety-texts object the safety-texts route serves.
        app.state.screening_service = ScreeningService(settings, app.state.analysis_service, app.state.safety_texts)
        # Phase 15 (15-03 D-56): the report service runs after AnalysisService,
        # the Phase 14 store/status and the screening projection it consumes.
        from app.services.report_service import ReportService

        app.state.report_service = ReportService(
            settings, app.state.analysis_service, job_service, assistant_store,
            screening=app.state.screening_service, status=app.state.assistant_status,
        )
        app.state.upload_service = UploadService(
            registry, manager, tissue_service, job_service, assistant_store, processed_dir,
            max_upload_bytes=settings.max_upload_bytes,
        )
        app.state.upload_service.recover()
        if settings.ai_worker_enabled:
            job_service.start()
        # Phase 14 (14-02 D-26): reconcile every queued/running assistant row
        # once, after the dispatcher (deduplicated by ins_/ans_ keys).
        app.state.assistant_service.reconcile_all()
        # Phase 14 (14-01 D-13): one-time log-only signal when the resolved
        # jobs-dir lock and the dispatcher lock path diverge (a relative
        # WSI_JOBS_DIR from another CWD would silently lose mutual exclusion).
        from wsi_ai.runtime import paths as _paths

        _configured_lock = (
            Path(settings.gpu_lock_path)
            if settings.gpu_lock_path is not None
            else settings.resolved_jobs_dir / "gpu.lock"
        ).resolve()
        try:
            _divergent = _paths.gpu_lock_path() != _configured_lock
        except Exception:
            _divergent = True  # e.g. a relative WSI_JOBS_DIR: definitely divergent
        if _divergent:
            logger.warning(
                "gpu_lock_divergent: resolved jobs-dir lock %s differs from dispatcher lock %s;"
                " use an absolute WSI_JOBS_DIR so CLIs and the backend lock the same file.",
                settings.resolved_jobs_dir / "gpu.lock",
                _configured_lock,
            )

        logger.info("WSI data dir: %s", data_dir)
        logger.info("WSI processed dir: %s", processed_dir)
        logger.info("OpenSlide handles pool: %d", settings.max_open_slides)
        logger.info("Model registry: %s", settings.resolved_models_dir)
        try:
            yield
        finally:
            app.state.assistant_status.close()
            job_service.stop()
            manager.close_all()

    # D-19: one release number - the OpenAPI version, /api/health app_version and the installed metadata agree.
    app = FastAPI(title="WSI Viewer API", version=importlib.metadata.version("wsi-backend"), lifespan=lifespan)
    auth_service = AuthService(settings.resolved_auth_db) if settings.auth_enabled else None
    app.state.auth_service = auth_service
    if auth_service is not None and not auth_service.usernames():
        logger.warning("Sign-in is on but there are no accounts yet; create one with: python -m app.auth_cli set NAME")
    app.add_middleware(AccessMiddleware, auth=auth_service)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "HEAD", "OPTIONS", "POST", "DELETE"],
        allow_headers=["*"],
    )
    app.include_router(auth.router, prefix="/api")
    app.include_router(slides.router, prefix="/api")
    app.include_router(uploads.router, prefix="/api")
    app.include_router(tiles.router, prefix="/api")
    app.include_router(tissue.router, prefix="/api")
    app.include_router(patches.router, prefix="/api")
    app.include_router(analysis.router, prefix="/api")
    app.include_router(explainability.router, prefix="/api")
    app.include_router(screening.router, prefix="/api")
    app.include_router(assistant.router, prefix="/api")
    app.include_router(reports.router, prefix="/api")
    register_exception_handlers(app)
    return app


app = create_app()
