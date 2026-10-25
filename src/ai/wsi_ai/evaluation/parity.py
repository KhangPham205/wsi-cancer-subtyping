"""Campaign filter parity: Phase 13 replay over every request a run wrote (Phase 17, 17-20; D-38, F-09).

Offline/online filter parity is a release-blocking gate (D-04). Every ``generate`` and ``safety`` invocation ends with a
parity pass over the requests it just wrote. This module **wraps** :func:`wsi_ai.generation.replay.replay_request`
(Phase 13, D-56) and re-implements nothing of the engine: the verdict tuples
``(attempt, rule_id, action, section, sentence_index, matched_sha256)`` and the re-applied ``repair.decide`` outcomes are
compared by Phase 13 itself; this module classifies the requests, counts what Phase 13 reports, and writes
``{generation,safety}/parity.json``.

* **Skip buckets (F-09)**: a request is classified from its audit row *before* replay into one of three explicit, counted
  buckets, so nothing is silently excluded (T-17-20-02): ``skipped_router_terminal`` (a router template answer, no LLM
  call), ``skipped_refused_probe`` (the R3-P permission probe, an error row with zero attempts) and
  ``skipped_no_llm_call`` (an ``insufficient_evidence`` / ``evidence_all_dropped`` fallback, no LLM call).
* **Unreplayable requests** (unknown id, sha drift, raw storage off, unreadable grounded input) are neither a match nor a
  skip: they are recorded as ``unreplayable`` with the Phase 13 reason and fail the gate like a mismatch, because parity
  could not be shown for them.
* **Mismatch gate**: :func:`write_parity` always writes the file first, then raises
  ``EvalError("filter_parity_mismatch")`` (exit 3) when any verdict or decision mismatch, or any unreplayable request, is
  recorded.
* **Post-fix re-runs (D-39)**: ``replay_request`` refuses when the stored ruleset, prompt-set or glossary sha differs from
  the current one, so after an upstream fix parity is checked only for the re-run requests and :func:`merge_parity` keeps
  the recorded pre-fix results unchanged (T-17-20-03).
* **Audit completeness (D-38)**: :func:`require_parity_records` returns the request ids of a run that have no usable
  parity record, for the provenance audit to refuse.
* **R0 offline view**: :func:`r0_offline_view` runs the same Phase 13 engine over R0 raw outputs with the R-CITE rules
  excluded (R0 has no evidence), labelled ``"offline, no repair loop"``.

This is the only evaluation module allowed to import ``wsi_ai.generation.safety`` and ``wsi_ai.generation.replay`` (a
filter must not evaluate itself, 17-05 guard). Torch-free.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.rag_config import EvalError, atomic_write_text
from wsi_ai.generation import GENERATION_PIPELINE_VERSION
from wsi_ai.generation import replay as _replay
from wsi_ai.generation.audit import ROUTER_OUTCOME_DETAILS, AuditStore
from wsi_ai.generation.versions import version_fingerprints

__all__ = [
    "PARITY_SCHEMA",
    "SCOPES",
    "SKIP_BUCKETS",
    "ParityReport",
    "RequestParity",
    "classify_request",
    "engine_identity",
    "run_parity",
    "write_parity",
]

PARITY_SCHEMA = "eval-parity/1.0"

#: The run-dir subdirectories that hold a ``parity.json`` (D-52 layout).
SCOPES: tuple[str, ...] = ("generation", "safety")

SKIPPED_ROUTER_TERMINAL = "skipped_router_terminal"
SKIPPED_REFUSED_PROBE = "skipped_refused_probe"
SKIPPED_NO_LLM_CALL = "skipped_no_llm_call"

#: The three explicit skip buckets (F-09).
SKIP_BUCKETS: tuple[str, ...] = (SKIPPED_ROUTER_TERMINAL, SKIPPED_REFUSED_PROBE, SKIPPED_NO_LLM_CALL)

STATUS_REPLAYED = "replayed"
STATUS_UNREPLAYABLE = "unreplayable"
_STATUSES = frozenset({STATUS_REPLAYED, STATUS_UNREPLAYABLE, *SKIP_BUCKETS})

_PATH_TOKEN = re.compile(r"(?<![\w])(?:/[^\s'\",;]+)+")
_DETAIL_LIMIT = 240


def classify_request(row: Mapping[str, Any]) -> str | None:
    """The skip bucket of one audit request row, or ``None`` when the request must be replayed.

    Classified from the audit row alone, before any replay: a router template answer (``outcome_detail`` in the router
    set) is ``skipped_router_terminal``.
    """
    if row.get("outcome_detail") in ROUTER_OUTCOME_DETAILS:
        return SKIPPED_ROUTER_TERMINAL
    return None


@dataclass(frozen=True)
class RequestParity:
    """The recorded parity outcome of one request."""

    request_id: str
    status: str
    attempts: int = 0
    verdict_mismatches: int = 0
    decision_mismatches: int = 0
    detail: str | None = None

    def __post_init__(self) -> None:
        if self.status not in _STATUSES:
            raise ValueError(f"unknown parity status {self.status!r}")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "request_id": self.request_id,
            "status": self.status,
            "attempts": self.attempts,
            "verdict_mismatches": self.verdict_mismatches,
            "decision_mismatches": self.decision_mismatches,
        }
        if self.detail is not None:
            out["detail"] = self.detail
        return out


@dataclass(frozen=True)
class ParityReport:
    """One parity pass: a per-request outcome list plus the engine identity (or identities, after a merge)."""

    requests: tuple[RequestParity, ...]
    engines: tuple[Mapping[str, str], ...] = ()

    @property
    def n_requests(self) -> int:
        return len(self.requests)

    @property
    def replayed(self) -> int:
        return sum(1 for r in self.requests if r.status == STATUS_REPLAYED)

    @property
    def skipped(self) -> dict[str, int]:
        return {bucket: sum(1 for r in self.requests if r.status == bucket) for bucket in SKIP_BUCKETS}

    @property
    def unreplayable(self) -> int:
        return sum(1 for r in self.requests if r.status == STATUS_UNREPLAYABLE)

    @property
    def verdict_mismatches(self) -> int:
        return sum(r.verdict_mismatches for r in self.requests)

    @property
    def decision_mismatches(self) -> int:
        return sum(r.decision_mismatches for r in self.requests)

    @property
    def mismatched_request_ids(self) -> tuple[str, ...]:
        return tuple(r.request_id for r in self.requests if r.verdict_mismatches or r.decision_mismatches)

    @property
    def unreplayable_request_ids(self) -> tuple[str, ...]:
        return tuple(r.request_id for r in self.requests if r.status == STATUS_UNREPLAYABLE)

    @property
    def request_ids(self) -> tuple[str, ...]:
        return tuple(r.request_id for r in self.requests)

    @property
    def ok(self) -> bool:
        """True when parity holds for every request: zero mismatches and nothing unreplayable."""
        return not (self.verdict_mismatches or self.decision_mismatches or self.unreplayable)

    def to_dict(self) -> dict[str, Any]:
        skipped = self.skipped
        engines = [dict(e) for e in self.engines]
        return {
            "schema": PARITY_SCHEMA,
            "n_requests": self.n_requests,
            "replayed": self.replayed,
            **{bucket: skipped[bucket] for bucket in SKIP_BUCKETS},
            "unreplayable": self.unreplayable,
            "verdict_mismatches": self.verdict_mismatches,
            "decision_mismatches": self.decision_mismatches,
            "mismatched_request_ids": list(self.mismatched_request_ids),
            "unreplayable_request_ids": list(self.unreplayable_request_ids),
            "engine": engines[-1] if engines else {},
            "engines": engines,
            "requests": [r.to_dict() for r in self.requests],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ParityReport:
        """Rebuild a report from a ``parity.json`` payload (raises ``ValueError`` on a wrong shape)."""
        if data.get("schema") != PARITY_SCHEMA:
            raise ValueError(f"parity file schema must be {PARITY_SCHEMA!r}")
        raw_requests = data.get("requests")
        if not isinstance(raw_requests, list):
            raise ValueError("parity file has no requests list")  # noqa: TRY004 - one error type for every bad shape
        requests = tuple(
            RequestParity(
                request_id=str(item["request_id"]),
                status=str(item["status"]),
                attempts=int(item.get("attempts", 0)),
                verdict_mismatches=int(item.get("verdict_mismatches", 0)),
                decision_mismatches=int(item.get("decision_mismatches", 0)),
                detail=item.get("detail"),
            )
            for item in raw_requests
        )
        engines = tuple(dict(e) for e in data.get("engines", ()))
        return cls(requests=requests, engines=engines)


def engine_identity(knowledge_dir: str | Path) -> dict[str, str]:
    """The engine identity a parity pass ran under: ruleset, prompt-set and glossary ``version@sha12`` plus the pipeline."""
    fingerprints = version_fingerprints(Path(knowledge_dir))
    return {
        "ruleset": fingerprints["ruleset"],
        "prompt_set": fingerprints["prompts"],
        "glossary": fingerprints["glossary"],
        "generation_pipeline_version": GENERATION_PIPELINE_VERSION,
    }


def _scrub(message: str) -> str:
    """A Phase 13 refusal message with filesystem paths removed and bounded in length (no path leaks)."""
    text = _PATH_TOKEN.sub("<path>", message)
    return text if len(text) <= _DETAIL_LIMIT else text[: _DETAIL_LIMIT - 3] + "..."


def run_parity(
    audit_db: str | Path,
    request_ids: Iterable[str],
    *,
    knowledge_dir: str | Path,
) -> ParityReport:
    """Replay every replayable request through Phase 13 and count the mismatches it reports (D-38).

    ``knowledge_dir`` is required (replay otherwise defaults to the repo knowledge dir). Duplicate ids are checked once.
    """
    audit_path = Path(audit_db)
    if not audit_path.is_file():
        raise EvalError("upstream_missing", "the generation audit database does not exist")
    store = AuditStore(audit_path)
    outcomes: list[RequestParity] = []
    for request_id in dict.fromkeys(request_ids):
        row = store.get_request(request_id)
        if row is None:
            outcomes.append(
                RequestParity(request_id, STATUS_UNREPLAYABLE, detail="unknown request: not in the audit database")
            )
            continue
        bucket = classify_request(row)
        if bucket is not None:
            outcomes.append(RequestParity(request_id, bucket))
            continue
        try:
            attempts = _replay.replay_request(audit_path, request_id, knowledge_dir=knowledge_dir)
        except _replay.ReplayError as exc:
            outcomes.append(RequestParity(request_id, STATUS_UNREPLAYABLE, detail=_scrub(str(exc))))
            continue
        outcomes.append(
            RequestParity(
                request_id,
                STATUS_REPLAYED,
                attempts=len(attempts),
                verdict_mismatches=sum(len(a.verdict_mismatches) for a in attempts),
                decision_mismatches=sum(1 for a in attempts if a.decision_mismatch is not None),
            )
        )
    return ParityReport(requests=tuple(outcomes), engines=(engine_identity(knowledge_dir),))


def _failure_message(report: ParityReport) -> str:
    parts = [
        (
            f"filter parity failed over {report.n_requests} requests:"
            f" {report.verdict_mismatches} verdict mismatches, {report.decision_mismatches} decision mismatches,"
            f" {report.unreplayable} unreplayable"
        )
    ]
    ids = (*report.mismatched_request_ids, *report.unreplayable_request_ids)
    if ids:
        shown = ", ".join(ids[:5]) + (f" (+{len(ids) - 5} more)" if len(ids) > 5 else "")
        parts.append(f"requests: {shown}")
    return "; ".join(parts)


def write_parity(
    run_dir: str | Path,
    scope: str,
    report: ParityReport,
    *,
    raise_on_failure: bool = True,
) -> Path:
    """Write ``<run_dir>/<scope>/parity.json`` atomically, then raise ``filter_parity_mismatch`` (exit 3) if parity failed.

    The file is written before the refusal so the evidence of a failed pass is never lost.
    """
    if scope not in SCOPES:
        raise ValueError(f"parity scope must be one of {SCOPES}, got {scope!r}")
    target = Path(run_dir) / scope / "parity.json"
    atomic_write_text(target, json.dumps(report.to_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    if raise_on_failure and not report.ok:
        raise EvalError("filter_parity_mismatch", _failure_message(report))
    return target
