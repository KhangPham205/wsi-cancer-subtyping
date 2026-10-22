"""Application configuration for the WSI backend (viewer, processing, AI analysis).

All settings come from environment variables (prefix ``WSI_``) with safe defaults,
optionally overridden by a ``.env`` file next to ``pyproject.toml``. Settings are
typed via pydantic-settings so invalid values fail loudly at startup.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed, environment-driven configuration.

    Environment variables use the ``WSI_`` prefix, e.g. ``WSI_DATA_DIR``,
    ``WSI_TILE_SIZE``, ``WSI_JPEG_QUALITY``.
    """

    model_config = SettingsConfigDict(
        env_prefix="WSI_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- slide data ---------------------------------------------------------
    # Relative paths resolve against the process CWD (normally src/backend).
    data_dir: Path = Path("../../data/raw")
    # Generated artifacts (tissue masks, patch coords) — never in data/raw.
    processed_dir: Path = Path("../../data/processed")

    # --- Deep Zoom generation (OpenSeadragon convention: 254 + 2*1 = 256) --
    tile_size: int = 254
    overlap: int = 1
    # Preserve the full level-0 coordinate system so future patch/ROI overlays
    # align with native WSI pixels without an implicit cropped-bounds offset.
    limit_bounds: bool = False

    # --- tile encoding ------------------------------------------------------
    jpeg_quality: int = 85

    # --- slide handle pool --------------------------------------------------
    max_open_slides: int = 4
    # OpenSlide decoded-tile cache (bytes). 0 disables. Only used when the
    # installed openslide-python binding exposes OpenSlideCache.
    openslide_cache_bytes: int = 134_217_728

    # --- Phase 3: AI analysis ------------------------------------------------
    # Trusted local registry of trained MIL checkpoints (<models_dir>/<model_id>/).
    models_dir: Path = Path("../../data/models/checkpoints")
    # Installed encoder weights (see `python -m wsi_ai.features.weights`).
    encoder_weights_dir: Path = Path("../../data/models/encoders")
    # SQLite job store and per-job worker logs.
    jobs_dir: Path = Path("../../data/jobs")
    # Worker defaults (per-request overrides are bounded by the API schemas).
    ai_device: str = "auto"
    ai_precision: str = "auto"
    ai_batch_size: int = 32
    ai_num_workers: int = 2
    # Concurrent AI worker processes. Keep 1 on a single GPU unless measured.
    ai_max_concurrent_jobs: int = 1
    # Start the background job dispatcher with the app.
    ai_worker_enabled: bool = True
    # Synthetic test-fixture checkpoints are refused unless enabled (tests only).
    allow_synthetic_models: bool = False
    # Phase 14 (14-01 D-14/D-18): Ollama host for unload calls (loopback only,
    # server-side; workers resolve spec -> env -> this default).
    ollama_host: str = "http://127.0.0.1:11434"
    # Phase 14 (14-01 D-13): default GPU lease wait for worker jobs (seconds).
    gpu_lease_wait_s: float = 1800.0
    # Phase 14 (14-01 D-07): concurrent cpu-lane workers (report jobs).
    ai_max_concurrent_cpu_jobs: int = 1
    # Phase 14 (14-01 D-07/D-13): override for the gpu.lock path; None keeps
    # the store DB parent gpu.lock (14-02 adds the absolute-only validator).
    gpu_lock_path: Path | None = None
    # Phase 10 (D-17): byte budget of the in-memory explainability render caches (default 64 MiB).
    explain_cache_bytes: int = 67_108_864

    # --- CORS ---------------------------------------------------------------
    # Comma-separated origins. The Vite dev server defaults are included.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # ------------------------------------------------------------------ helpers
    @property
    def resolved_data_dir(self) -> Path:
        """Absolute, normalized data directory."""
        return self.data_dir.resolve()

    @property
    def resolved_processed_dir(self) -> Path:
        """Absolute, normalized processed-data directory."""
        return self.processed_dir.resolve()

    @property
    def resolved_models_dir(self) -> Path:
        return self.models_dir.resolve()

    @property
    def resolved_encoder_weights_dir(self) -> Path:
        return self.encoder_weights_dir.resolve()

    @property
    def resolved_jobs_dir(self) -> Path:
        return self.jobs_dir.resolve()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def get_settings() -> Settings:
    """Factory used for normal startup (reads env / .env)."""
    return Settings()
