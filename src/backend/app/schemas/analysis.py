"""Pydantic schemas for Phase 3 AI analysis (features, models, jobs, inference).

No schema exposes filesystem paths: slides, manifests, feature caches, models,
jobs, and inference results are addressed by opaque IDs only.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

EXTRACTION_ID_REGEX = r"^ext_[0-9a-f]{16}$"
MODEL_ID_REGEX = r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"
ENCODER_ID_REGEX = r"^[a-z0-9][a-z0-9_]{0,63}$"
_ENCODER_ID_RE = re.compile(ENCODER_ID_REGEX)

DeviceChoice = Literal["auto", "cpu", "cuda"]
PrecisionChoice = Literal["auto", "fp32", "fp16", "bf16"]


class PatchDataStatus(str, Enum):
    READY = "ready"
    STALE = "stale"  # the slide file changed after extraction
    EMPTY = "empty"  # no accepted patches


class ProcessingStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class PatchExtractionSummary(BaseModel):
    extraction_id: str
    status: PatchDataStatus
    patch_count: int
    extraction_config: dict[str, Any]
    native_level: int
    native_level_downsample: float
    footprint: dict[str, int] | None = None
    roi: dict[str, int] | None = None
    tissue_mask_id: str | None = None
    resolution: dict[str, Any] | None = None
    created_at: str | None = None


class EncoderInfo(BaseModel):
    encoder_id: str
    encoder_version: str
    display_name: str
    category: str
    pretraining_domain: str
    embedding_dim: int
    license: str
    source: str
    available: bool
    unavailable_reason: str | None = None
    # Phase 8 (D-31): library and licence fields; all optional so older clients keep working.
    library: str = "torchvision"
    license_id: str | None = None
    license_url: str | None = None
    license_requires_acceptance: bool = False
    license_accepted: bool | None = None
    weights_size_bytes: int | None = None


class HeldOutRocAuc(BaseModel):
    """The held-out ROC-AUC of an evaluated model-card/1.2 card (D-35, IN-06b): a closed five-key model.

    It types the former ``dict[str, Any]`` with the same keys, so the JSON of ``GET /api/models`` is unchanged. A value
    or interval that is not finite numbers is ``None`` (the panel shows n/a, never a guess)."""

    model_config = ConfigDict(extra="forbid")

    value: float | None = None
    ci95: list[float] | None = None
    n_patients: int | None = None
    n_institutions: int | None = None
    label: str | None = None


class ModelInfo(BaseModel):
    model_id: str
    status: Literal["available", "invalid"]
    reason: str | None = None
    model_version: str | None = None
    architecture: str | None = None
    task_id: str | None = None
    task_name: str | None = None
    class_names: list[str] = Field(default_factory=list)
    encoder_id: str | None = None
    encoder_ids: list[str] = Field(default_factory=list)
    patch_extraction: dict[str, Any] | None = None
    provenance: str | None = None
    created_at: str | None = None
    # Model-card summary (D-33): named fields from a validated card, never the raw card.
    variant: str | None = None
    honesty_level: str | None = None
    held_out_test_status: Literal["not_yet_evaluated", "evaluated"] | None = None
    cv_estimate: dict[str, Any] | None = None  # {metric, mean, ci95, label}
    # Phase 16 (D-35, UI-SPEC O1 default applied): the evaluated held-out block of a model-card/1.2 card, projected by
    # name. All three stay null for a card without an evaluated block, so an older client or card keeps working.
    held_out_roc_auc: HeldOutRocAuc | None = None
    held_out_test_access_count: int | None = None
    held_out_rerun_count: int | None = None
    calibration_method: str | None = None
    scope_statement: str | None = None
    # Phase 9 (D-23): fusion from the checkpoint summary, the deployed flag and the card's verbatim qualifiers.
    fusion: str | None = None
    deployed: bool = False
    refit_note: str | None = None  # 07-REVIEW WR-04: the refit limitation sentence of the validated card
    calibration_note: str | None = None  # 07-REVIEW WR-04: calibration.qualification of the validated card
    # Phase 20D-D4: experimental registration — visible next to the deployed model, never the deployed claim.
    experimental: bool = False
    inference_override_note: str | None = None
    # Phase 20E-01: readable model names, derived from the validated card and the checkpoint contract
    # (see analysis_service._display_fields). All optional so older backends keep working; a frontend
    # without them falls back to model_id.
    display_label: str | None = None
    variant_id: str | None = None
    mixer: str | None = None
    role: Literal["deployed", "baseline", "experimental"] | None = None


class JobInfo(BaseModel):
    job_id: str
    job_type: str
    slide_id: str
    status: ProcessingStatus
    stage: str | None = None
    progress_done: int | None = None
    progress_total: int | None = None
    message: str | None = None
    result: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    updated_at: str
    # Phase 14 (14-01 D-08): lane scheduling metadata (filled in _job_info).
    priority: int = 0
    lane: Literal["gpu", "cpu"] | None = None


class ExtractionOverrides(BaseModel):
    """Bounded per-request worker settings (defaults come from server config)."""

    device: DeviceChoice | None = None
    precision: PrecisionChoice | None = None
    batch_size: int | None = Field(default=None, ge=1, le=256)
    num_workers: int | None = Field(default=None, ge=0, le=8)


class FeatureExtractionRequest(ExtractionOverrides):
    extraction_id: str = Field(pattern=EXTRACTION_ID_REGEX)
    # ``encoder_id`` is the legacy single-encoder alias of ``encoder_ids[0]`` (D-29).
    encoder_id: str = "resnet50_trunc_imagenet"
    encoder_ids: list[str] | None = Field(default=None, min_length=1, max_length=4)

    @model_validator(mode="after")
    def _check_encoder_ids(self) -> "FeatureExtractionRequest":
        if self.encoder_ids is None:
            return self
        if "encoder_id" in self.model_fields_set:
            raise ValueError("set either encoder_id or encoder_ids, not both")
        if len(set(self.encoder_ids)) != len(self.encoder_ids):
            raise ValueError("encoder_ids must be unique")
        for item in self.encoder_ids:
            if not _ENCODER_ID_RE.fullmatch(item):
                raise ValueError(f"encoder_ids items must match {ENCODER_ID_REGEX}")
        return self


class FeatureCacheInfo(BaseModel):
    feature_id: str
    extraction_id: str
    patch_count: int
    embedding_dim: int
    encoder_id: str
    encoder_version: str
    encoder_category: str | None = None
    runtime: dict[str, Any] | None = None
    created_at: str | None = None


class FeatureStatusResponse(BaseModel):
    feature_id: str
    slide_id: str
    extraction_id: str
    encoder_id: str
    status: ProcessingStatus
    cache: FeatureCacheInfo | None = None
    job: JobInfo | None = None
    # Multi-encoder view in request order (D-31); part 0 stays in feature_id/encoder_id/cache.
    feature_ids: list[str] = Field(default_factory=list)
    encoder_ids: list[str] = Field(default_factory=list)
    caches: list[FeatureCacheInfo] = Field(default_factory=list)


class AnalyzeRequest(BaseModel):
    """One-click analysis; without ``model_id`` the deployed model is used."""

    model_id: str | None = Field(default=None, pattern=MODEL_ID_REGEX)


class PredictionRequest(ExtractionOverrides):
    extraction_id: str = Field(pattern=EXTRACTION_ID_REGEX)
    model_id: str = Field(pattern=MODEL_ID_REGEX)


class InferenceResult(BaseModel):
    inference_id: str
    status: Literal["completed"]
    slide_id: str
    slide_version: str
    extraction_id: str
    task_id: str | None
    task_name: str | None
    model_id: str
    model_version: str
    model_architecture: str
    model_provenance: str
    encoder_id: str
    encoder_version: str
    encoder_category: str | None = None
    feature_cache_id: str
    feature_cache_hit: bool
    class_names: list[str]
    predicted_class: str
    predicted_index: int
    class_probabilities: dict[str, float]
    # Temperature-calibrated probabilities (R-30). Calibrated-ness is decided only by model_confidence().
    calibration: dict[str, Any] | None = None
    calibrated_class_probabilities: dict[str, float] | None = None
    # Display strings from format_confidence_percent (D-37); the numbers stay the contract.
    class_probabilities_display: dict[str, str] | None = None
    calibrated_class_probabilities_display: dict[str, str] | None = None
    patch_count: int
    attention_available: bool
    # Result schema 1.1 (D-23): one entry per contract part, in contract order. All optional so a stored 1.0.0
    # result still validates. No calibrated-ness field is added here (R-30: model_confidence decides that).
    encoder_ids: list[str] = Field(default_factory=list)
    feature_cache_ids: list[str] = Field(default_factory=list)
    feature_cache_hits: list[bool] = Field(default_factory=list)
    bag_feature_key: str | None = None
    model_fusion: str | None = None
    class_logits: dict[str, float] | None = None
    has_class_contribution: bool = False
    class_contribution_residual_max: float | None = None
    attention_schema_version: str | None = None
    device: dict[str, Any]
    runtime: dict[str, Any]
    pipeline_version: str
    disclaimer: str
    created_at: str


class InferenceStatusResponse(BaseModel):
    inference_id: str
    slide_id: str
    model_id: str
    feature_id: str
    # Ordered per-part feature ids (D-23); ``feature_id`` stays the part-0 mirror for 1.0 clients.
    feature_ids: list[str] = Field(default_factory=list)
    status: ProcessingStatus
    result: InferenceResult | None = None
    job: JobInfo | None = None


class AnalysisStatusResponse(BaseModel):
    """Everything the AI Analysis panel needs for one slide, in one request."""

    slide_id: str
    patch_extractions: list[PatchExtractionSummary]
    feature_caches: list[FeatureCacheInfo]
    encoders: list[EncoderInfo]
    models: list[ModelInfo]
    active_jobs: list[JobInfo]
    recent_jobs: list[JobInfo]
    inference_results: list[InferenceResult]
    model_unavailable_message: str
