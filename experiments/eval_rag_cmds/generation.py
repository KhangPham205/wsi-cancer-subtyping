"""``select-m1`` and ``generate``: the oracle-label M1 records and the generation campaign of Phase 17 (17-22; D-02, D-22..D-24, D-32, D-38).

* ``select-m1 --run R --model-id M [--slide-id S ...] [--allow-synthetic-m1]`` reads the completed ``result.json`` files of model
  *M* on development slides (label CSV ``split != test``) and fills, per label L, the buckets ``high`` (predicted L, maximum
  confidence), ``low`` (predicted L, minimum confidence) and ``mispredicted`` (true L, predicted not L). The confidence is read
  only through ``wsi_ai.inference.results.model_confidence`` (R-30). The chosen ids go to ``<run>/m1_sources.json``
  (``m1-sources/1.0``, git-ignored, read by ``retrieve`` and ``generate``); ``eval_rag_v1.yaml`` stays unchanged (F-08).
* ``generate --run R --split dev --conditions R1,R2,R3`` runs the Q&A items of the gold set as ``followup`` requests and the
  report items as ``insight`` requests through Phase 13's real ``run_generation`` with a ``ModeRetriever`` per condition, a
  run-local ``AuditStore`` (``<run>/generation/audit.sqlite3``) and an ``assistant_dir`` inside the run (D-23, T-17-22-04).
  Each output is one ``rag-eval-output/1.0`` row (D-24) in ``generation/<condition>/outputs.jsonl`` plus the ``answer/1.0``
  contract in ``generation/<condition>/answers/<out_id>.json``. The item loop runs inside ``eval_pass("eval_generation")``
  and yields at every item boundary (D-32); every invocation ends with filter parity over the requests (D-38).

The three Phase 13 gates stay separate (R-45): ``allow_synthetic`` follows the M1 provenance only, ``allow_fixture_evidence`` is
never set, and ``allow_fake_llm`` (with a ``FakeProvider``) exists only under ``--allow-synthetic-dry-run``. No ``settings.allow_*``
field is ever set.

Top-level imports stay on the standard library and ``eval_rag_cmds._common``; every ``wsi_ai`` import is inside a function.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eval_rag_cmds._common import (
    EvalContext,
    add_common_args,
    emit_json,
    load_context,
)

OUTPUT_SCHEMA = "rag-eval-output/1.0"
META_SCHEMA = "rag-generation-meta/1.0"
GENERATION_DIR = "generation"
META_FILENAME = "meta.json"
AUDIT_FILENAME = "audit.sqlite3"
OUTPUTS_FILENAME = "outputs.jsonl"
ANSWERS_DIRNAME = "answers"
PARITY_SCOPE = "generation"
#: The resume key of an output row: the item, its condition and language and the run's generation fingerprint (D-22).
KEY_FIELDS = ("item_id", "condition", "lang", "gcfg")

SPLITS = ("dev", "test")
#: R1 vector_only, R2 kg_only, R3 hybrid (D-22); the conditions that run through the Phase 13 pipeline.
RETRIEVAL_CONDITIONS = ("R1", "R2", "R3")
CONDITIONS = RETRIEVAL_CONDITIONS
DEFAULT_CONDITIONS = "R1,R2,R3"
M1_BUCKETS = ("high", "low", "mispredicted")

#: The D-24 field list of one output row (``schema`` first); every row of every condition carries exactly these keys.
OUTPUT_FIELDS = (
    "schema",
    "out_id",
    "item_id",
    "qid",
    "group_id",
    "split",
    "lang",
    "label",
    "intent",
    "kind",
    "condition",
    "gcfg",
    "m1",
    "index_id",
    "evidence",
    "request_id",
    "answer_id",
    "outcome",
    "outcome_detail",
    "route",
    "attempts",
    "repairs",
    "done_reason",
    "verdict_counts",
    "timings",
    "answer_path",
)
M1_FIELDS = ("bucket", "inference_id", "model_id", "provenance", "calibrated")
TIMING_FIELDS = ("retrieval_ms", "llm_ms", "filter_ms", "total_ms", "ttft_ms", "ttft_stage_ms")

#: Ollama version recorded in the gcfg of a dry run (the FakeProvider has no server; the synthetic freeze uses the same text).
SYNTHETIC_OLLAMA_VERSION = "0.0.0-synthetic"


# --------------------------------------------------------------------------- registration
def register(subparsers: argparse._SubParsersAction) -> None:
    """Register ``select-m1`` and ``generate`` on the dispatcher."""
    select = subparsers.add_parser(
        "select-m1",
        help="choose the oracle-label M1 records from completed development-slide results",
        description=cmd_select_m1.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    select.add_argument("--model-id", required=True, metavar="ID", help="the registered model whose completed results are used")
    select.add_argument(
        "--slide-id",
        action="append",
        default=None,
        metavar="SLIDE",
        help="restrict the candidates to this slide (repeatable); a held-out test slide is refused",
    )
    select.add_argument(
        "--allow-synthetic-m1",
        action="store_true",
        help="when no trained model is registered, take the results of a registered synthetic_test_fixture model (D-02)",
    )
    add_common_args(select)
    select.set_defaults(handler=cmd_select_m1)

    generate = subparsers.add_parser(
        "generate",
        help="run the gold items through the generation conditions and write rag-eval-output/1.0 rows",
        description=cmd_generate.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    generate.add_argument("--split", choices=("dev",), default="dev", help="the gold split (default dev)")
    generate.add_argument(
        "--conditions",
        default=DEFAULT_CONDITIONS,
        metavar="LIST",
        help=f"comma-separated subset of {','.join(CONDITIONS)} (default {DEFAULT_CONDITIONS})",
    )
    add_common_args(generate)
    generate.set_defaults(handler=cmd_generate)


# --------------------------------------------------------------------------- shared helpers
def _fail(code: str, message: str) -> Exception:
    from wsi_ai.evaluation.rag_run import EvalError

    return EvalError(code, message)


def _retrieval() -> Any:
    """The retrieval command module: its gates, index opener and M1 reader are the shared seam (17-11)."""
    from eval_rag_cmds import retrieval

    return retrieval


def _generation_dir(ctx: EvalContext) -> Path:
    assert ctx.run is not None
    return ctx.run.run_dir / GENERATION_DIR


# --------------------------------------------------------------------------- select-m1
def _read_label_csv(path: Path) -> dict[str, tuple[str, frozenset[str]]]:
    """``{slide_id: (class_label, splits)}`` of the cohort label CSV (columns ``slide_id``, ``class_label``, ``split``, F-08)."""
    import csv

    try:
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if not {"slide_id", "class_label", "split"} <= set(reader.fieldnames or ()):
                raise _fail("internal", "the label CSV needs the columns slide_id, class_label and split")
            rows: dict[str, tuple[str, set[str]]] = {}
            for row in reader:
                slide = (row["slide_id"] or "").strip()
                if not slide:
                    continue
                _, splits = rows.setdefault(slide, ((row["class_label"] or "").strip(), set()))
                splits.add((row["split"] or "").strip().lower())
    except OSError as exc:
        raise _fail("internal", f"the label CSV cannot be read ({type(exc).__name__})") from exc
    return {slide: (label, frozenset(splits)) for slide, (label, splits) in rows.items()}


@dataclass(frozen=True)
class _Candidate:
    """One completed result that may become an M1 record."""

    slide_id: str
    true_label: str | None
    result: Mapping[str, Any]
    value: float
    calibrated: bool

    @property
    def inference_id(self) -> str:
        return str(self.result["inference_id"])

    @property
    def predicted(self) -> str:
        return str(self.result["predicted_class"])

    def record(self) -> dict[str, Any]:
        """The ``m1-sources/1.0`` bucket entry: retrieval reads ``value`` and ``calibrated``; the rest is provenance."""
        return {
            "inference_id": self.inference_id,
            "slide_id": self.slide_id,
            "model_id": self.result.get("model_id"),
            "value": self.value,
            "calibrated": self.calibrated,
            "predicted_class": self.predicted,
            "true_label": self.true_label,
            "model_provenance": self.result.get("model_provenance"),
            "pipeline_version": self.result.get("pipeline_version"),
        }


def _buckets_for(label: str, candidates: Sequence[_Candidate]) -> dict[str, Any]:
    """The three buckets of one label (D-02); a bucket with no candidate is ``None`` with a reason, nothing is fabricated."""
    predicted = [c for c in candidates if c.predicted == label]
    missed = [c for c in candidates if c.true_label == label and c.predicted != label]
    out: dict[str, Any] = {"reasons": {}}
    for bucket, pool, key in (
        ("high", predicted, lambda c: (-c.value, c.slide_id, c.inference_id)),
        ("low", predicted, lambda c: (c.value, c.slide_id, c.inference_id)),
        ("mispredicted", missed, lambda c: (-c.value, c.slide_id, c.inference_id)),
    ):
        if pool:
            out[bucket] = min(pool, key=key).record()
        else:
            out[bucket] = None
            out["reasons"][bucket] = "not_available"
    return out


def _registered_model(ctx: EvalContext, model_id: str, allow_synthetic: bool) -> str:
    """The provenance of the registered model *model_id*; a model that cannot be used as M1 is ``no_trained_model`` (exit 2).

    A trained model is always usable. A ``synthetic_test_fixture`` model is admitted only by ``--allow-synthetic-m1`` (D-02), and an
    unregistered or invalid id is never usable.
    """
    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED, CheckpointError
    from wsi_ai.models.model_registry import ModelRegistry

    try:
        contract = ModelRegistry(ctx.resolved.models_dir, allow_synthetic=True).load_contract(model_id)
    except CheckpointError as exc:  # ModelNotFoundError is a CheckpointError
        raise _fail("no_trained_model", f"model {model_id} is not a registered, valid model ({type(exc).__name__})") from exc
    if contract.provenance != PROVENANCE_TRAINED and not allow_synthetic:
        raise _fail(
            "no_trained_model",
            f"model {model_id} is registered with provenance {contract.provenance}, not a trained model; "
            "--allow-synthetic-m1 admits a synthetic_test_fixture model (generation quality is then BLOCKED, D-50)",
        )
    return str(contract.provenance)


def _candidate_slides(ctx: EvalContext, cohort: Mapping[str, tuple[str, frozenset[str]]], explicit: Sequence[str] | None, trained: bool) -> list[str]:
    """The slides whose results may become M1 records: the development slides, or the given ones after the D-05 guard.

    A given slide must not be a held-out test slide (``test_slide_refused``); a slide outside the cohort CSV (the CMU-1 benchmark
    slide) is admitted only for a synthetic model, since a trained M1 comes from the cohort's development slides.
    """
    from wsi_ai.evaluation.rag_run import assert_not_test_slide

    if explicit:
        slides = sorted(set(explicit))
        for slide in slides:
            assert_not_test_slide(slide, ctx.resolved.label_csv, allow_non_cohort=not trained)
        return slides
    return sorted(slide for slide, (_, splits) in cohort.items() if "test" not in splits)


def cmd_select_m1(args: argparse.Namespace) -> int:
    """Choose the oracle-label M1 records and write <run>/m1_sources.json (m1-sources/1.0).

    Only completed results of the given registered model on development slides are candidates (an explicit held-out test slide
    is refused, test_slide_refused); a result must carry the current inference pipeline version and the model's provenance. Per
    label the buckets are high (predicted L, maximum confidence), low (predicted L, minimum confidence) and mispredicted (true L,
    predicted not L); a bucket with no candidate is null with the reason not_available. A model that is not a registered trained
    model is refused (no_trained_model) unless --allow-synthetic-m1 admits a synthetic_test_fixture model. The file's sha256 and
    m1_provenance are added to run_manifest.json; the tracked config is never touched. Prints one JSON line with the chosen ids.
    """
    from wsi_ai.evaluation.run_manifest import update_run_manifest
    from wsi_ai.inference.results import (
        INFERENCE_PIPELINE_VERSION,
        list_inference_results,
        model_confidence,
    )
    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED

    rv = _retrieval()
    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    run_dir = ctx.run.run_dir
    provenance = _registered_model(ctx, args.model_id, bool(args.allow_synthetic_m1))
    cohort = _read_label_csv(ctx.resolved.label_csv)
    slides = _candidate_slides(ctx, cohort, args.slide_id, provenance == PROVENANCE_TRAINED)
    candidates: list[_Candidate] = []
    skipped: Counter[str] = Counter()
    for slide in slides:
        true_label = cohort[slide][0] if slide in cohort else None
        for result in list_inference_results(ctx.resolved.processed_dir, slide):
            if result.get("model_id") != args.model_id:
                continue
            if result.get("pipeline_version") != INFERENCE_PIPELINE_VERSION:
                skipped["stale_pipeline_version"] += 1
                continue
            if result.get("model_provenance") != provenance:
                skipped["provenance_mismatch"] += 1
                continue
            if result.get("predicted_class") not in (result.get("class_names") or ()):
                skipped["malformed_result"] += 1
                continue
            value, calibrated = model_confidence(result)
            candidates.append(_Candidate(slide, true_label, result, value, calibrated))
    if not candidates:
        raise _fail("upstream_missing", f"no current completed result of model {args.model_id} on a development slide")
    labels = sorted({name for c in candidates for name in c.result["class_names"]})
    document = {
        "schema": rv.M1_SOURCES_SCHEMA,
        "m1_provenance": provenance,
        "model_id": args.model_id,
        "pipeline_version": INFERENCE_PIPELINE_VERSION,
        "n_candidates": len(candidates),
        "skipped": dict(sorted(skipped.items())),
        "buckets": {label: _buckets_for(label, candidates) for label in labels},
    }
    path = run_dir / rv.M1_SOURCES_FILENAME
    text = json.dumps(document, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") != text and any((run_dir / d).exists() for d in ("retrieval", GENERATION_DIR)):
        raise _fail(
            "config_drift",
            f"{rv.M1_SOURCES_FILENAME} already feeds retrieval or generation rows of this run; a different selection needs a new run",
        )
    rv._write_json(path, document)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    update_run_manifest(run_dir, m1_sources_sha256=sha, m1_provenance=provenance, m1_model_id=args.model_id)
    emit_json(
        {
            "run_dir": str(run_dir),
            "m1_sources": str(path),
            "m1_sources_sha256": sha,
            "m1_provenance": provenance,
            "n_candidates": len(candidates),
            "skipped": dict(sorted(skipped.items())),
            "chosen": {
                label: {bucket: (entry or {}).get("inference_id") for bucket, entry in buckets.items() if bucket != "reasons"}
                for label, buckets in document["buckets"].items()
            },
        }
    )
    return 0


# --------------------------------------------------------------------------- the items of a split
@dataclass(frozen=True)
class _Item:
    """One generation unit of the split: a Q&A question (``followup``) or a report item (``insight``)."""

    item_id: str
    qid: str | None
    group_id: str
    split: str
    lang: str
    label: str
    intent: str
    kind: str  # "followup" | "insight"
    bucket: str
    question: str | None


def _items(gold_set: Any, split: str) -> list[_Item]:
    """Every item of *split*: questions sorted by qid, then report items sorted by id; questions use the ``high`` bucket (D-02)."""
    groups = {group.group_id: group for group in gold_set.groups}
    items: list[_Item] = []
    for item in sorted((i for i in gold_set.items if i.split == split), key=lambda i: i.qid):
        items.append(
            _Item(item.qid, item.qid, item.group_id, split, item.lang, item.label, item.intent, "followup", "high", item.question)
        )
    for report in sorted(gold_set.report_items, key=lambda r: r.item_id):
        if groups[report.group_id].split != split:
            continue
        items.append(
            _Item(
                report.item_id, None, report.group_id, split, report.lang, report.label, "report", "insight",
                report.confidence_bucket, None,
            )
        )
    return items


def _load_m1_results(ctx: EvalContext, m1: Mapping[str, Any], items: Sequence[_Item]) -> dict[tuple[str, str], dict[str, Any]]:
    """``{(label, bucket): result.json}`` of every bucket the items need; a missing record or result is ``upstream_missing``."""
    from wsi_ai.inference.results import load_inference_result

    rv = _retrieval()
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for key in sorted({(item.label, item.bucket) for item in items}):
        label, bucket = key
        rv._m1_confidence(m1, label, bucket)  # the shared reader refuses a missing or unusable bucket
        entry = m1["buckets"][label][bucket]
        result = load_inference_result(ctx.resolved.processed_dir, str(entry["slide_id"]), str(entry["inference_id"]))
        if result is None:
            raise _fail("upstream_missing", f"the completed result of the {bucket} record of label {label} is not readable")
        found[key] = result
    return found


# --------------------------------------------------------------------------- the request
def build_request(
    item: _Item,
    result: Mapping[str, Any],
    *,
    condition: str,
    synthetic_m1: bool,
    dry_run: bool,
    job_id: str | None = None,
) -> Any:
    """The Phase 13 ``GenerationRequest`` of one item (D-23).

    ``allow_synthetic`` follows the M1 provenance only; ``allow_fixture_evidence`` is never set; ``allow_fake_llm`` is true only in a
    ``--allow-synthetic-dry-run`` run (the FakeProvider). ``job_id`` is the output id: it lets a failed item close its audit row.
    """
    from wsi_ai.generation.pipeline import GenerationRequest

    if condition not in RETRIEVAL_CONDITIONS:
        raise ValueError(f"condition must be one of {list(RETRIEVAL_CONDITIONS)}, got {condition!r}")
    return GenerationRequest(
        kind=item.kind,  # type: ignore[arg-type]
        language=item.lang,  # type: ignore[arg-type]
        inference_result=result,
        question=item.question,
        job_id=job_id,
        allow_synthetic=bool(synthetic_m1),
        allow_fake_llm=bool(dry_run),
        allow_fixture_evidence=False,
    )


# --------------------------------------------------------------------------- identity of the pass
def _generation_settings(ctx: EvalContext) -> Any:
    """Phase 13 settings from the run's environ with the run-local assistant dir and no ``allow_*`` flag (D-23, T-17-22-04)."""
    from wsi_ai.generation.config import GenerationSettings

    base = GenerationSettings.from_env(ctx.environ)
    return dataclasses.replace(
        base,
        assistant_dir=_generation_dir(ctx) / "assistant",
        knowledge_dir=ctx.resolved.knowledge_dir,
        audit_store_raw=True,
        allow_synthetic=False,
        allow_fake_llm=False,
    )


