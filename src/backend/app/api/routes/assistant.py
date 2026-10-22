"""Assistant endpoints: safety texts, suggested questions, insight, Q&A, evidence (14-02 D-27, D-32).

Phase 10's ``GET /api/assistant/safety-texts`` path is kept; its content now
comes from the merged sets (``safety_texts.v1`` plus ``assistant_ui.v1``)
through the assistant service. ``GET /api/assistant/status`` arrives in 14-03.
"""

from __future__ import annotations

import hashlib
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Response, status

from app.api.deps import (
    get_assistant_service,
    get_assistant_status_service,
    get_safety_texts,
)
from app.schemas.assistant import (
    AssistantStatusResponse,
    ConversationResponse,
    EvidenceChunkResponse,
    FollowupRequest,
    InsightRequest,
    InsightResponse,
    QATurnResponse,
    SafetyTextsResponse,
    SafetyTextSet,
    SafetyTextsReview,
    SuggestedQuestion,
)
from app.services.assistant_service import AssistantService
from app.services.assistant_status import LLMStatusService
from wsi_ai.generation.safety_texts import SafetyTexts

router = APIRouter(tags=["assistant"])

_CACHE_CONTROL = "private, no-cache"


def safety_texts_etag(texts_sha: str, lang: str) -> str:
    """Quoted content-hash ETag: changes whenever the merged texts or language change."""
    digest = hashlib.sha256(f"{texts_sha}|{lang}".encode("utf-8")).hexdigest()[:16]
    return f'"st1-{digest}"'


@router.get("/assistant/safety-texts", response_model=SafetyTextsResponse)
def get_safety_texts_route(
    lang: Literal["en", "vi"] = Query("en"),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    texts: SafetyTexts = Depends(get_safety_texts),
    service: AssistantService = Depends(get_assistant_service),
) -> Response:
    sets, merged, unverified = service.merged_safety_texts(lang)
    identity = next(entry for entry in sets if entry["name"] == "safety_texts")
    etag = safety_texts_etag(identity["sha256"], lang)
    headers = {"ETag": etag, "Cache-Control": _CACHE_CONTROL}
    if if_none_match and if_none_match == etag:
        return Response(status_code=304, headers=headers)
    review = texts.review()
    body = SafetyTextsResponse(
        schema_version="safety-texts/0",
        version=identity["version"],
        sha256=identity["sha256"],
        lang=lang,
        texts=dict(sorted(merged.items())),
        unverified_keys=unverified,
        review=SafetyTextsReview(
            status=texts.review_status(lang),
            reviewer=review.get("reviewer"),
            reviewed_at=review.get("reviewed_at"),
        ),
        sets=[SafetyTextSet(**info) for info in sets],
    )
    return Response(
        content=body.model_dump_json(),
        media_type="application/json",
        headers=headers,
    )


@router.get("/assistant/status", response_model=AssistantStatusResponse)
def get_assistant_status(
    lang: Literal["en", "vi"] = Query("en"),
    service: LLMStatusService = Depends(get_assistant_status_service),
) -> AssistantStatusResponse:
    """Cheap cached runtime status (D-37); answers even while disabled."""
    return AssistantStatusResponse.model_validate(service.snapshot(lang))


@router.get("/assistant/suggested-questions", response_model=list[SuggestedQuestion])
def get_suggested_questions(
    lang: Literal["en", "vi"] = Query("en"),
    service: AssistantService = Depends(get_assistant_service),
) -> list[SuggestedQuestion]:
    return service.suggested_questions(lang)


@router.post("/inference/{inference_id}/insight", response_model=InsightResponse)
def create_insight(
    inference_id: str,
    request: InsightRequest,
    response: Response,
    service: AssistantService = Depends(get_assistant_service),
) -> InsightResponse:
    result = service.create_insight(inference_id, request.language)
    if result.status != "completed":
        response.status_code = status.HTTP_202_ACCEPTED
    return result


@router.get("/inference/{inference_id}/insight", response_model=InsightResponse)
def get_insight_for_inference(
    inference_id: str,
    language: Literal["en", "vi"] = Query("en"),
    service: AssistantService = Depends(get_assistant_service),
) -> InsightResponse:
    return service.get_insight_for_inference(inference_id, language)


@router.get("/insights/{insight_id}", response_model=InsightResponse)
def get_insight(
    insight_id: str,
    service: AssistantService = Depends(get_assistant_service),
) -> InsightResponse:
    return service.get_insight(insight_id)


@router.post("/inference/{inference_id}/followups", response_model=QATurnResponse)
def ask_followup(
    inference_id: str,
    request: FollowupRequest,
    response: Response,
    service: AssistantService = Depends(get_assistant_service),
) -> QATurnResponse:
    result = service.ask(inference_id, request.question, request.language, request.suggested_key)
    if result.status != "completed":
        response.status_code = status.HTTP_202_ACCEPTED
    return result


@router.get("/qa/{qa_id}", response_model=QATurnResponse)
def get_qa_turn(
    qa_id: str,
    service: AssistantService = Depends(get_assistant_service),
) -> QATurnResponse:
    return service.get_turn(qa_id)


@router.get("/inference/{inference_id}/conversation", response_model=ConversationResponse)
def get_conversation(
    inference_id: str,
    language: Literal["en", "vi"] = Query("en"),
    service: AssistantService = Depends(get_assistant_service),
) -> ConversationResponse:
    return service.get_conversation(inference_id, language)


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
def get_conversation_by_id(
    conversation_id: str,
    service: AssistantService = Depends(get_assistant_service),
) -> ConversationResponse:
    return service.get_conversation_by_id(conversation_id)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: str,
    service: AssistantService = Depends(get_assistant_service),
) -> Response:
    service.delete_conversation(conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/evidence/{index_id}/chunks/{chunk_id}", response_model=EvidenceChunkResponse)
def get_evidence_chunk(
    index_id: str,
    chunk_id: str,
    lang: Literal["en", "vi"] = Query("en"),
    service: AssistantService = Depends(get_assistant_service),
) -> EvidenceChunkResponse:
    return service.read_evidence(index_id, chunk_id, lang)
