"""Forbidden severity/stage/prognosis terms, EN and VI (D-18, RET-01).

Confidence may contribute at most the fixed differential facet text; the
numeric value never enters query text, and no severity, stage or prognosis
wording may leak through confidence-origin text, label display strings or
band strings.  :func:`find_forbidden_term` matches on word boundaries over
text normalised with the imported :func:`alias_key` and over its R-31
stripped form.  The fixed next_steps staging facet stays legal because the
runtime re-check in :func:`wsi_ai.retrieval.query_formulation.formulate`
covers confidence-origin facets only — never template facets.

Only stdlib plus :mod:`wsi_ai.text.normalize` are imported (D-02): no tone
table or key function is defined here.
"""

from __future__ import annotations

import re

from wsi_ai.text.normalize import alias_key, strip_vi_diacritics
from wsi_ai.retrieval.errors import QueryFormulationError

__all__ = [
    "FORBIDDEN_EN",
    "FORBIDDEN_VI",
    "FORBIDDEN_VI_STRIPPED",
    "find_forbidden_term",
    "check_clean",
]

#: Severity/stage/prognosis terms that must never derive from confidence (D-18).
FORBIDDEN_EN: tuple[str, ...] = (
    "severe",
    "severity",
    "advanced",
    "aggressive",
    "stage",
    "stages",
    "staged",
    "staging",
    "metastatic",
    "metastasis",
    "urgent",
    "terminal",
    "prognosis",
    "prognostic",
    "survival",
)

#: The VI counterparts (D-18).
FORBIDDEN_VI: tuple[str, ...] = (
    "nặng",
    "tiến triển",
    "giai đoạn",
    "di căn",
    "khẩn cấp",
    "giai đoạn cuối",
    "tiên lượng",
    "sống còn",
)

#: Their diacritic-stripped forms, computed with the imported R-31 primitive (D-18).
FORBIDDEN_VI_STRIPPED: tuple[str, ...] = tuple(
    strip_vi_diacritics(alias_key(term)) for term in FORBIDDEN_VI
)


def _patterns() -> list[tuple[re.Pattern[str], str]]:
    terms: list[str] = []
    for term in FORBIDDEN_EN:
        terms.append(alias_key(term))
    for term in FORBIDDEN_VI:
        terms.append(alias_key(term))
    for term in FORBIDDEN_VI_STRIPPED:
        if term not in terms:
            terms.append(term)
    compiled: list[tuple[re.Pattern[str], str]] = []
    for key in terms:
        if key:
            compiled.append((re.compile(r"(?<!\w)" + re.escape(key) + r"(?!\w)"), key))
    return compiled


_PATTERNS: list[tuple[re.Pattern[str], str]] = _patterns()


def find_forbidden_term(text: str) -> str | None:
    """The first forbidden term key found in *text*, or None (D-18).

    Matching runs on word boundaries over ``alias_key(text)`` and over its
    stripped form, so EN, VI and stripped-VI variants are all caught.
    """
    keyed = alias_key(text)
    stripped = strip_vi_diacritics(keyed)
    for pattern, key in _PATTERNS:
        if pattern.search(keyed) is not None or pattern.search(stripped) is not None:
            return key
    return None


def check_clean(text: str, *, scope: str) -> None:
    """Raise :exc:`QueryFormulationError` when *text* holds a forbidden term (D-18).

    *scope* names the checked surface (``confidence``, ``label`` or
    ``band``) for the error detail.
    """
    match = find_forbidden_term(text)
    if match is not None:
        raise QueryFormulationError(
            f"a forbidden term was derived from {scope}.",
            reason="forbidden_term",
            detail=f"{scope}:{match}",
        )
