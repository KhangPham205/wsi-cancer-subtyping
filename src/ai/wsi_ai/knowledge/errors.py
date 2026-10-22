"""Knowledge errors, the CLI exit table and the one-JSON-object stdout contract (D-06).

stdlib plus :mod:`wsi_ai.runtime`; API-safe.  Every class carries a class-level
``error_code`` (Phase 14's ``classify_error`` reads it), a ``.reason`` validated
against the class's frozen ``REASONS`` set, and a ``.detail`` diagnostic string that
never changes the class or the reason.  Messages name variables, fields or JSON
pointers, never a value.

One definition (R-46): this module is the only definer of
:class:`IndexUnavailableError`, :class:`IndexIncompatibleError` and
:class:`EmbedderUnavailableError`; Phase 12 re-exports the same class objects.

Phase 5's :class:`~wsi_ai.runtime.paths.PathConfigError` is not a
:class:`KnowledgeError`; :func:`run_cli` maps it to ``config_invalid`` /
``path_relative``, exit 2.

D-06 completions (reasons and exit codes the D-06 table leaves open):

* ``ConfigError`` reasons ``unknown_key``, ``invalid_value``, ``non_loopback_host``,
  ``gpu_lease_off_requires_cpu``, ``rag_build_extra_missing`` (exit 4) and
  ``unsafe_path``;
* ``FetchError`` reasons ``unreachable`` and ``redirect_host``, plus
  ``unexpected_content`` for bot/challenge pages (11-01 row Q4 = ``q4-unexpected``);
* ``EmbedderUnavailableError`` reasons ``unreachable``, ``timeout``, ``http_error``,
  ``bad_response`` and ``input_too_long``;
* ``IndexUnavailableError`` ``index_missing`` / ``registry_missing`` exit 4
  ("runtime unavailable"); ``index_corrupt`` exit 3 as D-06 lists it;
* :class:`~wsi_ai.runtime.gpu_lease.GpuBusyError` prints code ``gpu_busy`` and exits 4
  (11-01 row Q3 = ``q3-exit4``; Phase 5 CLIs keep exit 5, so scripts match on
  ``error_code``, never on the number).
* :class:`~wsi_ai.runtime.filelock.LockBusyError` prints code ``lock_busy`` and
  exits 4 (11-11 D-19 edge: concurrent pins serialize on ``raw_root/.lock-pin``).

Exit codes: 0 ok; 2 usage, validation or refusal; 3 integrity, build or verify
failure; 4 runtime unavailable or busy; 5 internal error.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, ClassVar, NamedTuple

from wsi_ai.runtime.filelock import LockBusyError
from wsi_ai.runtime.gpu_lease import GpuBusyError
from wsi_ai.runtime.paths import PathConfigError, resolved_paths_summary

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_INTEGRITY = 3
EXIT_UNAVAILABLE = 4
EXIT_INTERNAL = 5

#: 11-01 decision rows this module implements.
GPU_BUSY_DECISION = "q3-exit4"
BOT_PAGE_DECISION = "q4-unexpected"
GPU_BUSY_EXIT_CODE = EXIT_UNAVAILABLE if GPU_BUSY_DECISION == "q3-exit4" else EXIT_INTERNAL

INTERNAL_ERROR_CODE = "internal_error"
GPU_BUSY_CODE = "gpu_busy"
LOCK_BUSY_CODE = "lock_busy"
PATH_RELATIVE_REASON = "path_relative"


class KnowledgeError(RuntimeError):
    """Base class of every Phase 11 failure."""

    error_code: ClassVar[str] = "knowledge_error"
    REASONS: ClassVar[frozenset[str]] = frozenset()
    #: Exit code when no ``EXIT_BY_REASON`` entry matches.
    DEFAULT_EXIT: ClassVar[int] = EXIT_INTERNAL
    EXIT_BY_REASON: ClassVar[Mapping[str, int]] = {}

    def __init__(
        self, message: str = "", *, reason: str | None = None, detail: str | None = None
    ) -> None:
        if reason is not None and not self._reason_allowed(reason):
            raise ValueError(f"{type(self).__name__}: unknown reason code")
        super().__init__(message or (reason or self.error_code))
        self.reason = reason
        self.detail = detail

    @classmethod
    def _reason_allowed(cls, reason: str) -> bool:
        return reason in cls.REASONS

    @property
    def exit_code(self) -> int:
        if self.reason is not None and self.reason in self.EXIT_BY_REASON:
            return self.EXIT_BY_REASON[self.reason]
        return self.DEFAULT_EXIT


class ConfigError(KnowledgeError):
    """Invalid knowledge configuration (unknown ``WSI_KB_*`` key, bad value, unsafe path)."""

    error_code = "config_invalid"
    REASONS = frozenset(
        {
            "unknown_key",
            "invalid_value",
            "non_loopback_host",
            "gpu_lease_off_requires_cpu",
            "rag_build_extra_missing",
            "unsafe_path",
        }
    )
    DEFAULT_EXIT = EXIT_USAGE
    EXIT_BY_REASON = {"rag_build_extra_missing": EXIT_UNAVAILABLE}


class RegistryIssue(NamedTuple):
    """One validation finding: a ``code``, the ``source_id`` (or ``None``) and a pointer."""

    code: str
    source_id: str | None
    detail: str


class _IssuesError(KnowledgeError):
    """A failure that carries a tuple of :class:`RegistryIssue` (no reason code)."""

    def __init__(
        self, issues: Iterable[RegistryIssue], message: str = "", *, detail: str | None = None
    ) -> None:
        self.issues: tuple[RegistryIssue, ...] = tuple(issues)
        if not all(isinstance(issue, RegistryIssue) for issue in self.issues):
            raise TypeError(f"{type(self).__name__}: issues must be RegistryIssue tuples")
        if not message:
            shown = "; ".join(f"{i.code} at {i.detail}" for i in self.issues[:5])
            more = f" (+{len(self.issues) - 5} more)" if len(self.issues) > 5 else ""
            message = (
                f"{len(self.issues)} issue(s): {shown}{more}" if self.issues else self.error_code
            )
        super().__init__(message, detail=detail)


class RegistryError(_IssuesError):
    error_code = "registry_invalid"
    DEFAULT_EXIT = EXIT_USAGE


class FetchError(KnowledgeError):
    error_code = "fetch_failed"
    REASONS = frozenset(
        {
            "http_status",
            "timeout",
            "unreachable",
            "content_type",
            "too_large",
            "not_jats",
            "licence_missing",
            "data_not_gitignored",
            "redirect_host",
        }
        | ({"unexpected_content"} if BOT_PAGE_DECISION == "q4-unexpected" else set())
    )
    DEFAULT_EXIT = EXIT_UNAVAILABLE
    EXIT_BY_REASON = {"data_not_gitignored": EXIT_USAGE}


class RawIntegrityError(KnowledgeError):
    error_code = "raw_integrity"
    REASONS = frozenset({"raw_missing", "raw_sha_mismatch", "raw_version_conflict"})
    DEFAULT_EXIT = EXIT_INTEGRITY


class NormalizationError(KnowledgeError):
    error_code = "normalization_failed"
    REASONS = frozenset(
        {
            "unknown_heading",
            "rule_unmatched",
            "licence_mismatch",
            "parse_error",
            "empty_document",
            "unsupported_format",
        }
    )
    DEFAULT_EXIT = EXIT_INTEGRITY


class ChunkingError(KnowledgeError):
    error_code = "chunking_failed"
    DEFAULT_EXIT = EXIT_INTEGRITY


class KgValidationError(_IssuesError):
    error_code = "kg_invalid"
    DEFAULT_EXIT = EXIT_INTEGRITY


_PREFIXED_BUILD_REASON = re.compile(r"^(?:staged_verify_failed|audit_failed):[a-z0-9_]+$")


class IndexBuildError(KnowledgeError):
    """Build failure; also accepts ``staged_verify_failed:<reason>`` and ``audit_failed:<name>``."""

    error_code = "index_build_failed"
    REASONS = frozenset({"index_exists_invalid", "lock_busy"})
    DEFAULT_EXIT = EXIT_INTEGRITY
    EXIT_BY_REASON = {"index_exists_invalid": EXIT_USAGE, "lock_busy": EXIT_UNAVAILABLE}

    @classmethod
    def _reason_allowed(cls, reason: str) -> bool:
        return reason in cls.REASONS or _PREFIXED_BUILD_REASON.fullmatch(reason) is not None


class ActivationError(KnowledgeError):
    error_code = "index_activation_refused"
    REASONS = frozenset({"index_contains_fixture", "verify_failed"})
    DEFAULT_EXIT = EXIT_INTEGRITY
    EXIT_BY_REASON = {"index_contains_fixture": EXIT_USAGE}


class IndexUnavailableError(KnowledgeError):
    error_code = "index_unavailable"
    REASONS = frozenset({"index_missing", "index_corrupt", "registry_missing"})
    DEFAULT_EXIT = EXIT_UNAVAILABLE
    EXIT_BY_REASON = {"index_corrupt": EXIT_INTEGRITY}


class IndexIncompatibleError(KnowledgeError):
    """``templates_incompatible`` is reserved for Phase 12's wrapper; Phase 11 never raises it."""

    error_code = "index_incompatible"
    REASONS = frozenset(
        {
            "schema_unsupported",
            "embedder_mismatch",
            "embedder_missing",
            "alias_collision",
            "synthetic_refused",
            "templates_incompatible",
        }
    )
    DEFAULT_EXIT = EXIT_INTEGRITY
    EXIT_BY_REASON = {
        "synthetic_refused": EXIT_USAGE,
        "embedder_mismatch": EXIT_UNAVAILABLE,
        "embedder_missing": EXIT_UNAVAILABLE,
    }


