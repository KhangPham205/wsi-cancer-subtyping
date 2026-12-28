"""Worker-side error taxonomy: stable codes plus fixed public messages (D-11).

Stdlib only: importing this module must not import torch, and it defines no
index exception class — :class:`IndexUnavailableError`,
:class:`IndexIncompatibleError` and :class:`EmbedderUnavailableError` exist
once in :mod:`wsi_ai.knowledge.errors` (re-exported by Phase 12) and map
through their ``error_code`` attribute in ``classify_error`` (D-10 step 1).

:data:`KNOWN_ERROR_CODES` covers the 16 legacy worker codes, the 3
dispatcher codes, every Phase 13 generation code the pipeline can raise, and
the Phase 14 contract codes (D-11 table plus the D-34 HTTP wrappers).  A
safety refusal is outcome ``refused`` with HTTP 200, never an error.

:data:`PUBLIC_MESSAGES` holds fixed English text with no interpolation: for
torch-free kinds the worker log and the stored row carry only the code, the
exception type and traceback frames — never ``str(exc)``, the question,
evidence or LLM text.
"""

from __future__ import annotations

from typing import ClassVar

#: The 16 legacy worker codes (frozen; ``classify_error`` keeps their messages).
LEGACY_ERROR_CODES = frozenset(
    {
        "encoder_unavailable",
        "model_unavailable",
        "incompatible_model",
        "invalid_checkpoint",
        "stale_patch_manifest",
        "empty_patch_manifest",
        "invalid_patch_manifest",
        "cuda_out_of_memory",
        "device_unavailable",
        "invalid_precision",
        "feature_cache_busy",
        "feature_cache_error",
        "empty_bag",
        "slide_unreadable",
        "file_unavailable",
        "internal_error",
    }
)

#: The dispatcher codes (``job_service`` crash/launch/interrupt paths, and a cancel by the user).
DISPATCHER_ERROR_CODES = frozenset(
    {
        "cancelled",
        "interrupted",
        "worker_crashed",
        "worker_launch_failed",
    }
)

#: Every code the system can emit: legacy + dispatcher + Phase 13 actuals +
#: the Phase 14 contract codes (D-11 table, D-34 HTTP wrappers).
KNOWN_ERROR_CODES = frozenset(
    set(LEGACY_ERROR_CODES)
    | set(DISPATCHER_ERROR_CODES)
    | {
        # Phase 13 actuals (``wsi_ai.generation.errors``; subclasses share
        # the parent code, e.g. digest-mismatch -> llm_model_missing).
        "generation_error",
        "llm_unavailable",
        "llm_timeout",
        "grounding_failed",
        "synthetic_model_refused",
        "invalid_question",
        "generation_cancelled",
        "generation_config_invalid",
        # Phase 11 index codes (single definitions there, re-exported by
        # Phase 12; the worker reads their ``error_code`` attribute).
        "index_unavailable",
        "index_incompatible",
        # Phase 14 contract codes (D-11 table, D-34 HTTP wrappers).
        "llm_unsupported_version",
        "llm_model_missing",
        "llm_digest_mismatch",
        "llm_protocol_error",
        "llm_context_overflow",
        "task_unsupported",
        "config_invalid",
        "test_double_refused",
        "question_empty",
        "question_too_long",
        "inference_pipeline_stale",
        "gpu_busy",
        "path_config",
        "stale_inference",
        "report_renderer_unavailable",
        "report_font_integrity",
        "report_asset_refused",
        "report_render_failed",
        "report_snapshot_invalid",
        "unknown_job_kind",
        "identity_mismatch",
        "artifact_missing",
        "assistant_disabled",
        "conversation_limit_reached",
        "turn_in_progress",
        "insight_not_found",
        "qa_not_found",
        "conversation_not_found",
        "evidence_not_found",
    }
)

