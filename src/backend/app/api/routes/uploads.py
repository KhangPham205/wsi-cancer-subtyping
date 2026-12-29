"""Adding and removing slides from the browser (Phase 23)."""

from __future__ import annotations

from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, Request, Response
from starlette.requests import ClientDisconnect

from app.api.deps import get_upload_service
from app.errors import UploadIncompleteError
from app.schemas.slides import SlideSummary, UploadCheckRequest, UploadCheckResponse
from app.services.upload_service import UploadService

router = APIRouter(tags=["slides"])


@router.post("/uploads/check", response_model=UploadCheckResponse)
def check_upload(body: UploadCheckRequest, uploads: UploadService = Depends(get_upload_service)) -> UploadCheckResponse:
    """Whether this file may be uploaded: asked first, so a refusal does not cost a gigabyte transfer."""
    return UploadCheckResponse(stored_name=uploads.check(body.filename, body.size_bytes))


@router.post("/uploads", response_model=SlideSummary, status_code=201)
async def upload_slide(
    request: Request,
    filename: str = Header(alias="X-Upload-Filename", min_length=1, max_length=4000),
    uploads: UploadService = Depends(get_upload_service),
) -> SlideSummary:
    """The request body is the file itself (no multipart), written to disk as it arrives.

    The percent-encoded name is a header, not part of the URL: access logs keep URLs, and a name may identify a patient.
    """
    try:
        size = int(request.headers.get("content-length", ""))
    except ValueError:
        raise UploadIncompleteError("The upload must state its size (Content-Length).") from None
    try:
        return await uploads.receive(unquote(filename), size, request.stream())
    except ClientDisconnect:
        raise UploadIncompleteError("The upload was cancelled.") from None


@router.delete("/slides/{slide_id}", status_code=204)
def delete_slide(slide_id: str, uploads: UploadService = Depends(get_upload_service)) -> Response:
    uploads.delete(slide_id)
    return Response(status_code=204)
