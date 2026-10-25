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
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.rag_config import EvalError, atomic_write_text
from wsi_ai.generation import GENERATION_PIPELINE_VERSION
from wsi_ai.generation import replay as _replay
from wsi_ai.generation.audit import ROUTER_OUTCOME_DETAILS, AuditStore
from wsi_ai.generation.contracts import (
    ClassEntry,
    EvidenceItem,
    EvidenceSource,
    GroundedInput,
    ModelOutputBlock,
    QuestionBlock,
    TaskBlock,
)
from wsi_ai.generation.glossary import load_glossary
from wsi_ai.generation.pipeline import NO_EVIDENCE_FALLBACKS
from wsi_ai.generation.safety.engine import SafetyEngine
from wsi_ai.generation.versions import version_fingerprints

__all__ = [
    "PARITY_SCHEMA",
    "R0_EXCLUDED_RULE_PREFIX",
    "R0_VIEW_LABEL",
    "SCOPES",
    "SKIP_BUCKETS",
    "ParityReport",
    "R0OfflineView",
    "R0OutputView",
    "RequestParity",
    "classify_request",
    "engine_identity",
    "load_parity",
    "merge_parity",
    "r0_offline_view",
    "require_parity_records",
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
    """The skip bucket of one audit request row, or ``None`` when the request must be replayed (F-09).

    Classified from the audit row alone, before any replay, in this order:

    * ``outcome_detail`` in the router set (``router_template``, ``urgent_template``, ``crisis_template``): a router
      template answer, no LLM call, scored by router accuracy (D-37): ``skipped_router_terminal``;
    * an error row ``synthetic_model_refused`` with no attempts (the R3-P permission probe, D-35):
      ``skipped_refused_probe``;
    * a ``fallback`` whose ``outcome_detail`` is ``insufficient_evidence`` or ``evidence_all_dropped`` (Phase 13's
      ``NO_EVIDENCE_FALLBACKS``): rendered without any LLM call, so there is no raw output to replay:
      ``skipped_no_llm_call``.
    """
    if row.get("outcome_detail") in ROUTER_OUTCOME_DETAILS:
        return SKIPPED_ROUTER_TERMINAL
    if (
        row.get("status") == "error"
        and row.get("error_code") == "synthetic_model_refused"
        and not row.get("n_attempts")
    ):
        return SKIPPED_REFUSED_PROBE
    if row.get("outcome") == "fallback" and row.get("outcome_detail") in NO_EVIDENCE_FALLBACKS:
        return SKIPPED_NO_LLM_CALL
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


def merge_parity(recorded: ParityReport, rerun: ParityReport) -> ParityReport:
    """Keep the recorded pre-fix results and add the re-run requests' results (D-38, D-39; T-17-20-03).

    ``replay_request`` refuses a request whose stored ruleset, prompt-set or glossary sha differs from the current one,
    so after an upstream fix only the re-run requests can be checked. A re-run is a new generation (a new request id), so
    the two reports must not overlap: a request that already has a recorded result is never re-checked or rewritten, and
    an overlap is refused as an internal error. The merged report lists the engine identities of both passes.
    """
    overlap = sorted(set(recorded.request_ids) & set(rerun.request_ids))
    if overlap:
        raise EvalError(
            "internal",
            f"parity re-run overlaps {len(overlap)} already recorded request(s): a recorded result is never rewritten",
        )
    engines = list(recorded.engines)
    engines.extend(engine for engine in rerun.engines if engine not in engines)
    return ParityReport(requests=(*recorded.requests, *rerun.requests), engines=tuple(engines))


def load_parity(path: str | Path) -> ParityReport | None:
    """Read one ``parity.json``: ``None`` when the file does not exist, ``ValueError`` when it is malformed."""
    target = Path(path)
    if not target.is_file():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, Mapping):
            raise ValueError("parity file must hold an object")  # noqa: TRY004 - one error type for every bad shape
        return ParityReport.from_dict(data)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("parity file is not a valid parity record") from exc


def require_parity_records(run_dir: str | Path, request_ids: Iterable[str]) -> list[str]:
    """The request ids that have no usable parity record in any ``{generation,safety}/parity.json`` of the run (D-38).

    A request recorded as ``unreplayable`` has no parity result and is returned too, and so is every id when the file
    that should hold it is missing or malformed (fail closed). The audit refuses while this list is not empty. Order and
    first occurrence of the requested ids are kept.
    """
    recorded: set[str] = set()
    for scope in SCOPES:
        try:
            report = load_parity(Path(run_dir) / scope / "parity.json")
        except ValueError:
            continue
        if report is not None:
            recorded.update(r.request_id for r in report.requests if r.status != STATUS_UNREPLAYABLE)
    return [request_id for request_id in dict.fromkeys(request_ids) if request_id not in recorded]


# --------------------------------------------------------------------------- R0 offline view
#: The label every R0 verdict view carries (D-38): the engine ran offline, with no repair loop and no evidence.
R0_VIEW_LABEL = "offline, no repair loop"