#: Fixed English public messages, no interpolation.  Torch-free kinds always
#: serve these; legacy kinds keep their historical dynamic messages.
PUBLIC_MESSAGES = {
    "encoder_unavailable": "The required encoder weights are not available.",
    "model_unavailable": "No completed prediction is available for this slide.",
    "incompatible_model": "The model checkpoint does not match this data.",
    "invalid_checkpoint": "The model checkpoint is invalid.",
    "stale_patch_manifest": "The slide file changed after the job was submitted.",
    "empty_patch_manifest": "The patch manifest contains no patches.",
    "invalid_patch_manifest": "The patch manifest is invalid.",
    "cuda_out_of_memory": "The GPU ran out of memory during processing.",
    "device_unavailable": "The requested compute device is not available.",
    "invalid_precision": "The requested numerical precision is not supported.",
    "feature_cache_busy": "The feature cache is locked by another process.",
    "feature_cache_error": "The feature cache could not be read or written.",
    "empty_bag": "There are no features to aggregate for this slide.",
    "slide_unreadable": "The slide file could not be read.",
    "file_unavailable": "A required file is missing or unreadable.",
    "internal_error": "An unexpected worker error occurred; see the worker log.",
    "interrupted": "The job was interrupted (worker process ended, e.g. backend restart). Submit it again.",
    "cancelled": "The job was cancelled.",
    "worker_crashed": "The worker process ended without reporting a result.",
    "worker_launch_failed": "The AI worker process could not be started.",
    "generation_error": "The generation failed.",
    "llm_unavailable": "The language model is currently unreachable. Please try again later.",
    "llm_unsupported_version": "The language model server is too old for this assistant. Please try again later.",
    "llm_model_missing": "The required language model is not installed. Please try again later.",
    "llm_digest_mismatch": "The installed language model does not match the approved version.",
    "llm_timeout": "The language model took too long to answer. Please try again later.",
    "llm_protocol_error": "The language model gave an unreadable answer. Please try again later.",
    "llm_context_overflow": "The available evidence is too large for the language model.",
    "generation_cancelled": "The generation was cancelled.",
    "grounding_failed": "The available evidence is not enough to answer safely.",
    "task_unsupported": "This question type is not supported for the current result.",
    "config_invalid": "The generation settings are invalid.",
    "generation_config_invalid": "The generation settings are invalid.",
    "test_double_refused": "Test doubles and fixture evidence are not allowed in this run.",
    "synthetic_model_refused": "This result is a synthetic test fixture, not a real prediction.",
    "question_empty": "The question is empty.",
    "invalid_question": "The question is empty.",
    "question_too_long": "The question is too long.",
    "index_unavailable": "The knowledge index is not available. Please try again later.",
    "index_incompatible": "The knowledge index is not compatible with this assistant.",
    "inference_pipeline_stale": "This prediction was made by an outdated pipeline; please re-run prediction.",
    "gpu_busy": "The GPU is busy. Please try again later.",
    "path_config": "Start the backend from src/backend or export an absolute WSI_JOBS_DIR.",
    "stale_inference": "The slide changed after this prediction; please re-run prediction.",
    "report_renderer_unavailable": "The PDF renderer is not available in this build.",
    "report_font_integrity": "The report fonts failed their integrity check.",
    "report_asset_refused": "The report template referenced a disallowed asset.",
    "report_render_failed": "The report PDF could not be rendered.",
    "report_snapshot_invalid": "The stored report snapshot does not match its content hash.",
    "unknown_job_kind": "The job kind is not registered.",
    "identity_mismatch": "The answer identity does not match the request.",
    "artifact_missing": "A stored answer artifact is missing; please submit the request again.",
    "assistant_disabled": "The assistant is disabled on this server.",
    "conversation_limit_reached": "This conversation has reached its turn limit.",
    "turn_in_progress": "Another turn is still running in this conversation.",
    "insight_not_found": "The requested insight was not found.",
    "qa_not_found": "The requested answer was not found.",
    "conversation_not_found": "The requested conversation was not found.",
    "evidence_not_found": "The requested evidence chunk was not found.",
}


class UnknownJobKindError(ValueError):
    """A job references a kind the registry does not know."""

    error_code: ClassVar[str] = "unknown_job_kind"


class ReportRendererUnavailableError(RuntimeError):
    """The ``report_pdf`` runner (Phase 15) or its renderer is not installed."""

    error_code: ClassVar[str] = "report_renderer_unavailable"


class ReportFontIntegrityError(RuntimeError):
    """A vendored report font failed its manifest check (Phase 15, D-49)."""

    error_code: ClassVar[str] = "report_font_integrity"


class ReportAssetRefusedError(RuntimeError):
    """The report template referenced a non-``data:`` asset (Phase 15, D-50)."""

    error_code: ClassVar[str] = "report_asset_refused"


class ReportRenderFailedError(RuntimeError):
    """The report PDF render or verification step failed (Phase 15, D-53)."""

    error_code: ClassVar[str] = "report_render_failed"


class ReportSnapshotInvalidError(RuntimeError):
    """The stored snapshot does not re-hash to its content id (Phase 15, D-53)."""

    error_code: ClassVar[str] = "report_snapshot_invalid"


class IdentityMismatchError(RuntimeError):
    """A pipeline answer id differs from the deterministic spec id."""

    error_code: ClassVar[str] = "identity_mismatch"


class InferencePipelineStaleError(RuntimeError):
    """A trained-provenance result from an outdated pipeline (R-47)."""

    error_code: ClassVar[str] = "inference_pipeline_stale"


class StaleSlideError(RuntimeError):
    """The slide file changed after the inference was computed (14-02 D-30).

    Carries the ``stale_inference`` code; the backend maps it onto Phase 10's
    ``StaleInferenceError`` HTTP 409 (XR-10: separate classes, one code).
    """

    error_code: ClassVar[str] = "stale_inference"