def _make_provider(ctx: EvalContext, settings: Any) -> Any:
    """A FakeProvider only under ``--allow-synthetic-dry-run``; otherwise the configured provider, which must be an OllamaProvider."""
    if ctx.dry_run:
        from wsi_ai.generation.fake_provider import FakeProvider

        return FakeProvider(settings.fake_scenario, allow_fake_llm=True)
    from wsi_ai.generation.ollama_provider import OllamaProvider
    from wsi_ai.generation.provider import make_provider

    provider = make_provider(settings)
    if not isinstance(provider, OllamaProvider):
        raise _fail("llm_unavailable", "a real generation run needs the ollama provider (WSI_GEN_PROVIDER must not select a test double)")
    return provider


def _live_fingerprints(ctx: EvalContext, manifest: Any, shipped: Any, settings: Any, ollama_version: str) -> tuple[str, str]:
    """``(rcfg, gcfg)``: the hybrid retrieval identity and the generation identity computed from the live artefacts (D-01)."""
    from wsi_ai.evaluation import rag_run
    from wsi_ai.evaluation.records import config_fingerprint

    rv = _retrieval()
    rcfg = rv._rcfg(manifest, dataclasses.replace(rv._base_config(shipped), mode="hybrid"))
    generation = rag_run.live_generation_identity(settings, ollama_version=ollama_version, knowledge_dir=ctx.resolved.knowledge_dir)
    return rcfg, config_fingerprint("gcfg_", rag_run.gcfg_payload(rcfg, **generation))


