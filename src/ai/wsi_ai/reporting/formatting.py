"""Single confidence display contract for the PDF (Phase 15, D-36, R-44, XR-11).

The template calls :func:`format_percent` as the Jinja ``percent`` filter for
every percent in the PDF. It delegates to Phase 7's
:func:`wsi_ai.inference.results.format_confidence_percent` — the exact-binary value
with half-up to a tenth of a percent — so web, PDF and insight text can never drift. This module holds no second implementation.

:func:`to_noto_covered` is the D-47 "Noto-covered glyphs only" contract for the
same template: card-owned free text (notably the model-card
``architecture_description``, which uses ``→`` per the pinned model-card
wording) is mapped onto glyphs the five vendored Noto TTFs cover, so the
renderer never falls back to a system font (which the RPT-03 ``pdffonts``
check would then reject). The mapping is total over the known offender and
identity everywhere else; snapshot content stays verbatim, only the rendered
PDF applies it.
"""

from __future__ import annotations

from typing import Literal

from wsi_ai.inference.results import format_confidence_percent

__all__ = ["NOTO_GLYPH_FALLBACKS", "format_percent", "to_noto_covered"]


def format_percent(value: float, lang: Literal["en", "vi"]) -> str:
    """Display string of a probability, a tenth of a percent always (D-36)."""
    return format_confidence_percent(value, lang)


#: Uncovered-glyph fallbacks for the PDF (D-47). Every key is absent from the
#: vendored Noto cmap (verified with fontTools against the five TTFs) and
#: every value is present in all five, so the rendered PDF embeds vendored
#: subsets only. ``→`` is the model-card architecture arrow.
NOTO_GLYPH_FALLBACKS: dict[str, str] = {"→": "›"}


def to_noto_covered(text: str) -> str:
    """Map *text* onto glyphs the vendored Noto set covers (D-47)."""
    for source, target in NOTO_GLYPH_FALLBACKS.items():
        text = text.replace(source, target)
    return text
