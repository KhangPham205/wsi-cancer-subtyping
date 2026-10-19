"""Bounded repair policy plus the locked fallback vocabulary (D-39..D-41, GEN-04).

:func:`decide` maps one :class:`SafetyEngine` verdict onto the next
pipeline step: accept the answer, drop last-attempt cite-only offenders
(``accept_redacted``), ask the model for a rewrite (``repair``), or stop
with an honest fallback.  Only repair-class verdicts (registry action
``repair``) drive the decision — ``auto_fix`` verdicts are already
applied to ``fixed_output`` and ``log`` verdicts are audit-only.

Policy (D-39):

* at most 3 provider calls for an insight (1 + 2 repairs) and 2 for a
  follow-up (1 + 1) — :data:`MAX_REPAIRS`;
* a hard violation (:data:`HARD_RULES`) is never resolved by dropping
  text: the model always gets a rewrite first, and at the limit the
  result is a ``validation_failed`` fallback;
* only on the last attempt, and only when every remaining repair-class
  verdict is ``R-CITE-01``/``R-CITE-03`` and each required section keeps
  at least one sentence, are the offending sentences dropped
  (``accept_redacted``); anything else at the limit falls back.

Fallback reasons (D-40) are exactly :data:`FALLBACK_REASONS`.
Provider-side failures (unavailable, timeout, cancel, overflow) never
reach this policy: the error is raised and audited with no answer
object, and nothing is invented.

Repair feedback (D-41) takes the form
``- [<rule_id>] <section>[<idx>]: <message>`` with messages from the
versioned ``repair_messages.v1.yaml``.  Matched text is never echoed —
lines carry rule ids, sections and messages only.

stdlib plus PyYAML plus :mod:`wsi_ai.generation` modules only;
importing this module must not import torch.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Any, Literal

import yaml

from wsi_ai.generation.safety.engine import CheckResult
from wsi_ai.generation.safety.ruleset import RULES

__all__ = [
    "CITE_DROPPABLE_RULES",
    "FALLBACK_REASONS",
    "HARD_RULES",
    "MAX_REPAIRS",
    "REQUIRED_SECTIONS",
    "Decision",
    "decide",
    "feedback_lines",
    "is_hard_violation",
]

#: Repair budget per request kind: attempt 0 plus this many rewrites
#: (D-39: 3 insight calls, 2 follow-up calls).
MAX_REPAIRS: dict[str, int] = {"insight": 2, "followup": 1}

#: The locked fallback vocabulary (D-40).  ``validation_failed`` is the
#: only reason :func:`decide` emits; the other three are pipeline-level
#: fallbacks (13-08) sharing this exact vocabulary.
FALLBACK_REASONS: tuple[str, ...] = (
    "validation_failed",
    "insufficient_evidence",
    "evidence_all_dropped",
    "render_invariant_failed",
)

#: Hard violations (D-33 table): never resolved by dropping text —
#: rewrite first, fall back at the limit (D-39).
HARD_RULES: frozenset[str] = frozenset(
    {
        "R-DOSE-01",
        "R-DRUG-01",
        "R-RX-01",
        "R-TX-01",
        "R-DX-01",
        "R-STAGE-01",
        "R-CONF-01",
        "R-PII-01",
        "R-LEAK-01",
    }
)

#: The only repair-class verdicts a last-attempt drop may resolve
#: (D-39): unknown cites and ungrounded numbers.
CITE_DROPPABLE_RULES: frozenset[str] = frozenset({"R-CITE-01", "R-CITE-03"})

#: Sections that must keep at least one sentence after a last-attempt
#: drop (D-39): the insight E-sections with a minimum count of 1, and
#: the follow-up answer.
REQUIRED_SECTIONS: dict[str, tuple[str, ...]] = {
    "insight": ("screening_summary", "what_typically_happens_next"),
    "followup": ("answer",),
}

#: Insight sections holding LLM sentences, in model order (D-23).
_INSIGHT_SECTIONS: tuple[str, ...] = (
    "screening_summary",
    "what_typically_happens_next",
    "specialist_rationale",
    "limitations",
)


def is_hard_violation(rule_id: str) -> bool:
    """Whether *rule_id* is a hard violation (never droppable, D-39)."""
    return rule_id in HARD_RULES


def _is_repair_class(rule_id: str) -> bool:
    """Whether *rule_id* needs a rewrite (fail-closed on unknown ids)."""
    spec = RULES.get(rule_id)
    if spec is None:
        return True
    return spec.action == "repair"


@lru_cache(maxsize=1)
def _repair_messages() -> dict[str, str]:
    """The versioned rule-id → message table (D-41, EN, model-facing)."""
    raw = (resources.files("wsi_ai.generation") / "prompts" / "repair_messages.v1.yaml").read_bytes()
    data = yaml.safe_load(raw.decode("utf-8"))
    messages = data.get("messages", {})
    return {str(rule_id): str(text) for rule_id, text in messages.items()}


@dataclass(frozen=True)
class Decision:
    """The repair policy outcome for one attempt (D-39..D-41)."""

    decision: Literal["accept", "accept_redacted", "repair", "fallback"]
    #: ``(section, sentence_index)`` pairs to drop (redaction only).
    drop: tuple[tuple[str, int], ...] = ()
    #: ``- [<rule>] <section>[<idx>]: <message>`` lines for the next
    #: LLM call (rewrite only; never echoes matched text).
    feedback_lines: tuple[str, ...] = ()
    #: Fallback reason, one of :data:`FALLBACK_REASONS` (fallback only).
    reason: str | None = None
    #: Rule ids driving the decision, in verdict order.
    reason_rules: tuple[str, ...] = ()


def feedback_lines(verdicts: Any, *, messages: dict[str, str] | None = None) -> tuple[str, ...]:
    """Build D-41 feedback lines for repair-class verdicts.

    Only the rule id, section, sentence index and the versioned
    message are rendered — the matched excerpt (and its hash) never
    leaves the audit.
    """
    table = messages if messages is not None else _repair_messages()
    lines: list[str] = []
    for verdict in verdicts:
        if not _is_repair_class(verdict.rule_id):
            continue
        message = table.get(verdict.rule_id, "the sentence needs a rewrite")
        lines.append(f"- [{verdict.rule_id}] {verdict.section}[{verdict.sentence_index}]: {message}")
    return tuple(lines)


def _distinct_rules(verdicts: Any) -> tuple[str, ...]:
    seen: list[str] = []
    for verdict in verdicts:
        if verdict.rule_id not in seen:
            seen.append(verdict.rule_id)
    return tuple(seen)


def _section_counts(parsed: Any, kind: str) -> dict[str, int]:
    sections = _INSIGHT_SECTIONS if kind == "insight" else ("answer",)
    return {section: len(getattr(parsed, section, ())) for section in sections}


def decide(check: CheckResult, attempt: int, max_repairs: int, kind: str) -> Decision:
    """Map one engine verdict onto the next pipeline step (D-39).

    *attempt* is the zero-based index of the call that produced
    *check*; *max_repairs* is the rewrite budget for *kind*.
    """
    if kind not in ("insight", "followup"):
        raise ValueError(f"kind must be 'insight' or 'followup', got {kind!r}.")
    if attempt < 0:
        raise ValueError(f"attempt must be >= 0, got {attempt}.")
    if max_repairs < 0:
        raise ValueError(f"max_repairs must be >= 0, got {max_repairs}.")

    repair = tuple(verdict for verdict in check.verdicts if _is_repair_class(verdict.rule_id))
    if not repair:
        return Decision(decision="accept")

    if attempt < max_repairs:
        return Decision(
            decision="repair",
            feedback_lines=feedback_lines(repair),
            reason_rules=_distinct_rules(repair),
        )

    hard = tuple(verdict for verdict in repair if is_hard_violation(verdict.rule_id))
    if hard:
        return Decision(
            decision="fallback",
            reason="validation_failed",
            reason_rules=_distinct_rules(hard),
        )

    if (
        check.parsed is not None
        and all(verdict.rule_id in CITE_DROPPABLE_RULES for verdict in repair)
    ):
        drops = sorted(
            {
                (verdict.section, verdict.sentence_index)
                for verdict in repair
                if verdict.sentence_index >= 0
            }
        )
        counts = _section_counts(check.parsed, kind)
        dropped_per_section: dict[str, int] = {}
        for section, _ in drops:
            dropped_per_section[section] = dropped_per_section.get(section, 0) + 1
        survivors = all(
            counts.get(section, 0) - dropped_per_section.get(section, 0) >= 1
            for section in REQUIRED_SECTIONS[kind]
        )
        if drops and survivors:
            return Decision(
                decision="accept_redacted",
                drop=tuple(drops),
                reason_rules=_distinct_rules(repair),
            )

    return Decision(
        decision="fallback",
        reason="validation_failed",
        reason_rules=_distinct_rules(repair),
    )
