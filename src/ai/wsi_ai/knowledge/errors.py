"""Knowledge errors, the CLI exit table and the one-JSON-object stdout contract (D-06).

stdlib only; API-safe.  Every class carries a class-level ``error_code`` (Phase 14's
``classify_error`` reads it), a ``.reason`` validated against the class's frozen
``REASONS`` set, and a ``.detail`` diagnostic string that never changes the class or
the reason.  Messages name variables, fields or JSON pointers, never a value.

Phase 5's :class:`~wsi_ai.runtime.paths.PathConfigError` is not a
:class:`KnowledgeError`; :func:`run_cli` maps it to ``config_invalid`` /
``path_relative``, exit 2.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, ClassVar

from wsi_ai.runtime.paths import PathConfigError, resolved_paths_summary

logger = logging.getLogger(__name__)

#: D-06 exit codes shared by the knowledge CLIs (aligned with 12 D-35).
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_INTEGRITY = 3
EXIT_UNAVAILABLE = 4
EXIT_INTERNAL = 5

INTERNAL_ERROR_CODE = "internal_error"
PATH_RELATIVE_REASON = "path_relative"


class KnowledgeError(RuntimeError):
    """Base class of every Phase 11 failure."""

    error_code: ClassVar[str] = "knowledge_error"
    REASONS: ClassVar[frozenset[str]] = frozenset()

    def __init__(self, message: str = "", *, reason: str | None = None, detail: str | None = None) -> None:
        if reason is not None and not self._reason_allowed(reason):
            raise ValueError(f"{type(self).__name__}: unknown reason code")
        super().__init__(message or (reason or self.error_code))
        self.reason = reason
        self.detail = detail

    @classmethod
    def _reason_allowed(cls, reason: str) -> bool:
        return reason in cls.REASONS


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


def exit_code_for(exc: BaseException) -> int:
    """The D-06 exit code for *exc* (5 for anything without an entry)."""
    if isinstance(exc, PathConfigError):
        return EXIT_USAGE
    if isinstance(exc, ConfigError):
        return EXIT_UNAVAILABLE if exc.reason == "rag_build_extra_missing" else EXIT_USAGE
    return EXIT_INTERNAL


def error_payload(exc: BaseException) -> dict[str, Any]:
    """``{code, reason, message}`` for the stdout JSON object."""
    if isinstance(exc, KnowledgeError):
        return {"code": exc.error_code, "reason": exc.reason, "message": str(exc)}
    if isinstance(exc, PathConfigError):
        return {"code": ConfigError.error_code, "reason": PATH_RELATIVE_REASON, "message": str(exc)}
    return {"code": INTERNAL_ERROR_CODE, "reason": None, "message": f"internal error ({type(exc).__name__})"}


def run_cli(
    command: str,
    body: Callable[[], Mapping[str, Any] | None],
    *,
    paths: Mapping[str, Path] | None = None,
) -> int:
    """Run *body* and print exactly one JSON object on stdout; return the exit code.

    The object is ``{ok, command, error: {code, reason, message} | null, paths: {...}}``
    plus the keys of the mapping *body* returns.  A ``paths`` key in that mapping is
    merged with *paths*; every path is printed absolute.  Logs go to stderr only.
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
        if code == EXIT_INTERNAL and error["code"] == INTERNAL_ERROR_CODE:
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