class EmbedderUnavailableError(KnowledgeError):
    """The Ollama embedder (the same server as the LLM) is unreachable or failed."""

    error_code = "llm_unavailable"
    REASONS = frozenset({"unreachable", "timeout", "http_error", "bad_response", "input_too_long"})
    DEFAULT_EXIT = EXIT_UNAVAILABLE


class RetrievalUnavailableError(KnowledgeError):
    """Phase 12's retrieval CLI is absent, so ``index search`` cannot forward (D-40)."""

    error_code = "retrieval_unavailable"
    REASONS = frozenset({"retrieval_unavailable"})
    DEFAULT_EXIT = EXIT_USAGE


def exit_code_for(exc: BaseException) -> int:
    """The D-06 exit code for *exc* (5 for anything without an entry)."""
    if isinstance(exc, PathConfigError):
        return EXIT_USAGE
    if isinstance(exc, GpuBusyError):
        return GPU_BUSY_EXIT_CODE
    if isinstance(exc, LockBusyError):
        return EXIT_UNAVAILABLE
    if isinstance(exc, KnowledgeError):
        return exc.exit_code
    return EXIT_INTERNAL


def error_payload(exc: BaseException) -> dict[str, Any]:
    """``{code, reason, message}`` for the stdout JSON object."""
    if isinstance(exc, KnowledgeError):
        return {"code": exc.error_code, "reason": exc.reason, "message": str(exc)}
    if isinstance(exc, PathConfigError):
        return {"code": ConfigError.error_code, "reason": PATH_RELATIVE_REASON, "message": str(exc)}
    if isinstance(exc, GpuBusyError):
        return {"code": GPU_BUSY_CODE, "reason": exc.reason, "message": str(exc)}
    if isinstance(exc, LockBusyError):
        return {"code": LOCK_BUSY_CODE, "reason": LOCK_BUSY_CODE, "message": str(exc)}
    return {
        "code": INTERNAL_ERROR_CODE,
        "reason": None,
        "message": f"internal error ({type(exc).__name__})",
    }


