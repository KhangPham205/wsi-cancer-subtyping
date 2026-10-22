"""Report endpoints: create, get, PDF download, history, delete (15-03 D-56).

Mounted after the main routers. Every route serves validated ids only; the
PDF path resolves from ids asserted inside the processed directory (D-59).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import FileResponse

from app.api.deps import get_report_service
from app.schemas.reports import ReportCreateRequest, ReportInfo
from app.services.report_service import ReportService

router = APIRouter(tags=["reports"])


@router.post("/inference/{inference_id}/reports", response_model=ReportInfo)
def create_report(
    inference_id: str,
    request: ReportCreateRequest,
    response: Response,
    service: ReportService = Depends(get_report_service),
) -> ReportInfo:
    """Create a report: 200 with the completed PDF, else 202 with its job (D-56)."""
    info, code = service.create_report(inference_id, request)
    response.status_code = code
    return info


@router.get("/reports/{report_id}", response_model=ReportInfo)
def get_report(
    report_id: str,
    service: ReportService = Depends(get_report_service),
) -> ReportInfo:
    return service.get_report(report_id)


@router.get("/reports/{report_id}/pdf")
def download_report_pdf(
    report_id: str,
    service: ReportService = Depends(get_report_service),
) -> FileResponse:
    """The PDF as an attachment with private caching plus nosniff (D-59)."""
    path = service.get_pdf_path(report_id)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"AI-Screening-Support-Report_{report_id}.pdf",
        headers={
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/inference/{inference_id}/reports", response_model=list[ReportInfo])
def list_reports(
    inference_id: str,
    lang: Literal["en", "vi"] | None = None,
    service: ReportService = Depends(get_report_service),
) -> list[ReportInfo]:
    return service.list_reports(inference_id, language=lang)


@router.delete("/reports/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(
    report_id: str,
    service: ReportService = Depends(get_report_service),
) -> Response:
    service.delete_report(report_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
