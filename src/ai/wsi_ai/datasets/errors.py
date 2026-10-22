"""Shared error codes and CLI exit-code table for the Phase 6 dataset tooling (D-53, D-54, R-41).

Stdlib plus :class:`wsi_ai.runtime.paths.PathConfigError` only, so every module and CLI in
``wsi_ai.datasets`` can import it without pulling in networking or numeric dependencies.

Exit codes follow the shared table that R-41 applies to every CLI of Phases 5-9 and 16:
``0`` ok, ``1`` partial or transient failure, ``2`` usage/config/preflight, ``3`` integrity.
``4``-``8`` keep their shared meanings elsewhere (test access refused, ``gpu_busy``, missing
features, invalid model card, shortcut review) and are never produced here.

Library messages must not contain barcodes, GDC UUIDs or slide file names (D-57); callers
describe *what* failed with counts, ``patient_key`` or role labels instead.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable

from wsi_ai.runtime.paths import PathConfigError

#: Exit code 1: the run is partial or the GDC/network was unavailable; rerunning resumes.
_EXIT_PARTIAL = (
    "E_GDC_UNAVAILABLE",
    "E_NETWORK",
    "E_RANGE_UNSUPPORTED",
    "E_MD5_MISMATCH",
)
#: Exit code 2: usage, configuration or preflight problem (nothing was attempted).
_EXIT_USAGE = (
    "E_SYNTHETIC_GUARD",
    "E_NONCANONICAL_LAYOUT",
    "E_RELEASE_MISMATCH",
    "E_DISK_SPACE",
    "E_NOT_REPLACEABLE",
    "E_UNSAFE_NAME",
    "E_HEADERS_MISSING",
    "E_UNKNOWN_ANNOTATION_CATEGORY",
    "E_SITE_SLUG_COLLISION",
    "E_FRAME_TOO_SMALL",
    "E_TEST_UNREACHABLE",
)
#: Exit code 3: an integrity check failed.
_EXIT_INTEGRITY = (
    "E_METADATA_TAMPERED",
    "E_METADATA_INCONSISTENT",
    "E_METADATA_DRIFT",
    "E_GDC_PAGINATION",
    "E_INVARIANT",
    "E_UNSAFE_PATH",
    "E_NOT_REPRODUCIBLE",
)

EXIT_CODES: dict[str, int] = {
    **{code: 1 for code in _EXIT_PARTIAL},
    **{code: 2 for code in _EXIT_USAGE},
    **{code: 3 for code in _EXIT_INTEGRITY},
}

#: The 22 codes of D-53.
ERROR_CODES: frozenset[str] = frozenset(EXIT_CODES)

#: Exit codes owned by other phases' CLIs; no Phase 6 error may map to them.
NEVER_USED_EXIT_CODES = (4, 5, 6, 7, 8)


class DatasetError(Exception):
    """Base class: an error with a stable ``.code`` from :data:`ERROR_CODES` and a safe message."""

    default_code: str | None = None

    def __init__(self, code: str | None = None, message: str = "") -> None:
        resolved = code if code is not None else self.default_code
        if resolved not in ERROR_CODES:
            raise ValueError(f"unknown dataset error code: {resolved!r}")
        self.code: str = resolved
        self.message: str = message
        super().__init__(f"{resolved}: {message}" if message else resolved)


class GdcError(DatasetError):
    """GDC API failure (unavailable, pagination, release or metadata problems)."""


class SelectionError(DatasetError):
    """Cohort selection could not be built or reproduced."""


class SelectionInvariantError(SelectionError):
    """A selection invariant was violated (default code ``E_INVARIANT``)."""

    default_code = "E_INVARIANT"


class DownloadError(DatasetError):
    """Slide download failure (network, range, MD5, disk space)."""


class QcError(DatasetError):
    """Slide QC failure (headers, frame size, unsafe name)."""


class UnsafePathError(DatasetError):
    """A path or file name escapes the canonical layout (fixed code ``E_UNSAFE_PATH``)."""

    default_code = "E_UNSAFE_PATH"

    def __init__(self, message: str = "") -> None:
        super().__init__("E_UNSAFE_PATH", message)


def exit_code_for(exc: BaseException) -> int:
    """The CLI exit code for *exc*: its D-54 number, or 2 for a :class:`PathConfigError`."""
    if isinstance(exc, DatasetError):
        return EXIT_CODES[exc.code]
    if isinstance(exc, PathConfigError):
        return 2
    raise TypeError(f"no exit code defined for {type(exc).__name__}")


def error_payload(exc: BaseException) -> dict[str, str]:
    """``{"error": code or class name, "message": text}`` -- the one JSON object printed on stderr."""
    if isinstance(exc, DatasetError):
        return {"error": exc.code, "message": exc.message}
    return {"error": type(exc).__name__, "message": str(exc)}


def cli_guard(body: Callable[[], int]) -> int:
    """Run *body* (a CLI ``main`` core) and map dataset/path errors to exit codes.

    On :class:`DatasetError` or :class:`PathConfigError` one JSON object is printed to stderr
    and the D-54 exit code is returned; any other exception propagates unchanged.
    """
    try:
        return body()
    except (DatasetError, PathConfigError) as exc:
        print(json.dumps(error_payload(exc)), file=sys.stderr)
        return exit_code_for(exc)
