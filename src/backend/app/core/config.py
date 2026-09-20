"""Application configuration for the Phase 1 WSI viewer backend.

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
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def get_settings() -> Settings:
    """Factory used for normal startup (reads env / .env)."""
    return Settings()
