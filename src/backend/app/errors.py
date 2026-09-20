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


class TileOutOfBoundsError(WsiError):
    code = "tile_out_of_bounds"
    status_code = 404


class InvalidTileCoordinateError(WsiError):
    code = "invalid_tile_coordinate"
    status_code = 404


class TissueMaskNotFoundError(WsiError):
    code = "tissue_mask_not_found"
    status_code = 404


class InvalidProcessingConfigError(WsiError):
    code = "invalid_processing_config"
    status_code = 422


class PatchNotFoundError(WsiError):
    code = "patch_not_found"
    status_code = 404


class ExtractionConfigError(WsiError):
    code = "extraction_config_error"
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
