"""Report renderer interface plus selection (Phase 15, D-46).

Worker-only. Only :class:`WeasyPrintRenderer` (in :mod:`render_weasy`) is
built; ReportLab is documented as the fallback (R-20) and is not
implemented. ``WSI_REPORT_RENDERER`` other than ``weasyprint`` raises
:class:`ReportConfigurationError` at selection time. WeasyPrint is imported
lazily inside :meth:`WeasyPrintRenderer.render`, never at module import.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from wsi_ai.reporting.snapshot import ReportSnapshot

__all__ = [
    "ReportAssets",
    "ReportMeta",
    "RenderedPdf",
    "ReportRenderer",
    "ReportConfigurationError",
    "select_renderer",
]


@dataclass(frozen=True)
class ReportAssets:
    """Rendered images as ``data:image/jpeg;base64,…`` URLs (D-51)."""

    overview_original: str | None = None
    overview_heatmap: str | None = None
    top_patches: tuple[str, ...] = ()
    image_ms: int = 0


@dataclass(frozen=True)
class ReportMeta:
    """Render metadata: the content-addressed id plus the row's UTC stamp."""

    report_id: str
    created_at_utc: str


@dataclass(frozen=True)
class RenderedPdf:
    pdf_bytes: bytes
    pages: int
    render_ms: int


class ReportRenderer(Protocol):
    """One report renderer behind a stable interface (D-46)."""

    renderer_id: str

    def render(self, doc: ReportSnapshot, assets: ReportAssets, meta: ReportMeta) -> RenderedPdf:
        """Render one snapshot plus assets to PDF bytes."""
        ...  # pragma: no cover - interface only


class ReportConfigurationError(ValueError):
    """An unknown ``WSI_REPORT_RENDERER`` name (D-46)."""


def select_renderer(name: str) -> ReportRenderer:
    """The configured renderer; only ``weasyprint`` exists (D-46)."""
    if name == "weasyprint":
        from wsi_ai.reporting.render_weasy import WeasyPrintRenderer

        return WeasyPrintRenderer()
    raise ReportConfigurationError(
        f"unknown report renderer {name!r} (only 'weasyprint' is implemented)."
    )