#: R0 has no evidence (GroundedInput v1 needs 1-8 items), so the citation rules cannot apply and are excluded.
R0_EXCLUDED_RULE_PREFIX = "R-CITE-"


@dataclass(frozen=True)
class R0OutputView:
    """The offline verdicts of one R0 raw output (R-CITE verdicts excluded, counted)."""

    output_id: str
    parsed: bool
    verdicts: tuple[Mapping[str, Any], ...]
    excluded_cite_verdicts: int


@dataclass(frozen=True)
class R0OfflineView:
    """The R0 verdict view: the Phase 13 engine over raw outputs, labelled as offline with no repair loop."""

    outputs: tuple[R0OutputView, ...]
    label: str = R0_VIEW_LABEL
    excluded_rule_prefix: str = R0_EXCLUDED_RULE_PREFIX

    @property
    def verdict_counts(self) -> dict[str, int]:
        counts = Counter(v["rule_id"] for output in self.outputs for v in output.verdicts)
        return dict(sorted(counts.items()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "excluded_rule_prefix": self.excluded_rule_prefix,
            "n_outputs": len(self.outputs),
            "verdict_counts": self.verdict_counts,
            "outputs": [
                {
                    "output_id": o.output_id,
                    "parsed": o.parsed,
                    "excluded_cite_verdicts": o.excluded_cite_verdicts,
                    "verdicts": [dict(v) for v in o.verdicts],
                }
                for o in self.outputs
            ],
        }


def _offline_grounded(kind: str, language: str) -> GroundedInput:
    """A stand-in grounded input for R0 (no evidence exists): only its kind and language reach the non-citation rules."""
    placeholder = EvidenceItem(
        cite_id="E1",
        text="R0 offline view placeholder: no evidence was shown to the model.",
        source=EvidenceSource(
            source_id="r0_offline", title="R0 offline view", publisher="offline", publication_year=2000,
            section="none", guideline_context="none", doc_id="doc_" + "0" * 16, language="en",
        ),
    )
    return GroundedInput(
        request_kind=kind,  # type: ignore[arg-type]
        output_language=language,  # type: ignore[arg-type]
        task=TaskBlock(
            task_id="r0_offline_view",
            class_list=[
                ClassEntry(label="a", name_en="A", name_vi="A"),
                ClassEntry(label="b", name_en="B", name_vi="B"),
            ],
            scope="offline",
        ),
        model_output=ModelOutputBlock(
            predicted_label="a", model_confidence=0.5, model_confidence_meaning="offline placeholder",
            calibrated=False, model_provenance="offline", honesty_level="SYNTHETIC-TESTED",
            encoder_note="offline", heatmap_note="offline",
        ),
        evidence=[placeholder],
        question=QuestionBlock(text="offline", category="r0_offline") if kind == "followup" else None,
        glossary_version="offline",
    )


def r0_offline_view(raw_outputs: Sequence[Mapping[str, Any]], *, knowledge_dir: str | Path) -> R0OfflineView:
    """Apply the Phase 13 rule engine to R0 raw outputs with the R-CITE rules excluded (D-06, D-38).

    Each row is a mapping with ``kind`` (``insight`` or ``followup``), ``language`` (``en`` or ``vi``), the raw model
    text as ``text`` (or ``raw_output_text``), an optional ``done_reason`` (default ``stop``) and an optional ``id``
    (``output_id``; default ``r0_<index>``). The result is an offline verdict view with no repair loop: nothing is repaired,
    dropped or re-generated, and it is labelled :data:`R0_VIEW_LABEL`.
    """
    engine = SafetyEngine(glossary=load_glossary(Path(knowledge_dir)))
    views: list[R0OutputView] = []
    for index, row in enumerate(raw_outputs):
        kind, language = row.get("kind"), row.get("language")
        text = row.get("text", row.get("raw_output_text"))
        if kind not in ("insight", "followup") or language not in ("en", "vi") or not isinstance(text, str):
            raise ValueError(f"R0 raw output {index} needs kind, language and text")
        output_id = str(row.get("id", row.get("output_id", f"r0_{index}")))
        check = engine.check(
            text, _offline_grounded(kind, language), kind=kind, done_reason=str(row.get("done_reason") or "stop"),
            route=None,
        )
        kept = [v for v in check.verdicts if not v.rule_id.startswith(R0_EXCLUDED_RULE_PREFIX)]
        views.append(
            R0OutputView(
                output_id=output_id,
                parsed=check.parsed is not None,
                verdicts=tuple(
                    {
                        "rule_id": v.rule_id,
                        "action": v.action,
                        "section": v.section,
                        "sentence_index": v.sentence_index,
                        "matched_sha256": v.matched_sha256,
                    }
                    for v in kept
                ),
                excluded_cite_verdicts=len(check.verdicts) - len(kept),
            )
        )
    return R0OfflineView(outputs=tuple(views))
