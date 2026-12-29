"""Pydantic response schemas for the Phase 1 WSI API.

Coordinate conventions
-----------------------
All spatial dimensions exposed here are **native level-0 WSI pixels**:
origin top-left, x increasing right, y increasing downward. Native pyramid
levels are ordered from level 0 (full resolution) to the coarsest level,
matching OpenSlide's ``level_dimensions`` / ``level_downsamples`` ordering.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class SlideStatus(str, Enum):
    READY = "ready"
    MISSING = "missing"
    UNSUPPORTED = "unsupported"
    ERROR = "error"


class HealthResponse(BaseModel):
    status: str = "ok"
    openslide_version: str | None = None
    slides_count: int
    # Installed backend package version ("unknown" when the metadata is absent);
    # data_dir_ok is a state flag only: the health body never carries a path
    # (HYG-03 / 04 D-15, 18 D-12).
    app_version: str
    data_dir_ok: bool


class SlideSummary(BaseModel):
    slide_id: str
    display_name: str
    file_size_bytes: int
    status: SlideStatus
    # Phase 20E-01 U5: "development" when the slide file sits under the TCGA cohort tree and its
    # slide_id is in the development selection manifest. None otherwise (and always None when the
    # manifest is missing). The API never emits the manifest's GDC ids or file names.
    cohort_partition: Literal["development"] | None = None
    # Phase 22: where the slide stands in the analysis. None when it could not be determined.
    # "ready" means a result exists for the current slide file; the predicted class is deliberately not
    # listed here, because it would appear without its scope statement.
    analysis_state: Literal["not_analysed", "running", "ready"] | None = None
    # Model whose result to open when "ready": the deployed model if it has one, else the newest result.
    result_model_id: str | None = None
    # Phase 23: True only for a slide uploaded from the browser.
    can_delete: bool = False


class UploadCheckRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=1000)
    size_bytes: int


class UploadCheckResponse(BaseModel):
    stored_name: str


class SlideMetadata(BaseModel):
    slide_id: str
    display_name: str
    # Full-resolution (level 0) dimensions in pixels.
    width: int
    height: int
    # Number of native OpenSlide pyramid levels.
    level_count: int
    # [(w0, h0), (w1, h1), ...] from level 0 (full res) to coarsest.
    level_dimensions: list[list[int]]
    # Downsample factor per native level (1.0 at level 0).
    level_downsamples: list[float]
    # Microns-per-pixel. null when the slide has no valid MPP metadata.
    mpp_x: float | None = None
    mpp_y: float | None = None
    # Scanner objective power. null when unavailable — do NOT infer from zoom.
    objective_power: float | None = None
    vendor: str | None = None
    file_size_bytes: int
    dzi_url: str
    # Same meaning as SlideSummary.cohort_partition: a result on such a slide is not a test of the model.
    cohort_partition: Literal["development"] | None = None


class ErrorDetail(BaseModel):
    code: str
    detail: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class TileInfo(BaseModel):
    """Debug info returned in X-Tile-Info header (JSON). Not part of the body."""

    slide_id: str
    level: int
    column: int
    row: int
    slide_version: str
    tile_size: int
    overlap: int
