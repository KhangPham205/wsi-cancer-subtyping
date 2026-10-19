"""Generation failure taxonomy with the D-60 exit table (D-07, D-60).

Every class carries ``error_code`` and ``public_message`` class attributes.  The
public messages are fixed English strings: they never echo the question,
evidence, or LLM text.  Phase 14 ``classify_error`` reads :func:`error_code_for`
(or ``error_code``) before any torch-backed lookup.

D-60 exits: 0 ok, 2 usage (including :class:`PathConfigError`), 3 LLM not ready,
4 refused (including ``inference_pipeline_stale``), 5 internal.  GPU lease-busy
contention (``gpu_busy``) maps to exit 3 as *transient* contention (adopted
RESEARCH OQ-6 default): scripts must match on ``error_code`` strings, never on
the number.

stdlib plus ``wsi_ai.runtime.paths`` only; importing this module must not import
torch.  Shape mirrors ``wsi_ai/knowledge/errors.py``.
"""

from __future__ import annotations

from typing import Any, ClassVar

from wsi_ai.runtime.paths import PathConfigError

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_NOT_READY = 3
EXIT_REFUSED = 4
EXIT_INTERNAL = 5

#: GPU lease contention is transient: retry later, so it exits 3, not 5 (D-60).
GPU_BUSY_REASON = "gpu_busy"
GPU_BUSY_EXIT_CODE = EXIT_NOT_READY

#: A trained-provenance ``--result`` whose ``pipeline_version`` differs from the
#: current ``INFERENCE_PIPELINE_VERSION`` is refused with this reason (D-60, D-61).
INFERENCE_PIPELINE_STALE = "inference_pipeline_stale"


class GenerationError(RuntimeError):
    """Base class of every Phase 13 generation failure."""

    error_code: ClassVar[str] = "generation_error"
    public_message: ClassVar[str] = "The assistant could not generate an answer."
    #: Exit code when no reason override applies.
    DEFAULT_EXIT: ClassVar[int] = EXIT_INTERNAL
    #: Never collected as a pytest test class (the ``Test*`` subclass names).
    __test__: ClassVar[bool] = False

    def __init__(self, message: str = "", *, reason: str | None = None) -> None:
        super().__init__(message or self.public_message)
        self.reason = reason


class LLMUnavailableError(GenerationError):
    """The Ollama server is unreachable."""

    error_code = "llm_unavailable"
    public_message = "The language model is currently unreachable. Please try again later."
    DEFAULT_EXIT = EXIT_NOT_READY


class LLMUnsupportedVersionError(LLMUnavailableError):
    """The server version is below the pinned floor."""

    public_message = "The language model server is too old for this assistant. Please try again later."


class LLMProtocolError(LLMUnavailableError):
    """The server answered with an error line, malformed NDJSON, or HTTP 5xx."""

    public_message = "The language model gave an unreadable answer. Please try again later."


class LLMModelMissingError(GenerationError):
    """The pinned model tag is not installed on the server."""

    error_code = "llm_model_missing"
    public_message = "The required language model is not installed. Please try again later."
    DEFAULT_EXIT = EXIT_NOT_READY


class LLMDigestMismatchError(LLMModelMissingError):
    """The installed tag's digest differs from the pinned digest."""

    public_message = "The installed language model does not match the approved version."


class LLMTimeoutError(GenerationError):
    """A first-chunk, idle, or total deadline was breached."""

    error_code = "llm_timeout"
    public_message = "The language model took too long to answer. Please try again later."
    DEFAULT_EXIT = EXIT_NOT_READY

    def __init__(
        self, message: str = "", *, phase: str = "total", reason: str | None = None
    ) -> None:
        if phase not in ("first_chunk", "idle", "total"):
            raise ValueError(f"LLMTimeoutError: unknown phase {phase!r}")
        super().__init__(message, reason=reason)
        self.phase = phase


class GroundingError(GenerationError):
    """The grounded input could not be built or grounded."""

    error_code = "grounding_failed"
    public_message = "The available evidence is not enough to answer safely."
    DEFAULT_EXIT = EXIT_REFUSED


class LLMContextOverflowError(GroundingError):
    """The grounded input plus reservations exceed the model context."""

    public_message = "The available evidence is too large for the language model."


