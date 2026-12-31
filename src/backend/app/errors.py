"""Domain exceptions and FastAPI exception handlers.

Handlers return a structured ``ErrorResponse`` and never leak absolute
filesystem paths or stack traces in production-facing responses.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.schemas.slides import ErrorResponse, ErrorDetail

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Domain exceptions
# --------------------------------------------------------------------------- #
class WsiError(Exception):
    """Base. ``code`` is a stable machine-readable error code."""

    code: str = "wsi_error"
    status_code: int = 500

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class SlideNotFoundError(WsiError):
    code = "slide_not_found"
    status_code = 404


class SlideUnsupportedError(WsiError):
    code = "slide_unsupported"
    status_code = 422


class SlideCorruptedError(WsiError):
    code = "slide_corrupted"
    status_code = 500


# Phase 23: sign-in. The middleware answers not_signed_in and cross_site_request itself, before any route runs.
class InvalidCredentialsError(WsiError):
    code = "invalid_credentials"
    status_code = 401


class TooManyAttemptsError(WsiError):
    code = "too_many_attempts"
    status_code = 429


# Phase 23: slides added and removed from the browser.
class InvalidUploadNameError(WsiError):
    code = "invalid_upload_name"
    status_code = 422


class UploadIncompleteError(WsiError):
    code = "upload_incomplete"
    status_code = 400


class UploadTooLargeError(WsiError):
    code = "upload_too_large"
    status_code = 413


class InsufficientStorageError(WsiError):
    code = "insufficient_storage"
    status_code = 507


class SlideExistsError(WsiError):
    code = "slide_exists"
    status_code = 409


class SlideNotDeletableError(WsiError):
    code = "slide_not_deletable"
    status_code = 403


class SlideBusyError(WsiError):
    code = "slide_busy"
    status_code = 409


class TileOutOfBoundsError(WsiError):
    code = "tile_out_of_bounds"
    status_code = 404


class InvalidTileCoordinateError(WsiError):
    code = "invalid_tile_coordinate"
    status_code = 404


class TissueMaskNotFoundError(WsiError):
    code = "tissue_mask_not_found"
    status_code = 404


class ThumbnailUnavailableError(WsiError):
    code = "thumbnail_unavailable"
    status_code = 422


class InvalidProcessingConfigError(WsiError):
    code = "invalid_processing_config"
    status_code = 422


class PatchNotFoundError(WsiError):
    code = "patch_not_found"
    status_code = 404


class ExtractionConfigError(WsiError):
    code = "extraction_config_error"
    status_code = 422


class PatchCountLimitExceededError(WsiError):
    code = "patch_count_limit_exceeded"
    status_code = 422


class PatchManifestNotFoundError(WsiError):
    code = "patch_manifest_not_found"
    status_code = 404


class InvalidPatchManifestError(WsiError):
    code = "invalid_patch_manifest"
    status_code = 422


class StalePatchManifestError(WsiError):
    code = "stale_patch_manifest"
    status_code = 409


class EmptyPatchManifestError(WsiError):
    code = "empty_patch_manifest"
    status_code = 409


class UnknownEncoderError(WsiError):
    code = "unknown_encoder"
    status_code = 422


class EncoderUnavailableError(WsiError):
    code = "encoder_unavailable"
    status_code = 409


class ModelUnavailableError(WsiError):
    code = "model_unavailable"
    status_code = 404


class IncompatibleModelError(WsiError):
    code = "incompatible_model"
    status_code = 422


class FeatureNotFoundError(WsiError):
    code = "feature_not_found"
    status_code = 404


class InferenceNotFoundError(WsiError):
    code = "inference_not_found"
    status_code = 404


class JobNotFoundError(WsiError):
    code = "job_not_found"
    status_code = 404


class JobNotCancellableError(WsiError):
    code = "job_not_cancellable"
    status_code = 409


# Phase 14 (14-02 D-34): assistant errors. The body stays {error:{code, detail}}.
# 503 means an assistant dependency is not ready; 409 means a request-state
# conflict. The Index*/InferencePipelineStale* names carry an HttpError suffix
# to stay distinct from Phase 11's index exception classes and from
# wsi_ai.workers.errors.InferencePipelineStaleError (XR-10: separate classes,
# one code string). stale_inference (409) comes from Phase 10.
class LlmUnavailableError(WsiError):
    code = "llm_unavailable"
    status_code = 503


class LlmUnsupportedVersionError(WsiError):
    code = "llm_unsupported_version"
    status_code = 503


class LlmModelMissingError(WsiError):
    code = "llm_model_missing"
    status_code = 503


class LlmDigestMismatchError(WsiError):
    code = "llm_digest_mismatch"
    status_code = 503


class IndexUnavailableHttpError(WsiError):
    code = "index_unavailable"
    status_code = 503


class IndexIncompatibleHttpError(WsiError):
    code = "index_incompatible"
    status_code = 503


class AssistantDisabledError(WsiError):
    code = "assistant_disabled"
    status_code = 503


class SyntheticModelRefusedError(WsiError):
    code = "synthetic_model_refused"
    status_code = 409


class ConversationLimitError(WsiError):
    code = "conversation_limit_reached"
    status_code = 409


class TurnInProgressError(WsiError):
    code = "turn_in_progress"
    status_code = 409


class InferencePipelineStaleHttpError(WsiError):
    code = "inference_pipeline_stale"
    status_code = 409


class QuestionTooLongError(WsiError):
    code = "question_too_long"
    status_code = 422


class QuestionEmptyError(WsiError):
    code = "question_empty"
    status_code = 422


class InsightNotFoundError(WsiError):
    code = "insight_not_found"
    status_code = 404


class QaTurnNotFoundError(WsiError):
    code = "qa_not_found"
    status_code = 404


class ConversationNotFoundError(WsiError):
    code = "conversation_not_found"
    status_code = 404


class EvidenceNotFoundError(WsiError):
    code = "evidence_not_found"
    status_code = 404


# Phase 10 (D-09): explainability and screening-output errors. Details carry ids and reasons only, never paths.
class StaleInferenceError(WsiError):
    code = "stale_inference"
    status_code = 409


class HeatmapUnavailableError(WsiError):
    """The attention heatmap cannot be built; ``detail`` is the ``HeatmapError`` reason."""

    code = "heatmap_unavailable"
    status_code = 409


class InvalidHeatmapParamsError(WsiError):
    code = "invalid_heatmap_params"
    status_code = 422


class ModelCardNotFoundError(WsiError):
    code = "model_card_not_found"
    status_code = 404


class InvalidModelCardError(WsiError):
    code = "model_card_invalid"
    status_code = 409


# Phase 15 (15-03 D-58): report errors. The body stays {error:{code, detail}}.
# Pipeline, synthetic, stale and inference/model errors are reused from
# Phases 10/14; only genuinely new states get classes here.
class ReportNotFoundError(WsiError):
    code = "report_not_found"
    status_code = 404


class ReportNotReadyError(WsiError):
    code = "report_not_ready"
    status_code = 409


class ReportBusyError(WsiError):
    code = "report_busy"
    status_code = 409


class InvalidReportSelectionError(WsiError):
    code = "invalid_report_selection"
    status_code = 422


# --------------------------------------------------------------------------- #
# Handlers
# --------------------------------------------------------------------------- #
def _json(code: str, detail: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=ErrorResponse(error=ErrorDetail(code=code, detail=detail)).model_dump(),
    )


async def wsi_error_handler(_: Request, exc: WsiError) -> JSONResponse:
    return _json(exc.code, exc.detail, exc.status_code)


async def unhandled_handler(_: Request, exc: Exception) -> JSONResponse:
    # Log the real exception server-side; return a generic message to the client.
    logger.exception("Unhandled error: %s", exc)
    return _json("internal_error", "An internal error occurred.", 500)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(WsiError, wsi_error_handler)
    # Catch-all for anything else (e.g. OpenSlide raising a non-domain error).
    app.add_exception_handler(Exception, unhandled_handler)
