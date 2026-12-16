"""Offline replay parity over stored generations (D-56, SAFE-05).

:func:`replay_request` re-parses every stored raw attempt against the
stored grounded input with the current engine and checks both parities
with zero mismatches: verdict tuples ``(attempt, rule_id, action,
section, sentence_index, matched_sha256)`` against ``filter_verdicts``
for non-negative attempts, and re-applied ``repair.decide`` outcomes
(with the stored attempt index and the ``params_json`` max repairs)
against the attempt ``verdict`` plus decision JSON.  It refuses loudly on
ruleset, prompt-set, or glossary sha drift, on disabled raw storage, and
on unknown requests — a stored generation either re-validates exactly
under the current engine or is reported as unreplayable.  Phase 17 wraps
this function rather than re-implementing it.

Raw LLM text is read here and only here (plus the audit writer): replay
is an offline operator tool, never an API read path.

Only stdlib plus the D-02 allowlisted leaf modules; importing this module
must not import torch, and it never imports ``wsi_ai.retrieval``.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from wsi_ai.generation.audit import AuditStore, map_decision_to_verdict
from wsi_ai.generation.contracts import GroundedInput, RouteDecision
from wsi_ai.generation.glossary import load_glossary
from wsi_ai.generation.prompt_builder import PROMPT_SET_SHA256
from wsi_ai.generation.safety.engine import SafetyEngine
from wsi_ai.generation.safety.repair import MAX_REPAIRS, decide
from wsi_ai.generation.safety.ruleset import RULESET_SHA256
from wsi_ai.runtime import paths

__all__ = [
    "AttemptReplay",
    "ReplayError",
    "replay_request",
]


class ReplayError(ValueError):
    """A stored generation cannot be replayed (drift, raw off, or unknown)."""


@dataclass(frozen=True)
class AttemptReplay:
    """The replay report for one stored attempt (D-56).

    Empty ``verdict_mismatches`` and a None ``decision_mismatch`` mean the
    attempt re-validates exactly under the current engine.
    """

    attempt: int
    n_stored_verdicts: int
    n_recomputed_verdicts: int
    verdict_mismatches: tuple[str, ...] = ()
    decision_mismatch: str | None = None


def _drift_check(stored: Any, current: str, name: str) -> None:
    if stored is not None and stored != current:
        raise ReplayError(
            f"{name} sha drift: the stored generation was checked under another version"
            f" (stored {stored!r} != current {current!r})."
        )


def _max_repairs_for(params: Any, kind: str) -> int:
    if isinstance(params, Mapping):
        section = params.get("max_repairs")
        if isinstance(section, Mapping):
            key = "report" if kind == "insight" else "followup"
            value = section.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                return value
    return MAX_REPAIRS[kind]


def replay_request(
    audit_db: str | Path,
    request_id: str,
    *,
    knowledge_dir: str | Path | None = None,
) -> list[AttemptReplay]:
    """Re-parse every stored raw attempt of *request_id* (D-56).

    Returns one :class:`AttemptReplay` per non-negative attempt, in attempt
    order.  A request with no attempts (a router answer) replays to ``[]``.
    Raises :class:`ReplayError` on sha drift, disabled raw storage, an
    unreadable grounded input, or an unknown request.
    """
    store = AuditStore(audit_db)
    record = store.get_request(request_id)
    if record is None:
        raise ReplayError(f"unknown request {request_id!r}.")
    resolved_knowledge = Path(knowledge_dir) if knowledge_dir is not None else paths.repo_root() / "knowledge"
    try:
        glossary = load_glossary(resolved_knowledge)
    except Exception as exc:
        raise ReplayError(f"current glossary is not loadable: {exc}.") from exc
    _drift_check(record.get("ruleset_sha256"), RULESET_SHA256, "ruleset")
    _drift_check(record.get("prompt_set_sha256"), PROMPT_SET_SHA256, "prompt-set")
    _drift_check(record.get("glossary_sha256"), glossary.sha256, "glossary")

    kind = record.get("kind")
    if kind not in ("insight", "followup"):
        raise ReplayError(f"request {request_id!r} has kind {kind!r}.")
    grounded_raw = record.get("grounded_input_json")
    if grounded_raw is None:
        attempts = store.list_attempts(request_id)
        if attempts:
            raise ReplayError(f"request {request_id!r} stores attempts but no grounded input.")
        return []
    try:
        grounded = GroundedInput.model_validate(grounded_raw)
    except Exception as exc:
        raise ReplayError(f"request {request_id!r} stores an invalid grounded input: {exc}.") from exc
    route_raw = record.get("route_json")
    route = None
    if route_raw is not None:
        try:
            route = RouteDecision.model_validate(route_raw)
        except Exception as exc:
            raise ReplayError(f"request {request_id!r} stores an invalid route: {exc}.") from exc
    max_repairs = _max_repairs_for(record.get("params_json"), kind)
    engine = SafetyEngine(glossary=glossary)

    reports: list[AttemptReplay] = []
    for row in store.list_attempts(request_id):
        attempt = int(row["attempt"])
        raw = row.get("raw_output_text")
        if raw is None:
            raise ReplayError(
                f"request {request_id!r} attempt {attempt} stores no raw output"
                " (raw storage was off)."
            )
        check = engine.check(
            raw, grounded, kind=kind, done_reason=row.get("done_reason") or "stop", route=route
        )
        stored = store.list_verdicts(request_id, attempt)
        stored_tuples = tuple(
            (attempt, item["rule_id"], item["action"], item["section"],
             item["sentence_index"], item["matched_sha256"])
            for item in stored
        )
        recomputed_tuples = tuple(
            (attempt, verdict.rule_id, verdict.action, verdict.section,
             verdict.sentence_index, verdict.matched_sha256)
            for verdict in check.verdicts
        )
        mismatches = _diff_tuples(stored_tuples, recomputed_tuples)
        stored_decision = row.get("decision_json")
        short_circuit = isinstance(stored_decision, Mapping) and stored_decision.get("short_circuit") == "identical_repair_turn"
        # 21-02: the pipeline took the terminal decision early because the next repair turn would have been identical.
        decision = decide(check, max_repairs if short_circuit else attempt, max_repairs, kind)
        decision_mismatch = _check_decision(row, decision, check.verdicts)
        reports.append(
            AttemptReplay(
                attempt=attempt,
                n_stored_verdicts=len(stored_tuples),
                n_recomputed_verdicts=len(recomputed_tuples),
                verdict_mismatches=mismatches,
                decision_mismatch=decision_mismatch,
            )
        )
    return reports


def _diff_tuples(
    stored: tuple[tuple[Any, ...], ...], recomputed: tuple[tuple[Any, ...], ...]
) -> tuple[str, ...]:
    """Human-readable symmetric difference of two verdict-tuple multisets."""
    missing = list((Counter(stored) - Counter(recomputed)).elements())
    extra = list((Counter(recomputed) - Counter(stored)).elements())
    lines = [f"stored verdict not recomputed: {item!r}" for item in missing]
    lines += [f"recomputed verdict not stored: {item!r}" for item in extra]
    return tuple(lines)


def _check_decision(row: Mapping[str, Any], decision: Any, verdicts: Any) -> str | None:
    """Compare a re-applied decision against the stored verdict/decision JSON."""
    stored_verdict = row.get("verdict")
    stored_decision = row.get("decision_json")
    expected_verdict = map_decision_to_verdict(decision.decision, verdicts)
    if stored_verdict != expected_verdict:
        return f"verdict {stored_verdict!r} != re-applied {expected_verdict!r}"
    if not isinstance(stored_decision, Mapping):
        return "no stored decision JSON"
    if stored_decision.get("kind") != decision.decision:
        return f"decision {stored_decision.get('kind')!r} != re-applied {decision.decision!r}"
    stored_drop = stored_decision.get("drop", [])
    if [list(part) for part in stored_drop] != [list(part) for part in decision.drop]:
        return f"drop {stored_drop!r} != re-applied {list(decision.drop)!r}"
    if list(stored_decision.get("reason_rules", [])) != list(decision.reason_rules):
        return (
            f"reason_rules {stored_decision.get('reason_rules')!r}"
            f" != re-applied {list(decision.reason_rules)!r}"
        )
    return None
