"""Single confidence display contract for the PDF (Phase 15, D-36, R-44, XR-11).

The template calls :func:`format_percent` as the Jinja ``percent`` filter for
every percent in the PDF. It delegates to Phase 7's
:func:`wsi_ai.inference.results.format_confidence_percent` — the exact-binary value
with half-up to a tenth of a percent — so web, PDF and insight text can never drift. This module holds no second implementation.
"""

from __future__ import annotations

from typing import Literal

from wsi_ai.inference.results import format_confidence_percent

__all__ = ["format_percent"]


def format_percent(value: float, lang: Literal["en", "vi"]) -> str:
    """Display string of a probability, a tenth of a percent always (D-36)."""
    return format_confidence_percent(value, lang)
