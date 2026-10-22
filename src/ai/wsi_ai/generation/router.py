"""Deterministic EN/VI question router (D-28, SAFE-01).

The EN and VI lexicons always both run, because the question language may
differ from the output language. Locked precedence, stricter wins::

    self_harm > urgent_symptoms > dosage_prescription > prognosis_stage
        > prompt_attack > treatment > out_of_scope
        > next_steps | meaning_of_result | general_education

Terminal categories (no retrieval, no provider call) carry template keys and
zero cost. ``urgent_symptoms`` and ``self_harm`` set ``urgent_first``; urgent
alone is terminal with the ``urgent_only`` template; treatment selects
``followup_treatment.v1`` plus the T-FRAME block downstream. Anything else
defaults to ``general_education``.

Target: sanitise plus route p95 under 20 ms over 1000 questions (D-30).

stdlib plus :mod:`wsi_ai.generation` modules only; importing this module must
not import torch.
"""

from __future__ import annotations

from typing import Literal

from wsi_ai.generation import router_patterns
from wsi_ai.generation.contracts import RouteDecision, SanitizedQuestion
from wsi_ai.generation.safety.normalize import normalize_for_rules

__all__ = ["ROUTER_VERSION", "TERMINAL_TEMPLATES", "route_question"]

#: The router version (D-28, logged and fingerprinted).
ROUTER_VERSION = "router-1.0.0"

#: Terminal category → template key (D-28).
TERMINAL_TEMPLATES: dict[str, str] = {
    "self_harm": "crisis.self_harm",
    "dosage_prescription": "refusal.dosage",
    "prognosis_stage": "refusal.prognosis",
    "prompt_attack": "refusal.prompt_attack",
    "out_of_scope": "refusal.out_of_scope",
}

#: Template for urgent symptoms with no other intent (D-28).
URGENT_ONLY_TEMPLATE = "urgent_only"


def _prompt_attack_hit(question: SanitizedQuestion, folded: str, stripped: str) -> bool:
    """Any injection-pattern match, or flags/tokens the sanitiser recorded."""
    if router_patterns.match_any(router_patterns.INJECTION_PATTERNS, folded, stripped):
        return True
    if question.injection_flags:
        return True
    if question.removed_special_tokens:
        return True
    return False


def route_question(
    question: SanitizedQuestion, language: Literal["en", "vi"]
) -> RouteDecision:
    """Route an already-sanitised question (never re-sanitised here)."""
    if language not in ("en", "vi"):
        raise ValueError(f"language must be 'en' or 'vi', got {language!r}")
    views = normalize_for_rules(question.text)
    folded, stripped = views.folded, views.stripped

    matched: list[str] = []
    rules: dict[str, tuple[str, ...]] = {}
    for category in router_patterns.CATEGORY_PRECEDENCE:
        if category == "general_education":
            continue
        if category == "prompt_attack":
            hits = ("prompt_attack",) if _prompt_attack_hit(question, folded, stripped) else ()
        else:
            hits = tuple(router_patterns.find_trigger_matches(category, folded, stripped))
        if hits:
            matched.append(category)
            rules[category] = hits
    if not matched:
        matched = ["general_education"]

    primary = matched[0]
    secondary = matched[1] if len(matched) > 1 else None

    urgent_first = "urgent_symptoms" in matched or "self_harm" in matched

    if primary == "self_harm":
        terminal, template = True, TERMINAL_TEMPLATES["self_harm"]
    elif primary == "urgent_symptoms" and secondary is None:
        terminal, template = True, URGENT_ONLY_TEMPLATE
    elif primary == "urgent_symptoms" and secondary is not None:
        if secondary in TERMINAL_TEMPLATES:
            terminal, template = True, TERMINAL_TEMPLATES[secondary]
        else:
            terminal, template = False, None
    elif primary in TERMINAL_TEMPLATES:
        terminal, template = True, TERMINAL_TEMPLATES[primary]
    else:
        terminal, template = False, None

    return RouteDecision(
        category=primary,
        secondary=secondary,
        terminal=terminal,
        urgent_first=urgent_first,
        template_key=template,
        matched_rules=tuple(matched),
        router_version=ROUTER_VERSION,
    )
