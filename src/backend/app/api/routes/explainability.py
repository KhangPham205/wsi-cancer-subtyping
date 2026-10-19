"""Explainability endpoints: attention summary, heatmap PNG and per-cell values (Phase 10, D-11, D-12).

Every handler calls ``AnalysisService.require_fresh_inference`` as its first statement, so a stale (409), hidden
synthetic (404) or unknown (404) inference is answered before any cache lookup, parameter interpretation or
``If-None-Match`` comparison (D-08, research Pitfall 19). ``If-None-Match`` is an exact string compare (as in
``tiles.py``); a 304 is therefore only ever sent for an inference that is fresh right now.

Query parameters use ``Query(..., ge/le/pattern)`` and ``Literal`` types, so out-of-range values keep FastAPI's
default 422 body (D-09); ``overview.jpg`` accepts ``max_size`` 256..2048 and snaps it to a bucket of
(256, 512, 1024, 2048), the largest not above the request. There is deliberately no global ``GZipMiddleware``:
only the cells route compresses (D-12), so JPEG tiles never pay for gzip.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header, Path, Query, Response

from app.api.deps import get_explainability_service
from app.schemas.explainability import LAYER_PATTERN, HeatmapNorm, PatchImageSize, TopPct
from app.services.explainability_service import ExplainabilityService, accepts_gzip, snap_overview_size

router = APIRouter(tags=["explainability"])

#: Images are immutable per inference and the JSON the UI revalidates first hides a stale inference (D-12).
IMAGE_CACHE_CONTROL = "private, max-age=3600"
#: JSON always revalidates.
JSON_CACHE_CONTROL = "private, no-cache"


@router.get("/inference/{inference_id}/attention/summary")
def get_attention_summary(
    inference_id: str,
    k: int = Query(8, ge=1, le=32),
    bottom: int = Query(4, ge=0, le=16),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    svc: ExplainabilityService = Depends(get_explainability_service),
) -> Response:
    fresh = svc.analysis.require_fresh_inference(inference_id)
    # validate the attention data before the ETag compare: a 304 only confirms data that still validates (WR-BE-01)
    svc.load_validated(fresh)
    etag = svc.etag(inference_id, "attention/summary", {"k": k, "bottom": bottom})
    if if_none_match is not None and if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": JSON_CACHE_CONTROL})
    body = svc.summary_json(fresh, k, bottom)
    return Response(
        content=body,
        media_type="application/json",
        headers={"ETag": etag, "Cache-Control": JSON_CACHE_CONTROL},
    )


@router.get("/inference/{inference_id}/heatmap.png")
def get_heatmap_png(
    inference_id: str,
    layer: str = Query("attention", pattern=LAYER_PATTERN),
    norm: HeatmapNorm = "rank",
    top_pct: TopPct = 100,
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    svc: ExplainabilityService = Depends(get_explainability_service),
) -> Response:
    fresh = svc.analysis.require_fresh_inference(inference_id)
    att, _manifest, _grid = svc.load_validated(fresh)
    layer, norm = svc.validate_layer(att, layer, norm)
    etag = svc.etag(inference_id, "heatmap.png", {"layer": layer, "norm": norm, "top_pct": top_pct})
    if if_none_match is not None and if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": IMAGE_CACHE_CONTROL})
    body = svc.heatmap_png(fresh, layer, norm, top_pct)
    return Response(
        content=body,
        media_type="image/png",
        headers={"ETag": etag, "Cache-Control": IMAGE_CACHE_CONTROL},
    )


@router.get("/inference/{inference_id}/attention/cells")
def get_attention_cells(
    inference_id: str,
    layer: str = Query("attention", pattern=LAYER_PATTERN),
    accept_encoding: str | None = Header(default=None, alias="Accept-Encoding"),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    svc: ExplainabilityService = Depends(get_explainability_service),
) -> Response:
    fresh = svc.analysis.require_fresh_inference(inference_id)
    att, _manifest, _grid = svc.load_validated(fresh)
    layer, _norm = svc.validate_layer(att, layer, "rank")
    etag = svc.etag(inference_id, "attention/cells", {"layer": layer})
    # The body is compressed inside this route, never by a global middleware (D-12); the gzip body is cached.
    headers = {"ETag": etag, "Cache-Control": JSON_CACHE_CONTROL, "Vary": "Accept-Encoding"}
    if if_none_match is not None and if_none_match == etag:
        return Response(status_code=304, headers=headers)
    raw, compressed = svc.cells(fresh, layer)
    if accepts_gzip(accept_encoding):
        return Response(
            content=compressed,
            media_type="application/json",
            headers={**headers, "Content-Encoding": "gzip"},
        )
    return Response(content=raw, media_type="application/json", headers=headers)


@router.get("/inference/{inference_id}/patches/{patch_index}/image")
def get_patch_image(
    inference_id: str,
    patch_index: int = Path(ge=0),
    size: PatchImageSize = 128,
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    svc: ExplainabilityService = Depends(get_explainability_service),
) -> Response:
    fresh = svc.analysis.require_fresh_inference(inference_id)
    svc.validate_patch_index(fresh, patch_index)
    etag = svc.etag(inference_id, "patches/image", {"patch_index": patch_index, "size": size})
    if if_none_match is not None and if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": IMAGE_CACHE_CONTROL})
    body = svc.patch_image(fresh, patch_index, size)
    return Response(
        content=body,
        media_type="image/jpeg",
        headers={"ETag": etag, "Cache-Control": IMAGE_CACHE_CONTROL},
    )


@router.get("/inference/{inference_id}/overview.jpg")
def get_overview(
    inference_id: str,
    variant: Literal["original", "heatmap"] = "original",
    max_size: int = Query(1024, ge=256, le=2048),
    layer: str = Query("attention", pattern=LAYER_PATTERN),
    norm: HeatmapNorm = "rank",
    top_pct: TopPct = 100,
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    svc: ExplainabilityService = Depends(get_explainability_service),
) -> Response:
    fresh = svc.analysis.require_fresh_inference(inference_id)
    # ``max_size`` is an upper bound on the served long side (D-11); the served size is its bucket and the sorted
    # hm1 ETag params carry that post-snap value (D-12), so one bucket means one body and one validator (WR-BE-04)
    size = snap_overview_size(max_size)
    if variant == "heatmap":
        att, _manifest, _grid = svc.load_validated(fresh)
        layer, norm = svc.validate_layer(att, layer, norm)
        etag_params = {
            "variant": variant,
            "max_size": size,
            "layer": layer,
            "norm": norm,
            "top_pct": top_pct,
        }
    else:
        # the original thumbnail does not depend on the heatmap parameters, so neither does its validator
        etag_params = {"variant": variant, "max_size": size}
    etag = svc.etag(inference_id, "overview.jpg", etag_params)
    if if_none_match is not None and if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": IMAGE_CACHE_CONTROL})
    body = svc.overview(fresh, variant, size, layer, norm, top_pct)
    return Response(
        content=body,
        media_type="image/jpeg",
        headers={"ETag": etag, "Cache-Control": IMAGE_CACHE_CONTROL},
    )
