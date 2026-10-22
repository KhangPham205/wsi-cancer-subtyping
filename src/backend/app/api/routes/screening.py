"""Screening-tab routes: the screening payload, the model card and About data (Phase 10, D-12, D-20, D-21, D-57).

The model-card handler resolves the model and reads the card *before* it compares ``If-None-Match``, so an unknown,
hidden synthetic, missing or invalid card is answered with its own code and a 304 only ever confirms a card that
validates right now (D-12). The screening handler builds its body (which starts with ``require_fresh_inference``)
before it compares, so a 304 only ever confirms an inference that is fresh right now. JSON always revalidates
(``private, no-cache``).
"""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, Header, Response

from app.api.deps import get_screening_service
from app.schemas.explainability import AboutDataResponse
from app.services.screening_service import ScreeningService

router = APIRouter(tags=["screening"])

#: JSON always revalidates (D-12).
JSON_CACHE_CONTROL = "private, no-cache"


@router.get("/inference/{inference_id}/screening")
def get_screening(
    inference_id: str,
    lang: Literal["en", "vi"] = "en",
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    svc: ScreeningService = Depends(get_screening_service),
) -> Response:
    body, etag = svc.screening(inference_id, lang)
    if if_none_match is not None and if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": JSON_CACHE_CONTROL})
    return Response(
        content=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        media_type="application/json",
        headers={"ETag": etag, "Cache-Control": JSON_CACHE_CONTROL},
    )


@router.get("/models/{model_id}/card")
def get_model_card(
    model_id: str,
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    svc: ScreeningService = Depends(get_screening_service),
) -> Response:
    card, card_sha256 = svc.load_card(model_id)
    etag = svc.card_etag(model_id, card_sha256)
    if if_none_match is not None and if_none_match == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": JSON_CACHE_CONTROL})
    return Response(
        content=svc.card_body(model_id, card),
        media_type="application/json",
        headers={"ETag": etag, "Cache-Control": JSON_CACHE_CONTROL},
    )


@router.get("/about/data")
def get_about_data(
    response: Response,
    svc: ScreeningService = Depends(get_screening_service),
) -> AboutDataResponse:
    """About data (D-57, R-39): always the same constants, so the body carries no ETag; it only revalidates."""
    response.headers["Cache-Control"] = JSON_CACHE_CONTROL
    return svc.about_data()