def run_cli(
    command: str,
    body: Callable[[], Mapping[str, Any] | None],
    *,
    paths: Mapping[str, Path] | None = None,
) -> int:
    """Run *body* and print exactly one JSON object on stdout; return the exit code.

    The object is ``{ok, command, error: {code, reason, message} | null, paths: {...}}``
    plus the keys of the mapping *body* returns.  A ``paths`` key in that mapping is
    merged with *paths*; every path is printed absolute.  Logs go to stderr only; an
    internal error's message names only the exception type.

    When the raised exception carries a ``payload_extra`` mapping attribute (11-05:
    validation commands that raise ``RegistryError`` but must still report structured
    ``issues``/``guard_issues``/``counts``), that mapping is merged into the payload
    the same way a returned mapping is (including its ``paths`` entry).
    """
    known_paths: dict[str, Path] = dict(paths or {})
    extra: dict[str, Any] = {}
    error: dict[str, Any] | None = None
    code = EXIT_OK
    try:
        result = body()
        if result:
            extra = dict(result)
            known_paths.update(extra.pop("paths", None) or {})
    except Exception as exc:  # noqa: BLE001 - every failure becomes one JSON object
        code = exit_code_for(exc)
        error = error_payload(exc)
        payload_extra = getattr(exc, "payload_extra", None)
        if isinstance(payload_extra, Mapping):
            extra = dict(payload_extra)
            known_paths.update(extra.pop("paths", None) or {})
        if error["code"] == INTERNAL_ERROR_CODE:
            logger.error("%s: internal error", command, exc_info=True)
    payload: dict[str, Any] = {
        **extra,
        "ok": error is None,
        "command": command,
        "error": error,
        "paths": resolved_paths_summary(**known_paths),
    }
    sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return code
