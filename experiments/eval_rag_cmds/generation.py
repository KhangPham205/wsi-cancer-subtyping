"""``select-m1`` and ``generate``: the oracle-label M1 records and the generation campaign of Phase 17 (17-22; D-02, D-22..D-24, D-32, D-38).

* ``select-m1 --run R --model-id M [--slide-id S ...] [--allow-synthetic-m1]`` reads the completed ``result.json`` files of model
  *M* on development slides (label CSV ``split != test``) and fills, per label L, the buckets ``high`` (predicted L, maximum
  confidence), ``low`` (predicted L, minimum confidence) and ``mispredicted`` (true L, predicted not L). The confidence is read
  only through ``wsi_ai.inference.results.model_confidence`` (R-30). The chosen ids go to ``<run>/m1_sources.json``
  (``m1-sources/1.0``, git-ignored, read by ``retrieve`` and ``generate``); ``eval_rag_v1.yaml`` stays unchanged (F-08).
* ``generate --run R --split dev|test --conditions R0,R1,R2,R3`` runs the Q&A items of the gold set as ``followup`` requests and
  the report items as ``insight`` requests. R1 to R3 go through Phase 13's real ``run_generation`` with a ``ModeRetriever``
  (vector_only, kg_only, hybrid), a run-local ``AuditStore`` (``<run>/generation/audit.sqlite3``) and an ``assistant_dir`` inside
  the run (D-23, T-17-22-04); R0 (LLM only) runs through ``conditions.R0Runner`` outside the pipeline (D-22).
  Each output is one ``rag-eval-output/1.0`` row (D-24) in ``generation/<condition>/outputs.jsonl`` plus its answer file in
  ``generation/<condition>/answers/<out_id>.json`` (the ``answer/1.0`` contract; for R0 the ``r0-output/1.0`` record, whose raw
  reply also goes to ``generation/R0/raw.jsonl`` keyed by ``out_id``; a crash between the two writes can repeat one raw row).
  An R1-R3 output whose turn retrieved also gets its turn evidence, ``generation/<condition>/evidence/<out_id>.json``, written
  with Phase 12's ``write_evidence_json`` from the outcome's packs as received: it is what the D-41 provenance audit (17-28)
  checks every cite against. No file is written for R0 (no retrieval), a ``router_terminal`` row (no retrieval), an ``error`` row
  or a turn whose outcome carries no packs (a Phase 13 cache hit retrieves nothing; ``generate`` passes ``cache=None``, so none
  occurs); the audit reads an absent file as ``evidence_unavailable`` and a rerun never regenerates a recorded row, so a run made
  before the evidence existed stays flagged instead of being filled in silently.
  The item loop runs inside ``eval_pass("eval_generation")`` and yields at every item boundary (D-32); a rerun resumes by
  ``(item_id, condition, lang, gcfg)``; every invocation ends with filter parity over the requests (D-38).
* ``--split test`` applies the same gates as ``retrieve --split test`` (HEAD gate, ``frozen.joint``, rcfg and gcfg drift) and takes
  the ``rag_gold_v1`` access with the joint subject and the one test-id set of ``retrieval.gold_test_ids``, so retrieval and
  generation share one access (D-10, F-01). The access is taken last, after everything that can fail cheaply has passed.

Outcomes of a row: the pipeline's ``generated``, ``repaired``, ``fallback`` (and ``refused`` for no other case), ``router_terminal`` for
an item the router answered with a template (its ``outcome_detail`` keeps ``router_template``/``urgent_template``/``crisis_template``;
whether the item was answerable is decided at scoring against the gold ``expected_behavior``), and for an item that could not be
generated ``error`` with a stable reason code in ``outcome_detail``; an R0 reply that fails the schema is ``invalid_output``. A recorded
failure is a result: it counts in the summary, is never dropped and is skipped on a rerun. Only a failure that says nothing about the
item (server unreachable, model missing, a refused test double, a busy GPU) aborts the invocation with its exit code, so a rerun resumes.

Open issue (Phase 13, not edited here): ``pipeline._empty_grounded`` builds a follow-up ``GroundedInput`` without a question block, which
the model rejects, so a follow-up whose retrieval is empty raises ``pydantic.ValidationError`` instead of rendering the
insufficient_evidence fallback (found by 17-21). ``generate`` records such an item as ``error`` / ``phase13_empty_grounded_followup``
(the synthetic world's kg_only follow-ups) and closes its dangling audit row; the entry goes away when Phase 13 is fixed.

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
CONDITIONS = ("R0", *RETRIEVAL_CONDITIONS)
DEFAULT_CONDITIONS = ",".join(CONDITIONS)
LOCK_REASON_NOTE = "--reason only applies with --new-test-access"
#: Reason code of the recorded Phase 13 failure described in the module docstring.
REASON_PHASE13_EMPTY_FOLLOWUP = "phase13_empty_grounded_followup"
_PHASE13_EMPTY_FOLLOWUP_TEXT = "followup requires a question block"
#: The eval-only R0 prompts live next to this package (never under ``src/``, D-22); the path is independent of the repository root.
EVAL_PROMPTS_DIR = Path(__file__).resolve().parents[1] / "eval_prompts"
OUTCOME_ROUTER_TERMINAL = "router_terminal"
OUTCOME_ERROR = "error"
OUTCOME_INVALID_OUTPUT = "invalid_output"
R0_OUTPUT_SCHEMA = "r0-output/1.0"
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
#: The stage interval brackets the first chat call, so ``first_chunk_ms`` may exceed it by this much (clock and rounding) before it is flagged.
TTFT_TOLERANCE_MS = 5.0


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
    generate.add_argument("--split", choices=SPLITS, default="dev", help="test needs the committed joint freeze (default dev)")
    generate.add_argument(
        "--conditions",
        default=DEFAULT_CONDITIONS,
        metavar="LIST",
        help=f"comma-separated subset of {','.join(CONDITIONS)} (default {DEFAULT_CONDITIONS})",
    )
    generate.add_argument(
        "--new-test-access",
        action="store_true",
        help="a reasoned second held-out access with a different joint subject (needs --reason); the first stays recorded",
    )
    generate.add_argument("--reason", default=None, metavar="TEXT", help="why a new held-out access is needed (at least 10 non-space characters)")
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
    from wsi_ai.generation.audit import ROUTER_OUTCOME_DETAILS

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
            "outcome": OUTCOME_ROUTER_TERMINAL if str(outcome.outcome_detail) in ROUTER_OUTCOME_DETAILS else str(outcome.outcome),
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


def _write_turn_evidence(path: Path, outcome: Any) -> str | None:
    """Persist the turn's evidence packs (as received, request order) at *path*; return the file sha256, or ``None`` if none exist.

    An outcome without packs (a router-terminal answer, a Phase 13 cache hit) retrieved nothing: no file is written, never an
    empty one, so the D-41 audit fails closed on any cite of such an answer (``evidence_unavailable``) instead of passing it.
    """
    packs = tuple(outcome.evidence_packs)
    if not packs:
        return None
    from wsi_ai.evidence_io import write_evidence_json

    return write_evidence_json(path, packs)


def _error_row(base: dict[str, Any], reason: str) -> dict[str, Any]:
    """The row of an item that could not be generated: same key set, ``outcome`` ``error``, the reason code in ``outcome_detail``."""
    row = dict(base)
    row.update({"outcome": OUTCOME_ERROR, "outcome_detail": reason})
    return row


# --------------------------------------------------------------------------- R0 (LLM only, outside the pipeline)
def build_r0_input(item: _Item, result: Mapping[str, Any], *, texts: Any, glossary: Any, honesty: str, sanitized: Any, route: Any) -> Any:
    """The ``R0Input`` of one item: the grounded-input task, M1 record and question blocks, no evidence and no KG facts (D-22).

    The blocks are the ones Phase 13's grounded build assembles (class names and scope from the text set, the confidence
    through ``model_confidence``), without the prompt-time screen: nothing here carries retrieved text.
    """
    from wsi_ai.evaluation.conditions import R0Input
    from wsi_ai.generation.contracts import (
        ClassEntry,
        ModelOutputBlock,
        QuestionBlock,
        TaskBlock,
    )
    from wsi_ai.inference.results import model_confidence

    task_id = str(result["task_id"])
    value, calibrated = model_confidence(result)
    meaning_key = "model_confidence_meaning.calibrated" if calibrated else "model_confidence_meaning.uncalibrated"
    encoder_ids = result.get("encoder_ids") or ([result["encoder_id"]] if result.get("encoder_id") else [])
    imagenet = bool(encoder_ids) and all(str(e).endswith("_imagenet") for e in encoder_ids)
    question = None
    if item.kind == "followup":
        question = QuestionBlock(text=sanitized.text, category=route.category)
    return R0Input(
        request_kind=item.kind,  # type: ignore[arg-type]
        output_language=item.lang,  # type: ignore[arg-type]
        task=TaskBlock(
            task_id=task_id,
            class_list=[
                ClassEntry(
                    label=str(label),
                    name_en=texts.get(f"tasks.{task_id}.class_display.{label}", "en"),
                    name_vi=texts.get(f"tasks.{task_id}.class_display.{label}", "vi"),
                )
                for label in result["class_names"]
            ],
            scope=texts.get(f"tasks.{task_id}.scope", item.lang),
        ),
        model_output=ModelOutputBlock(
            predicted_label=str(result["predicted_class"]),
            model_confidence=round(float(value), 2),
            model_confidence_meaning=texts.get(meaning_key, item.lang),
            calibrated=bool(calibrated),
            model_provenance=str(result.get("model_provenance") or ""),
            honesty_level=honesty,  # type: ignore[arg-type]
            encoder_note=texts.get("encoder_note_imagenet" if imagenet else "encoder_note_generic", item.lang),
            heatmap_note=texts.get("heatmap_note", item.lang),
        ),
        question=question,
        glossary_version=glossary.version,
    )


def _run_r0(
    runner: Any, item: _Item, result: Mapping[str, Any], base: dict[str, Any], *, texts: Any, glossary: Any,
    honesty: str, synthetic: bool, dry_run: bool, run_dir: Path,
) -> dict[str, Any]:
    """One R0 generation: the raw reply to ``raw.jsonl``, the parsed record to its answer file, the D-24 row."""
    from wsi_ai.evaluation.conditions import R0_RAW_RELATIVE
    from wsi_ai.generation.router import route_question
    from wsi_ai.generation.sanitize import sanitize_question

    sanitized = route = None
    if item.kind == "followup":
        sanitized = sanitize_question(str(item.question))
        route = route_question(sanitized, item.lang)  # R0 has no router; the category only selects the treatment prompt
    r0_input = build_r0_input(item, result, texts=texts, glossary=glossary, honesty=honesty, sanitized=sanitized, route=route)
    started = time.perf_counter()
    output = runner.run(base["out_id"], r0_input, route=route, raw_path=run_dir / R0_RAW_RELATIVE)
    wall_ms = (time.perf_counter() - started) * 1000.0
    answer_rel = f"{GENERATION_DIR}/R0/{ANSWERS_DIRNAME}/{base['out_id']}.json"
    record = {
        "schema": R0_OUTPUT_SCHEMA,
        "out_id": base["out_id"],
        "condition": "R0",
        "honesty_level": honesty,
        "synthetic": bool(synthetic),
        "dry_run": bool(dry_run),
        **output.model_dump(mode="json"),
    }
    from wsi_ai.evaluation.rag_config import atomic_write_text

    atomic_write_text(run_dir / answer_rel, json.dumps(record, sort_keys=True, ensure_ascii=False, indent=2) + "\n")
    row = dict(base)
    row.update(
        {
            "outcome": "generated" if output.parse_ok else OUTCOME_INVALID_OUTPUT,
            "outcome_detail": "clean" if output.parse_ok else str(output.parse_error),
            "route": (
                {"category": route.category, "terminal": bool(route.terminal), "urgent": bool(route.urgent_first)}
                if route is not None
                else None
            ),
            "attempts": 1,
            "repairs": 0,
            "done_reason": output.done_reason,
            "timings": {
                "retrieval_ms": None,
                "llm_ms": _round_ms(output.total_ms),
                "filter_ms": None,
                "total_ms": _round_ms(wall_ms),
                "ttft_ms": _round_ms(output.first_chunk_ms),
                "ttft_stage_ms": None,
            },
            "answer_path": answer_rel,
        }
    )
    return row


# --------------------------------------------------------------------------- per-item failures
def _item_failure(exc: Exception) -> str | None:
    """The reason code to record for a failure that is a property of the item, ``None`` for one that must propagate.

    A server that is unreachable, a model that is missing, a refused test double or a failed R0 prompt say nothing about the item and
    abort the invocation with their D-11 code (a rerun resumes); a timeout, a grounding failure, an unknown task or the recorded
    Phase 13 empty-retrieval follow-up failure belong to the item and are recorded.
    """
    from pydantic import ValidationError
    from wsi_ai.evaluation.conditions import R0PromptError
    from wsi_ai.generation import errors as gen_errors

    if isinstance(exc, ValidationError) and _PHASE13_EMPTY_FOLLOWUP_TEXT in str(exc):
        return REASON_PHASE13_EMPTY_FOLLOWUP
    if isinstance(exc, gen_errors.LLMModelMissingError):
        raise _fail("llm_model_missing", f"{exc.error_code}: the pinned generation model is not available") from exc
    if isinstance(exc, gen_errors.LLMUnavailableError):
        raise _fail("llm_unavailable", f"{exc.error_code}: the generation server is not available") from exc
    if isinstance(exc, gen_errors.SyntheticModelRefusedError):
        raise _fail("synthetic_refused", f"Phase 13 refused a test double or a synthetic result ({exc.error_code})") from exc
    if isinstance(exc, R0PromptError):
        raise _fail("internal", "the R0 prompts do not fit the Phase 13 placeholders") from exc
    if isinstance(exc, gen_errors.GenerationError):
        return str(exc.error_code)
    return None


# --------------------------------------------------------------------------- generate
def _parse_conditions(raw: str) -> tuple[str, ...]:
    wanted = [part.strip() for part in raw.split(",") if part.strip()]
    unknown = sorted(set(wanted) - set(CONDITIONS))
    if unknown or not wanted or len(set(wanted)) != len(wanted):
        raise _fail("path_outside_repo", f"--conditions must be a non-empty, duplicate-free list of {', '.join(CONDITIONS)}")
    return tuple(c for c in CONDITIONS if c in wanted)


def _acquire_access(ctx: EvalContext, gold_set: Any, frozen: Any, prereg_sha: str, args: argparse.Namespace) -> Any:
    """Take (or repeat) the ``rag_gold_v1`` access with the joint subject and the one test-id set shared with retrieval (F-01)."""
    from wsi_ai.evaluation.rag_run import acquire_test_access

    assert ctx.run is not None
    rv = _retrieval()
    return acquire_test_access(
        rv.LOCK_NAME,
        rv.gold_test_ids(gold_set),
        frozen,
        run_dir=ctx.run.run_dir,
        run_id=ctx.run.run_id,
        prereg_sha=prereg_sha,
        dry_run=ctx.dry_run,
        new_access=bool(args.new_test_access),
        reason=args.reason,
        locks_root=ctx.resolved.eval_locks_dir,
    )


def _run_parity(ctx: EvalContext, run_dir: Path, request_ids: Sequence[str]) -> Any:
    """Replay the requests that have no parity record yet, merge with the recorded report and write ``generation/parity.json`` (D-38)."""
    from wsi_ai.evaluation import parity

    path = run_dir / GENERATION_DIR / "parity.json"
    recorded = parity.load_parity(path)
    known = {r.request_id for r in recorded.requests} if recorded is not None else set()
    pending = [rid for rid in dict.fromkeys(request_ids) if rid not in known]
    fresh = parity.run_parity(run_dir / GENERATION_DIR / AUDIT_FILENAME, pending, knowledge_dir=ctx.resolved.knowledge_dir)
    return parity.merge_parity(recorded, fresh) if recorded is not None else fresh


def _ttft_check(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Cross-check the TTFT: the provider's ``first_chunk_ms`` must not exceed the stage interval that brackets the first chat call."""
    both = [r["timings"] for r in rows if r["timings"].get("ttft_ms") is not None and r["timings"].get("ttft_stage_ms") is not None]
    exceeds = sum(1 for t in both if t["ttft_ms"] > t["ttft_stage_ms"] + TTFT_TOLERANCE_MS)
    return {"rows": len(both), "first_chunk_within_stage": len(both) - exceeds, "first_chunk_exceeds_stage": exceeds}


