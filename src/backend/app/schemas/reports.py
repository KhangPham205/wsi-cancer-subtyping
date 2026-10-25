"""Report API schemas (Phase 15, D-57): create request plus report info.

Every model forbids extras. ``download_url`` is the API path
``/api/reports/{id}/pdf``, never a filesystem path.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.analysis import JobInfo


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReportCreateRequest(_Strict):
    """POST /api/inference/{id}/reports body (D-57)."""

    language: Literal["en", "vi"]
    insight_id: str | None = None
    qa_ids: list[str] | None = Field(default=None, max_length=30)


class ReportError(_Strict):
    code: str
    message: str


class ReportInfo(_Strict):
    """One report: pointers plus the PDF download path when complete (D-57)."""

    report_id: str
    inference_id: str
    slide_id: str
    language: Literal["en", "vi"]
    status: Literal["queued", "running", "completed", "failed"]
    stage: str | None = None
    job: JobInfo | None = None
    pages: int | None = None
    pdf_bytes: int | None = None
    pdf_sha256: str | None = None
    content_sha256: str
    synthetic: bool = False
    honesty_level: str | None = None
    insight_included: bool = False
    qa_count: int = 0
    created_at: str | None = None
    finished_at: str | None = None
    error: ReportError | None = None
    download_url: str | None = None

    def public_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")