class UnsupportedTaskError(GroundingError):
    """The predicted label or task has no prompt support."""

    public_message = "This question type is not supported for the current result."


class SyntheticModelRefusedError(GenerationError):
    """A synthetic-provenance result was offered without ``allow_synthetic``."""

    error_code = "synthetic_model_refused"
    public_message = "This result is a synthetic test fixture, not a real prediction."
    DEFAULT_EXIT = EXIT_REFUSED


class TestDoubleRefusedError(SyntheticModelRefusedError):
    """A FakeProvider, FixtureRetriever, or fixture evidence was offered without its gate."""

    public_message = "Test doubles and fixture evidence are not allowed in this run."


class ModelUnavailableError(GenerationError):
    """The inference result is missing, incomplete, or has unknown provenance."""

    error_code = "model_unavailable"
    public_message = "No completed prediction is available for this slide."
    DEFAULT_EXIT = EXIT_NOT_READY


class InvalidQuestionError(GenerationError):
    """The question is empty after sanitising (= Phase 14 D-28 422)."""

    error_code = "invalid_question"
    public_message = "The question is empty."
    DEFAULT_EXIT = EXIT_USAGE


class GenerationCancelledError(GenerationError):
    """The run was cancelled (new; Phase 14 registers)."""

    error_code = "generation_cancelled"
    public_message = "The generation was cancelled."
    DEFAULT_EXIT = EXIT_REFUSED


class GenerationConfigError(GenerationError):
    """Invalid generation configuration (new; Phase 14 registers)."""

    error_code = "generation_config_invalid"
    public_message = "The generation settings are invalid."
    DEFAULT_EXIT = EXIT_USAGE


def error_code_for(exc: BaseException) -> tuple[str, str] | None:
    """The ``(error_code, public_message)`` pair for *exc*, or ``None`` for foreign exceptions.

    Phase 5's :class:`~wsi_ai.runtime.gpu_lease.GpuBusyError` maps to
    ``gpu_busy`` (imported lazily, D-02) so lease contention is
    script-matchable exactly like the generation errors (D-60).
    """
    if isinstance(exc, GenerationError):
        return (exc.error_code, exc.public_message)
    from wsi_ai.runtime.gpu_lease import GpuBusyError  # noqa: PLC0415 - lazy per D-02

    if isinstance(exc, GpuBusyError):
        return (exc.error_code, str(exc) or "The GPU is busy. Please try again later.")
    return None


def exit_code_for(exc: BaseException) -> int:
    """The D-60 exit code for *exc* (5 for anything without an entry).

    Scripts must match on ``error_code`` strings, never on the number.
    """
    if isinstance(exc, PathConfigError):
        return EXIT_USAGE
    if isinstance(exc, GenerationError):
        if exc.reason == INFERENCE_PIPELINE_STALE:
            return EXIT_REFUSED
        if exc.reason == GPU_BUSY_REASON:
            return GPU_BUSY_EXIT_CODE
        return exc.DEFAULT_EXIT
    from wsi_ai.runtime.gpu_lease import GpuBusyError  # noqa: PLC0415 - lazy per D-02

    if isinstance(exc, GpuBusyError):
        return GPU_BUSY_EXIT_CODE
    return EXIT_INTERNAL


def error_payload(exc: BaseException) -> dict[str, Any]:
    """``{code, reason, message}`` for the stdout JSON object (mirrors knowledge errors)."""
    pair = error_code_for(exc)
    if isinstance(exc, GenerationError):
        assert pair is not None
        return {"code": pair[0], "reason": exc.reason, "message": str(exc)}
    from wsi_ai.runtime.gpu_lease import GpuBusyError  # noqa: PLC0415 - lazy per D-02

    if isinstance(exc, GpuBusyError):
        assert pair is not None
        return {"code": pair[0], "reason": exc.reason, "message": str(exc)}
    if isinstance(exc, PathConfigError):
        return {"code": GenerationConfigError.error_code, "reason": "path_relative", "message": str(exc)}
    return {
        "code": "internal_error",
        "reason": None,
        "message": f"internal error ({type(exc).__name__})",
    }