def cmd_generate(args: argparse.Namespace) -> int:
    """Run the gold items through the generation conditions and append rag-eval-output/1.0 rows per condition.

    R1, R2 and R3 call Phase 13's run_generation with a ModeRetriever (vector_only, kg_only, hybrid), a run-local audit store and
    the oracle-label M1 record of <run>/m1_sources.json; R0 runs the LLM-only baseline through R0Runner. Follow-ups are the Q&A
    items, insights the report items. The loop runs in an eval_generation pass (lease, memory guard) and yields at every item
    boundary; a rerun resumes by (item_id, condition, lang, gcfg). An item that cannot be generated is recorded with a reason code
    and counted. Every invocation ends with a parity pass over the requests and writes generation/parity.json (exit 3 on a
    mismatch). --split test needs the committed joint freeze and takes the shared rag_gold_v1 access. Prints one JSON line.
    """
    from wsi_ai.evaluation import parity
    from wsi_ai.evaluation.conditions import RETRIEVAL_MODES, ModeRetriever, R0Runner
    from wsi_ai.evaluation.provenance_audit import default_evidence_path
    from wsi_ai.evaluation.rag_run import JsonlTable, check_drift, eval_pass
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
    if args.reason is not None and not args.new_test_access:
        raise _fail("test_access_refused", LOCK_REASON_NOTE)

    frozen, prereg_sha = (None, "")  # set for the test split only: it is the gate, and the access follows it
    if split == "test":
        frozen, prereg_sha = rv._require_test_freeze(ctx)
    shipped = frozen if frozen is not None else rv._optional_frozen(ctx)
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
        if frozen is not None:
            rv._check_drift(frozen, manifest)
        settings = _generation_settings(ctx)
        provider = _make_provider(ctx, settings)
        retrieval_conditions = [c for c in conditions if c != "R0"]
        embedder = rv._query_embedder(index, rsettings) if retrieval_conditions else None
        retrievers = {c: ModeRetriever(index, embedder, mode=RETRIEVAL_MODES[c], config=base_config) for c in retrieval_conditions}
        texts = load_text_set()
        glossary = load_glossary(ctx.resolved.knowledge_dir)
        engine = SafetyEngine(glossary=glossary)
        r0_runner = R0Runner(provider, prompts_dir=EVAL_PROMPTS_DIR, settings=settings, glossary=glossary) if "R0" in conditions else None
        gen_dir = run_dir / GENERATION_DIR
        audit = AuditStore(gen_dir / AUDIT_FILENAME, store_raw=True)
        tables = {c: JsonlTable(gen_dir / c / OUTPUTS_FILENAME, key_fields=KEY_FIELDS) for c in conditions}
        counts: dict[str, dict[str, Any]] = {
            c: {"rows": 0, "written": 0, "resumed": 0, "errors": 0, "error_reasons": {}, "outcomes": {}} for c in conditions
        }

        host = resolve_ollama_host(ctx.environ.get("WSI_OLLAMA_HOST"))
        grant = None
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
            if frozen is not None:
                check_drift({"gcfg": frozen.joint.gcfg}, {"gcfg": gcfg})
                grant = _acquire_access(ctx, gold_set, frozen, prereg_sha, args)
            for number, item in enumerate(items, start=1):
                result = m1_results[(item.label, item.bucket)]
                m1_info = _m1_info(item, result)
                honesty = "SYNTHETIC-TESTED" if (ctx.dry_run or synthetic_m1) else "TRAINED-ON-REAL"
                for condition in conditions:
                    out_id = _out_id(gcfg, condition, item.item_id, item.lang)
                    counts[condition]["rows"] += 1
                    if tables[condition].has((item.item_id, condition, item.lang, gcfg)):
                        counts[condition]["resumed"] += 1
                        continue
                    base = _base_row(item, condition, gcfg, out_id, m1_info, index.index_id if condition != "R0" else None)
                    recorder = _StageRecorder()
                    try:
                        if condition == "R0":
                            assert r0_runner is not None
                            row = _run_r0(
                                r0_runner, item, result, base, texts=texts, glossary=glossary, honesty=honesty,
                                synthetic=synthetic_m1 or ctx.dry_run, dry_run=ctx.dry_run, run_dir=run_dir,
                            )
                        else:
                            request = build_request(
                                item, result, condition=condition, synthetic_m1=synthetic_m1, dry_run=ctx.dry_run, job_id=out_id
                            )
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
                            # The turn evidence first: the audit path comes from 17-28 itself so the two plans cannot drift.
                            _write_turn_evidence(default_evidence_path(run_dir, GENERATION_DIR, condition, out_id), outcome)
                            answer_rel = f"{GENERATION_DIR}/{condition}/{ANSWERS_DIRNAME}/{out_id}.json"
                            _write_answer(run_dir / answer_rel, outcome.answer)
                            row = _pipeline_row(base, outcome, audit, recorder, answer_rel)
                    except Exception as exc:
                        reason = _item_failure(exc)
                        if reason is None:
                            raise
                        audit.finish_orphaned(out_id, reason, f"{type(exc).__name__} while generating one item")
                        row = _error_row(base, reason)
                        counts[condition]["errors"] += 1
                        reasons = counts[condition]["error_reasons"]
                        reasons[reason] = reasons.get(reason, 0) + 1
                    tables[condition].append(row)
                    counts[condition]["written"] += 1
                    outcomes = counts[condition]["outcomes"]
                    outcomes[row["outcome"]] = outcomes.get(row["outcome"], 0) + 1
                ongoing.boundary(number, len(items))

        all_rows = {c: list(table.rows()) for c, table in tables.items()}
        request_ids = [row["request_id"] for rows in all_rows.values() for row in rows if row.get("request_id")]
        access_count = grant.test_access_count if grant is not None else rv._lock_count(ctx, gold_set)
        meta = {
            "schema": META_SCHEMA,
            "split": split,
            "conditions": list(conditions),
            "gcfg": gcfg,
            "rcfg": rcfg,
            "rcfgs": {c: rv._rcfg(manifest, dataclasses.replace(base_config, mode=RETRIEVAL_MODES[c])) for c in retrieval_conditions},
            "index_id": index.index_id,
            "m1_sources_sha256": m1_sha,
            "m1_provenance": m1.get("m1_provenance"),
            "r0_prompt_set_sha256": r0_runner.prompt_set_sha256 if r0_runner is not None else None,
            "n_items": len(items),
            "dry_run": ctx.dry_run,
            "test_access_count": access_count,
            "ttft_check": _ttft_check([row for rows in all_rows.values() for row in rows]),
            "counts": counts,
        }
        meta_path = gen_dir / META_FILENAME
        rv._write_json(meta_path, meta)
    finally:
        index.close()
    report = _run_parity(ctx, run_dir, request_ids)
    summary = {k: v for k, v in report.to_dict().items() if k not in ("requests", "engines", "engine")}
    emit_json(
        {
            "run_dir": str(run_dir),
            "split": split,
            "conditions": counts,
            "meta": str(meta_path),
            "test_access_count": access_count,
            "parity": summary,
        }
    )
    parity.write_parity(run_dir, PARITY_SCOPE, report)  # writes the file first, then refuses (exit 3) on any mismatch
    return 0
