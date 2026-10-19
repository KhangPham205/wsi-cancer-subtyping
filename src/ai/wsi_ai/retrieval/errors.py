"""Retrieval errors: six retrieval-specific classes plus Phase 11's index trio (D-08).

The trio is re-exported, never redefined: the names below are the same class
objects as :mod:`wsi_ai.knowledge.errors`, with Phase 11's ``error_code``
values and reason codes.  They subclass Phase 11's ``KnowledgeError``, not
:exc:`RetrievalError`, so callers catch them by class or map them by
``error_code`` / ``.reason``.  :mod:`wsi_ai.knowledge.errors` is stdlib-only,
so importing this module loads no Qdrant, numpy or httpx.

``insufficient_evidence`` is a pack status, never an error.
"""

from __future__ import annotations

from wsi_ai.knowledge.errors import (
    EmbedderUnavailableError,
    IndexIncompatibleError,
    IndexUnavailableError,
)

__all__ = [
    "RetrievalError",
    "ConfigError",
    "TaskUnsupportedError",
    "BackedFactsInvariantError",
    "QueryFormulationError",
    "RequestValidationError",
    "IndexUnavailableError",
    "IndexIncompatibleError",
    "EmbedderUnavailableError",
]


class RetrievalError(RuntimeError):
    """Base class of the retrieval-specific failures.

    Like Phase 11's :class:`~wsi_ai.knowledge.errors.KnowledgeError`, every
    failure carries an optional ``.reason`` code and a ``.detail`` diagnostic
    string that never change the class; Phase 14 maps failures by
    ``error_code`` and ``.reason`` (D-08).
    """

    error_code = "internal_error"

    def __init__(
        self, message: str = "", *, reason: str | None = None, detail: str | None = None
    ) -> None:
        super().__init__(message or (reason or self.error_code))
        self.reason = reason
        self.detail = detail


class ConfigError(RetrievalError):
    """Invalid retrieval configuration (unknown ``WSI_RAG_*`` key, bad value)."""

    error_code = "config_invalid"


class TaskUnsupportedError(RetrievalError):
    """The task id or label has no KG mapping (``kg_label_unmapped``)."""

    error_code = "task_unsupported"


class BackedFactsInvariantError(RetrievalError):
    """A pack fact is not backed by a selected item (D-29; 14 D-10)."""

    error_code = "grounding_failed"


class QueryFormulationError(RetrievalError):
    """A forbidden term or a bad placeholder in query formulation."""

    error_code = "internal_error"


class RequestValidationError(ValueError):
    """An invalid intent/question combination (D-11, D-14)."""

    error_code = "invalid_request"

    def __init__(
        self, message: str = "", *, reason: str | None = None, detail: str | None = None
    ) -> None:
        super().__init__(message or (reason or self.error_code))
        self.reason = reason
        self.detail = detail
