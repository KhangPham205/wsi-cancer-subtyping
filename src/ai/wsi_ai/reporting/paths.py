"""Report on-disk layout with containment checks (Phase 15, D-43).

Reports live under ``<processed_dir>/<slide_id>/reports/<report_id>/`` (R-03).
Every helper validates the opaque ids and asserts the resolved path stays
inside the processed directory, so a malformed id can never escape it.

API-safe: stdlib only.
"""

from __future__ import annotations

from pathlib import Path

from wsi_ai.slide_identity import SLIDE_ID_PATTERN
from wsi_ai.workers.assistant_store import REPORT_ID_PATTERN

__all__ = [
    "REPORTS_DIRNAME",
    "REPORT_JSON_FILENAME",
    "REPORT_PDF_FILENAME",
    "RENDER_JSON_FILENAME",
    "report_dir",
    "report_json_path",
    "report_pdf_path",
    "render_json_path",
]

REPORTS_DIRNAME = "reports"
REPORT_JSON_FILENAME = "report.json"
REPORT_PDF_FILENAME = "report.pdf"
RENDER_JSON_FILENAME = "render.json"


def report_dir(processed_dir: str | Path, slide_id: str, report_id: str) -> Path:
    """The report directory, resolved and contained (D-43, D-59)."""
    if not isinstance(slide_id, str) or SLIDE_ID_PATTERN.fullmatch(slide_id) is None:
        raise ValueError(f"invalid slide id {slide_id!r}.")
    if not isinstance(report_id, str) or REPORT_ID_PATTERN.fullmatch(report_id) is None:
        raise ValueError(f"invalid report id {report_id!r}.")
    root = Path(processed_dir).resolve()
    candidate = (root / slide_id / REPORTS_DIRNAME / report_id).resolve()
    if candidate != root / slide_id / REPORTS_DIRNAME / report_id or root not in candidate.parents:
        raise ValueError("report directory escapes the processed directory.")
    return candidate


def report_json_path(processed_dir: str | Path, slide_id: str, report_id: str) -> Path:
    return report_dir(processed_dir, slide_id, report_id) / REPORT_JSON_FILENAME


def report_pdf_path(processed_dir: str | Path, slide_id: str, report_id: str) -> Path:
    return report_dir(processed_dir, slide_id, report_id) / REPORT_PDF_FILENAME


def render_json_path(processed_dir: str | Path, slide_id: str, report_id: str) -> Path:
    return report_dir(processed_dir, slide_id, report_id) / RENDER_JSON_FILENAME