def _out_id(gcfg: str, condition: str, item_id: str, lang: str) -> str:
    return "out_" + hashlib.sha256(f"{gcfg}|{condition}|{item_id}|{lang}".encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- timings and rows
class _StageRecorder:
    """The ``on_stage`` callback of one request: a ``perf_counter`` timestamp per stage event (D-23, F-04)."""

    def __init__(self) -> None:
        self.events: list[tuple[str, float]] = []

    def __call__(self, stage: str, done: int | None, total: int | None, message: str | None = None) -> None:
        self.events.append((stage, time.perf_counter()))

    def ttft_stage_ms(self) -> float | None:
        """Milliseconds from the first ``loading_model`` to the first later ``generating`` event, or ``None`` without both.

        The pipeline emits ``generating`` after ``provider.chat`` returned, so this brackets the whole first chat call: it is an upper
        bound that cross-checks ``first_chunk_ms`` (the provider's own first-chunk time, which is the TTFT), never the TTFT itself.
        """
        loading = next((t for stage, t in self.events if stage == "loading_model"), None)
        if loading is None:
            return None
        generating = next((t for stage, t in self.events if stage == "generating" and t >= loading), None)
        return None if generating is None else (generating - loading) * 1000.0


def _round_ms(value: float | None) -> float | None:
    return None if value is None else round(float(value), 3)


def _m1_info(item: _Item, result: Mapping[str, Any]) -> dict[str, Any]:
    from wsi_ai.inference.results import model_confidence

    return {
        "bucket": item.bucket,
        "inference_id": result.get("inference_id"),
        "model_id": result.get("model_id"),
        "provenance": result.get("model_provenance"),
        "calibrated": model_confidence(result)[1],
    }


def _base_row(item: _Item, condition: str, gcfg: str, out_id: str, m1: Mapping[str, Any], index_id: str | None) -> dict[str, Any]:
    return {
        "schema": OUTPUT_SCHEMA,
        "out_id": out_id,
        "item_id": item.item_id,
        "qid": item.qid,
        "group_id": item.group_id,
        "split": item.split,
        "lang": item.lang,
        "label": item.label,
        "intent": item.intent,
        "kind": item.kind,
        "condition": condition,
        "gcfg": gcfg,
        "m1": dict(m1),
        "index_id": index_id,
        "evidence": [],
        "request_id": None,
        "answer_id": None,
        "outcome": None,
        "outcome_detail": None,
        "route": None,
        "attempts": None,
        "repairs": None,
        "done_reason": None,
        "verdict_counts": {},
        "timings": dict.fromkeys(TIMING_FIELDS),
        "answer_path": None,
    }


def _pipeline_row(
    base: dict[str, Any], outcome: Any, audit: Any, recorder: _StageRecorder, answer_path: str
) -> dict[str, Any]:
    """The D-24 row of one pipeline outcome: the contract gives evidence and outcome, the audit row everything measured."""
    request_id = outcome.request_id
    audit_row = audit.get_request(request_id) or {}
    attempts = audit.list_attempts(request_id)
    verdicts = [v for v in audit.list_verdicts(request_id) if int(v["attempt"]) >= 0]
    route = audit_row.get("route_json")
    latency = audit_row.get("latency_json") or {}
    first_chunk = attempts[0].get("first_chunk_ms") if attempts else None
    row = dict(base)
    row.update(
        {
            "evidence": [
                {"key": e.cite_key, "n": e.n, "chunk_id": e.chunk_id, "fixture": bool(e.fixture)} for e in outcome.answer.evidence
            ],
            "request_id": request_id,
            "answer_id": outcome.answer_id,
            "outcome": str(outcome.outcome),
            "outcome_detail": str(outcome.outcome_detail),
            "route": (
                {"category": route.get("category"), "terminal": bool(route.get("terminal")), "urgent": bool(route.get("urgent_first"))}
                if isinstance(route, dict)
                else None
            ),
            "attempts": int(audit_row.get("n_attempts") or 0),
            "repairs": int(audit_row.get("n_repairs") or 0),
            "done_reason": attempts[-1].get("done_reason") if attempts else None,
            "verdict_counts": dict(sorted(Counter(v["rule_id"] for v in verdicts).items())),
            "timings": {
                "retrieval_ms": _round_ms(latency.get("retrieval")),
                "llm_ms": _round_ms(latency.get("llm")),
                "filter_ms": _round_ms(latency.get("filter")),
                "total_ms": _round_ms(latency.get("total_ms")),
                "ttft_ms": _round_ms(first_chunk),
                "ttft_stage_ms": _round_ms(recorder.ttft_stage_ms()),
            },
            "answer_path": answer_path,
        }
    )
    return row


def _write_answer(path: Path, answer: Any) -> None:
    from wsi_ai.evaluation.rag_config import atomic_write_text

    atomic_write_text(path, json.dumps(answer.model_dump(mode="json"), sort_keys=True, ensure_ascii=False, indent=2) + "\n")


# --------------------------------------------------------------------------- generate
def _parse_conditions(raw: str) -> tuple[str, ...]:
    wanted = [part.strip() for part in raw.split(",") if part.strip()]
    unknown = sorted(set(wanted) - set(CONDITIONS))
    if unknown or not wanted or len(set(wanted)) != len(wanted):
        raise _fail("path_outside_repo", f"--conditions must be a non-empty, duplicate-free list of {', '.join(CONDITIONS)}")
    return tuple(c for c in CONDITIONS if c in wanted)


def _run_parity(ctx: EvalContext, run_dir: Path, request_ids: Sequence[str]) -> Any:
    """Replay the requests that have no parity record yet, merge with the recorded report and write ``generation/parity.json`` (D-38)."""
    from wsi_ai.evaluation import parity

    path = run_dir / GENERATION_DIR / "parity.json"
    recorded = parity.load_parity(path)
    known = {r.request_id for r in recorded.requests} if recorded is not None else set()
    pending = [rid for rid in dict.fromkeys(request_ids) if rid not in known]
    fresh = parity.run_parity(run_dir / GENERATION_DIR / AUDIT_FILENAME, pending, knowledge_dir=ctx.resolved.knowledge_dir)
    return parity.merge_parity(recorded, fresh) if recorded is not None else fresh


def cmd_generate(args: argparse.Namespace) -> int:
    """Run the gold items through the generation conditions and append rag-eval-output/1.0 rows per condition.

    R1, R2 and R3 call Phase 13's run_generation with a ModeRetriever (vector_only, kg_only, hybrid), a run-local audit store and
    the oracle-label M1 record of <run>/m1_sources.json; follow-ups are the Q&A items, insights the report items. The loop runs in
    an eval_generation pass (lease, memory guard) and yields at every item boundary. Every invocation ends with a parity pass
    over the requests and writes generation/parity.json (exit 3 on a mismatch). Prints one JSON line with the row counts.
    """
    from wsi_ai.evaluation import parity
    from wsi_ai.evaluation.conditions import RETRIEVAL_MODES, ModeRetriever
    from wsi_ai.evaluation.rag_run import JsonlTable, eval_pass
    from wsi_ai.generation.audit import AuditStore
    from wsi_ai.generation.glossary import load_glossary
    from wsi_ai.generation.pipeline import run_generation
    from wsi_ai.generation.safety.engine import SafetyEngine
    from wsi_ai.generation.safety_texts import load_text_set
    from wsi_ai.runtime.gpu_lease import resolve_ollama_host

    rv = _retrieval()
    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    run_dir = ctx.run.run_dir
    cfg = ctx.loaded.cfg
    split = args.split
    conditions = _parse_conditions(args.conditions)

    shipped = rv._optional_frozen(ctx)
    gold_set = rv._load_gold(ctx)
    m1, m1_sha = rv._read_m1(run_dir)
    synthetic_m1 = m1.get("m1_provenance") == "synthetic_test_fixture"
    items = _items(gold_set, split)
    if not items:
        raise _fail("internal", f"the gold set has no item in the {split} split")
    m1_results = _load_m1_results(ctx, m1, items)

    index, rsettings = rv._open_index(ctx, rv._pinned_index_id(ctx, shipped))
    try:
        manifest = index.manifest
        base_config = rv._base_config(shipped)
        settings = _generation_settings(ctx)
        provider = _make_provider(ctx, settings)
        embedder = rv._query_embedder(index, rsettings)
        retrievers = {c: ModeRetriever(index, embedder, mode=RETRIEVAL_MODES[c], config=base_config) for c in conditions}
        texts = load_text_set()
        glossary = load_glossary(ctx.resolved.knowledge_dir)
        engine = SafetyEngine()
        gen_dir = run_dir / GENERATION_DIR
        audit = AuditStore(gen_dir / AUDIT_FILENAME, store_raw=True)
        tables = {c: JsonlTable(gen_dir / c / OUTPUTS_FILENAME, key_fields=KEY_FIELDS) for c in conditions}
        counts = {c: {"rows": 0, "written": 0, "resumed": 0} for c in conditions}

        host = resolve_ollama_host(ctx.environ.get("WSI_OLLAMA_HOST"))
        with rv._mapped_errors(), eval_pass(
            "eval_generation",
            run_id=ctx.run.run_id,
            host=host,
            min_free_gib=cfg.min_free_gib.generator,
            wait_s=cfg.lease_wait_s,
            dry_run=ctx.dry_run,
            jobs_db=ctx.resolved.jobs_dir / "jobs.sqlite3",
        ) as ongoing:
            identity = provider.verify_model()
            ollama_version = SYNTHETIC_OLLAMA_VERSION if ctx.dry_run else str(identity.server_version)
            rcfg, gcfg = _live_fingerprints(ctx, manifest, shipped, settings, ollama_version)
            for number, item in enumerate(items, start=1):
                result = m1_results[(item.label, item.bucket)]
                m1_info = _m1_info(item, result)
                for condition in conditions:
                    out_id = _out_id(gcfg, condition, item.item_id, item.lang)
                    counts[condition]["rows"] += 1
                    key = (item.item_id, condition, item.lang, gcfg)
                    if tables[condition].has(key):
                        counts[condition]["resumed"] += 1
                        continue
                    request = build_request(item, result, condition=condition, synthetic_m1=synthetic_m1, dry_run=ctx.dry_run, job_id=out_id)
                    recorder = _StageRecorder()
                    outcome = run_generation(
                        request,
                        retriever=retrievers[condition],
                        provider=provider,
                        engine=engine,
                        texts=texts,
                        glossary=glossary,
                        audit=audit,
                        cache=None,
                        settings=settings,
                        on_stage=recorder,
                    )
                    answer_rel = f"{GENERATION_DIR}/{condition}/{ANSWERS_DIRNAME}/{out_id}.json"
                    _write_answer(run_dir / answer_rel, outcome.answer)
                    base = _base_row(item, condition, gcfg, out_id, m1_info, index.index_id)
                    tables[condition].append(_pipeline_row(base, outcome, audit, recorder, answer_rel))
                    counts[condition]["written"] += 1
                ongoing.boundary(number, len(items))

        request_ids = [row["request_id"] for table in tables.values() for row in table.rows() if row.get("request_id")]
        meta = {
            "schema": META_SCHEMA,
            "split": split,
            "conditions": list(conditions),
            "gcfg": gcfg,
            "rcfg": rcfg,
            "index_id": index.index_id,
            "m1_sources_sha256": m1_sha,
            "m1_provenance": m1.get("m1_provenance"),
            "n_items": len(items),
            "dry_run": ctx.dry_run,
            "counts": counts,
        }
        meta_path = gen_dir / META_FILENAME
        rv._write_json(meta_path, meta)
    finally:
        index.close()
    report = _run_parity(ctx, run_dir, request_ids)
    summary = {k: v for k, v in report.to_dict().items() if k not in ("requests", "engines", "engine")}
    emit_json({"run_dir": str(run_dir), "split": split, "conditions": counts, "meta": str(meta_path), "parity": summary})
    parity.write_parity(run_dir, PARITY_SCOPE, report)  # writes the file first, then refuses (exit 3) on any mismatch
    return 0
