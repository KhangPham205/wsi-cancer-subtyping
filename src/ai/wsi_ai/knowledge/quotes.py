"""Evidence quote resolution to ``NormalizedDoc`` offsets (D-32 step 2, KG-02).

Every KG edge carries verbatim quotes; :func:`resolve_quote` proves a quote by
finding its :func:`~wsi_ai.text.normalize.clean_text` form in the document's
``full_text`` **exactly once**.  Zero hits give :class:`QuoteUnresolvedError`
(with the hint ``in_excluded_block`` when the quote occurs in an excluded text
held in memory), two or more give :class:`QuoteAmbiguousError`.  Both subclass
:class:`~wsi_ai.knowledge.errors.KgValidationError` (exit 3), so compile
(11-20) and the Phase 12/17 span checks share one failure shape.

stdlib, :mod:`wsi_ai.text.normalize` and :mod:`wsi_ai.knowledge.errors` only;
the document is duck-typed (``full_text`` / ``source_id``) so this module never
imports the normalisers.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, NamedTuple

from wsi_ai.knowledge.errors import KgValidationError, RegistryIssue
from wsi_ai.text.normalize import clean_text


class QuoteSpan(NamedTuple):
    """The ``[start, end)`` offsets of a resolved quote in ``full_text``."""

    start: int
    end: int


class QuoteUnresolvedError(KgValidationError):
    """The quote occurs zero times in the document (code ``unresolved_evidence``)."""

    def __init__(
        self,
        issues: Iterable[RegistryIssue] = (),
        message: str = "",
        *,
        hint: str | None = None,
    ) -> None:
        super().__init__(tuple(issues), message)
        self.hint = hint


class QuoteAmbiguousError(KgValidationError):
    """The quote occurs two or more times in the document (code ``ambiguous_evidence``)."""

    def __init__(
        self,
        issues: Iterable[RegistryIssue] = (),
        message: str = "",
        *,
        hint: str | None = None,
    ) -> None:
        super().__init__(tuple(issues), message)
        self.hint = hint


def resolve_quote(
    doc: Any, quote: str, *, excluded_texts: Iterable[str] = ()
) -> QuoteSpan:
    """Resolve *quote* to its span in ``doc.full_text`` (D-32 step 2).

    The needle is :func:`~wsi_ai.text.normalize.clean_text` of *quote*; the
    haystack is ``doc.full_text`` as stored (normalisers already store clean
    text, so a quote curated from an NFD or extra-whitespace source resolves).
    Exactly one occurrence is required.
    """
    needle = clean_text(quote)
    haystack = doc.full_text
    ref = getattr(doc, "source_id", None)
    if not needle:
        raise QuoteUnresolvedError(
            [RegistryIssue("unresolved_evidence", ref, "matches=0")],
            hint=None,
        )
    matches = haystack.count(needle)
    if matches == 1:
        start = haystack.find(needle)
        return QuoteSpan(start, start + len(needle))
    if matches >= 2:
        raise QuoteAmbiguousError(
            [RegistryIssue("ambiguous_evidence", ref, f"matches={matches}")],
            hint=None,
        )
    raise QuoteUnresolvedError(
        [RegistryIssue("unresolved_evidence", ref, f"matches={matches}")],
        hint=_excluded_hint(needle, excluded_texts),
    )


def _excluded_hint(needle: str, excluded_texts: Iterable[str]) -> str | None:
    """``in_excluded_block`` when *needle* occurs in a held excluded text."""
    for text in excluded_texts:
        if needle in clean_text(text):
            return "in_excluded_block"
    return None
