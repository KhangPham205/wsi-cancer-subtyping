"""Assistant endpoints.  Phase 10 adds the backend-owned safety texts (D-12, D-46, XAI-05).

Phase 14 (14-02) extends this module; the merged response keeps ``lang``, ``texts`` and
``unverified_keys``.
"""

from __future__ import annotations

import hashlib
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Response

from app.api.deps import get_safety_texts
from app.schemas.assistant import SafetyTextsResponse, SafetyTextsReview
from wsi_ai.generation.safety_texts import SafetyTexts

router = APIRouter(tags=["assistant"])

_CACHE_CONTROL = "private, no-cache"


def safety_texts_etag(texts: SafetyTexts, lang: str) -> str:
    """Quoted content-hash ETag: changes whenever the packaged file or the language changes."""
    digest = hashlib.sha256(f"{texts.sha256}|{lang}".encode("utf-8")).hexdigest()[:16]
    return f'"st1-{digest}"'


@router.get("/assistant/safety-texts", response_model=SafetyTextsResponse)
def get_safety_texts_route(
    lang: Literal["en", "vi"] = Query("en"),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    texts: SafetyTexts = Depends(get_safety_texts),
) -> Response:
    etag = safety_texts_etag(texts, lang)
    headers = {"ETag": etag, "Cache-Control": _CACHE_CONTROL}
    if if_none_match and if_none_match == etag:
        return Response(status_code=304, headers=headers)
    review = texts.review()
    body = SafetyTextsResponse(
        schema_version="safety-texts/0",
        version=texts.version,
        sha256=texts.sha256,
        lang=lang,
        texts=texts.as_dict(lang),
        unverified_keys=texts.unverified_keys(lang),
        review=SafetyTextsReview(
            status=texts.review_status(lang),
            reviewer=review.get("reviewer"),
            reviewed_at=review.get("reviewed_at"),
        ),
    )
    return Response(
        content=body.model_dump_json(),
        media_type="application/json",
        headers=headers,
    )
