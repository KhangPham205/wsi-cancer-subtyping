"""Citation and number grounding checks (D-35, R-CITE-01..04).

Pure helpers over plain data; :mod:`wsi_ai.generation.safety.engine`
orchestrates them per sentence and per answer:

* R-CITE-01: every cite is in ``{M1, E1..Ek}`` of the grounded input;
* R-CITE-02: every sentence carries ≥1 cite; the insight E-sections
  (``screening_summary``, ``what_typically_happens_next``,
  ``specialist_rationale``) need an ``E`` cite while ``limitations`` may
  cite only M1; follow-up ``answer`` sentences need an ``E`` cite unless
  the category is ``meaning_of_result``; an unanswerable follow-up is
  exactly one ``["M1"]`` sentence;
* R-CITE-03: each number of a sentence occurs in the union of its cited
  ``E`` texts (M1 never grounds a number, blocking confidence
  restatement).  Marker tokens (``E1``/``M1``) are excluded by the
  :data:`rules_common.NUMBER_RE` lookarounds;
* R-CITE-04: a glossary VI term in a sentence needs its EN term (or a
  variant) in the cited text — info/log-only in v1.

stdlib plus :mod:`wsi_ai.generation.safety.rules_common` only; importing
this module must not import torch.
"""

from __future__ import annotations

import re
from typing import Any

from wsi_ai.generation.safety import rules_common

__all__ = [
    "FOLLOWUP_ANSWER_SECTION",
    "INSIGHT_E_SECTIONS",
    "INSIGHT_SECTIONS",
    "LIMITATIONS_SECTION",
    "MEANING_OF_RESULT",
    "cites_valid",
    "glossary_ungrounded",
    "section_cite_problem",
    "ungrounded_numbers",
    "unanswerable_shape_ok",
]

#: Insight sections holding LLM sentences, in model order (D-23).
INSIGHT_SECTIONS: tuple[str, ...] = (
    "screening_summary",
    "what_typically_happens_next",
    "specialist_rationale",
    "limitations",
)

#: Insight sections whose sentences need at least one ``E`` cite (D-35).
INSIGHT_E_SECTIONS: tuple[str, ...] = (
    "screening_summary",
    "what_typically_happens_next",
    "specialist_rationale",
)

#: The M1-only insight section (D-35): an ``E`` cite here is a violation.
LIMITATIONS_SECTION = "limitations"

#: The follow-up answer section (D-35).
FOLLOWUP_ANSWER_SECTION = "answer"

#: Follow-up category exempt from the answer E-cite rule (D-35).
MEANING_OF_RESULT = "meaning_of_result"


def cites_valid(cites: list[str], valid_ids: frozenset[str]) -> tuple[str, ...]:
    """Cites of one sentence that are not in *valid_ids* (R-CITE-01)."""
    return tuple(cite for cite in cites if cite not in valid_ids)


def section_cite_problem(
    section: str, cites: list[str], *, kind: str, category: str | None
) -> str | None:
    """The R-CITE-02 problem of one sentence, or None when it cites enough.

    Returns ``"missing"`` (no cites at all), ``"needs_e"`` (an ``E`` cite
    is required but absent) or ``"m1_only"`` (an ``E`` cite where only M1
    may appear, i.e. insight ``limitations``).
    """
    if not cites:
        return "missing"
    has_e = any(cite != "M1" for cite in cites)
    if kind == "insight":
        if section in INSIGHT_E_SECTIONS:
            return None if has_e else "needs_e"
        if section == LIMITATIONS_SECTION:
            return "m1_only" if has_e else None
        return None
    if kind == "followup" and section == FOLLOWUP_ANSWER_SECTION:
        if category == MEANING_OF_RESULT:
            return None
        return None if has_e else "needs_e"
    return None


def unanswerable_shape_ok(answer: list[Any]) -> bool:
    """Whether an unanswerable follow-up has exactly one ``["M1"]`` sentence (D-35)."""
    if len(answer) != 1:
        return False
    cites = getattr(answer[0], "cites", None)
    return list(cites) == ["M1"]


def ungrounded_numbers(sentence_folded: str, cited_e_folded: tuple[str, ...]) -> tuple[str, ...]:
    """Sentence number keys absent from the union of cited ``E`` texts (R-CITE-03).

    Both sides are normalised the same way
    (:func:`rules_common.extract_numbers`), so ``87.4 %`` matches
    ``87.4%``.  Only the cited ``E`` texts are searched: M1 never
    grounds a number.
    """
    union = "\n".join(cited_e_folded)
    union_numbers = set(rules_common.extract_numbers(union))
    return tuple(
        number for number in rules_common.extract_numbers(sentence_folded) if number not in union_numbers
    )


def _boundary_needle(needle: str) -> re.Pattern[str]:
    return re.compile(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", re.IGNORECASE)


def glossary_ungrounded(
    sentence_folded: str, cited_folded_union: str, terms: tuple[Any, ...]
) -> tuple[tuple[str, str], ...]:
    """``(vi, en)`` pairs whose VI term occurs but whose EN term is missing (R-CITE-04).

    The sentence counts as containing a term when its ``vi`` (or any
    ``vi_variant``) matches; the cited union grounds it when the ``en``
    (or any ``en_variant``) matches.  Matching is case-insensitive on
    the folded views.  Log-only in v1.
    """
    missing: list[tuple[str, str]] = []
    for term in terms:
        vi_forms = (term.vi, *tuple(term.vi_variants))
        if not any(_boundary_needle(form).search(sentence_folded) for form in vi_forms if form):
            continue
        en_forms = (term.en, *tuple(term.en_variants))
        if any(_boundary_needle(form).search(cited_folded_union) for form in en_forms if form):
            continue
        missing.append((term.vi, term.en))
    return tuple(missing)
