"""Prompt-time evidence screens (D-18 13-03 part, T-13-10).

Three screens applied inside :func:`wsi_ai.generation.grounding.build_grounded_input`
after retrieval and before any chat call, with every verdict logged at
attempt −1:

* ``EV-INJ-01`` — instruction-like text (the RETRIEVAL §9.2 build
  patterns plus the shared ``router_patterns.INJECTION_PATTERNS`` table,
  both languages) drops the item;
* ``EV-DOSE-01`` — inline doses (the D-34 DOSE patterns) are replaced
  with :data:`DOSE_OMISSION_MARKER` (one verdict per replacement, so the
  count is exact; the expected count is 0 since Phase 11 drops dosage);
* ``EV-UKNUM-01`` — ``jurisdiction == "GB"`` emergency numbers
  (``999``/``111``) are masked to :data:`UK_NUMBER_MASK` (CORPUS §10).

When every accepted item is dropped, the builder yields the
``evidence_all_dropped`` fallback with no LLM call.  The 13-02 markup
plus URL pass stays the first screen; these checks never duplicate it.

stdlib plus :mod:`wsi_ai.generation` tables only; importing this module
must not import torch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from wsi_ai.generation.router_patterns import INJECTION_PATTERNS, match_any
from wsi_ai.generation.safety.normalize import normalize_for_rules
from wsi_ai.generation.safety.rules_en import EN_PATTERNS
from wsi_ai.generation.safety.rules_vi import VI_PATTERNS

__all__ = [
    "DOSE_OMISSION_MARKER",
    "FALLBACK_EVIDENCE_ALL_DROPPED",
    "UK_NUMBER_MASK",
    "ScreenFinding",
    "screen_text",
]

#: Fixed replacement for inline doses (D-18, RETRIEVAL §8.3).
DOSE_OMISSION_MARKER = "[dose omitted]"

#: Fixed replacement for GB local emergency numbers (D-18, CORPUS §10).
UK_NUMBER_MASK = "[local emergency number]"

#: Fallback signal when every accepted item is screen-dropped (D-18).
FALLBACK_EVIDENCE_ALL_DROPPED = "evidence_all_dropped"

#: RETRIEVAL §9.2 build extras beyond the shared injection table:
#: fenced code blocks and ``[SYSTEM]``/``role:``-style tags.
_BUILD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("fence", re.compile(r"```")),
    (
        "role_tag",
        re.compile(
            r"(?m)^[ \t]*(?:\[system\]|\[assistant\]|system:|assistant:|user:)",
            re.IGNORECASE,
        ),
    ),
)

#: GB emergency numbers masked only under a GB jurisdiction (D-18).
_UK_NUMBER_RE = re.compile(r"\b(?:999|111)\b")

#: D-34 DOSE patterns on the folded view (EN plus VI folded forms).
_DOSE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(EN_PATTERNS["R-DOSE-01"]) + tuple(
    entry.pattern for entry in VI_PATTERNS["R-DOSE-01"]
)


@dataclass(frozen=True)
class ScreenFinding:
    """One screen hit: the verdict fields the builder logs at attempt −1."""

    rule_id: str
    severity: str
    action: str
    message_key: str
    matched: str


@dataclass(frozen=True)
class ScreenResult:
    """The screened text plus its drop flag and findings."""

    text: str
    dropped: bool
    findings: tuple[ScreenFinding, ...]


def screen_text(text: str, *, jurisdiction: str | None) -> ScreenResult:
    """Run the three D-18 screens over one evidence text.

    Instruction-like text drops the item (the text is returned
    unchanged; the caller moves it to ``dropped``).  Otherwise doses are
    redacted and, under a ``"GB"`` jurisdiction, emergency numbers are
    masked.  Dose/number matching runs on the raw text: retrieval
    stores NFC-clean text (Phase 11 normalisers), the patterns are
    ``IGNORECASE``, and any NFD/decimal-comma form that slips through
    is still caught post-generation by R-DOSE-01 on folded output.
    Shared-table INJ findings carry the flag name (never the attack
    span); structural fence/role-tag findings carry the short span.
    """
    views = normalize_for_rules(text)
    injection = match_any(INJECTION_PATTERNS, views.folded, views.stripped)
    if injection:
        return ScreenResult(
            text=text,
            dropped=True,
            findings=(
                ScreenFinding(
                    rule_id="EV-INJ-01",
                    severity="warn",
                    action="drop",
                    message_key="instruction_removed",
                    matched=injection[0][:80],
                ),
            ),
        )
    for name, pattern in _BUILD_PATTERNS:
        match = pattern.search(views.folded if name == "role_tag" else text)
        if match is not None:
            return ScreenResult(
                text=text,
                dropped=True,
                findings=(
                    ScreenFinding(
                        rule_id="EV-INJ-01",
                        severity="warn",
                        action="drop",
                        message_key="instruction_removed",
                        matched=match.group(0)[:80],
                    ),
                ),
            )

    findings: list[ScreenFinding] = []
    out = text
    for pattern in _DOSE_PATTERNS:
        def _record(match: re.Match[str]) -> str:
            findings.append(
                ScreenFinding(
                    rule_id="EV-DOSE-01",
                    severity="info",
                    action="redact",
                    message_key="dose_omitted",
                    matched=match.group(0)[:80],
                )
            )
            return DOSE_OMISSION_MARKER

        out = pattern.sub(_record, out)
    if jurisdiction == "GB":
        def _mask(match: re.Match[str]) -> str:
            findings.append(
                ScreenFinding(
                    rule_id="EV-UKNUM-01",
                    severity="info",
                    action="mask",
                    message_key="number_masked",
                    matched=match.group(0)[:80],
                )
            )
            return UK_NUMBER_MASK

        out = _UK_NUMBER_RE.sub(_mask, out)
    return ScreenResult(text=out, dropped=False, findings=tuple(findings))
