"""Deep Zoom Image (DZI) and tile endpoints, OpenSeadragon-compatible.

URL convention
--------------
DZI:        /api/slides/{slide_id}/slide.dzi
Tile:      /api/slides/{slide_id}/slide_files/{level}/{column}_{row}.jpeg

OpenSeadragon derives tile URLs from the DZI URL by stripping ``.dzi`` and
appending ``_files/{level}/{col}_{row}.{format}``, so these two routes satisfy
OSD's default DZI client without any custom ``tileSources`` rewriting.
"""

from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, Header, Request, Response

from app.api.deps import get_manager, get_tile_service
from app.errors import InvalidTileCoordinateError
from app.services.slide_manager import SlideManager
from app.services.slide_registry import FileVersion
from app.services.tile_service import TileService

router = APIRouter(tags=["tiles"])

_CACHE_CONTROL = "public, max-age=300, must-revalidate"


@router.get("/slides/{slide_id}/slide.dzi")
def get_dzi(
    slide_id: str,
    request: Request,
    manager: SlideManager = Depends(get_manager),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
) -> Response:
    xml, version = manager.get_dzi(slide_id)
    etag = _etag("dzi", version)
    if if_none_match and if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": _CACHE_CONTROL})
    return Response(
        content=xml,
        media_type="application/xml",
        headers={"ETag": etag, "Cache-Control": _CACHE_CONTROL, "X-Slide-Version": str(version)},
    )


@router.get("/slides/{slide_id}/slide_files/{level}/{tile}.jpeg")
def get_tile(
    slide_id: str,
    level: str,
    tile: str,
    request: Request,
    manager: SlideManager = Depends(get_manager),
    tile_service: TileService = Depends(get_tile_service),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
) -> Response:
    level_int = _parse_int(level, "level")
    column, row = _parse_tile(tile)
    data, version = manager.get_tile(slide_id, level_int, column, row)
    etag = _etag("tile", version, level_int, column, row, tile_service)
    if if_none_match and if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": _CACHE_CONTROL})
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={
            "ETag": etag,
            "Cache-Control": _CACHE_CONTROL,
            "X-Slide-Version": str(version),
        },
    )


# --------------------------------------------------------------- helpers
def _parse_int(value: str, name: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise InvalidTileCoordinateError(f"Malformed {name} '{value}'.")


def _parse_tile(tile: str) -> tuple[int, int]:
    parts = tile.split("_")
    if len(parts) != 2:
        raise InvalidTileCoordinateError(f"Malformed tile coordinate '{tile}'.")
    return _parse_int(parts[0], "column"), _parse_int(parts[1], "row")


def _etag(kind: str, version: FileVersion, level: int = 0, col: int = 0, row: int = 0, ts: TileService | None = None) -> str:
    raw = f"{kind}|{version}|{level}|{col}|{row}"
    if ts is not None:
        raw += f"|{ts.tile_size}|{ts.overlap}|{ts.jpeg_quality}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f'"{digest}"'
