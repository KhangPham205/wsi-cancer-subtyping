"""``nli`` and ``score-generation``: the evaluator and scoring commands of Phase 17 (17-23; D-26..D-29, D-31, D-32, D-50, EVR-02).

* ``nli --run R --split dev|test`` is the CPU NLI pass. It is its own process (normally ``"$EPY" eval_rag.py nli``): it sets
  ``CUDA_VISIBLE_DEVICES=''`` before anything can import torch, holds the lease through ``eval_pass("eval_nli_cpu")`` and
  requires ``/api/ps`` to list no loaded model after the unload (``gpu_busy``, exit 5, otherwise: two models are never co-resident,
  D-32). Without transformers and torch it exits 4 ``nli_runtime_missing`` naming the interpreter, before the run is even read.
  For every scored output of the split it builds the D-29 pairs (each cited chunk, each concatenation that fits, the ALCE
  leave-one-out sets, every member of P(item), and the nugget pairs) with Phase 17's own metric functions, so the pairs scored are
  exactly the pairs the metrics read. Only pairs absent from ``judgments/nli/cache.jsonl`` reach the scorer; ``StubNliScorer`` is
  used only under ``--allow-synthetic-dry-run``, the pinned ``MDebertaNliScorer`` otherwise. It writes the per-unit verdicts to
  ``judgments/nli/support_<cond>.jsonl`` and ``judgments/nli/nugget_<cond>.jsonl`` and the identity of the scorer to
  ``judgments/nli/meta.json``.
* ``score-generation --run R --split dev|test`` computes the D-26 metrics of the split from the generation outputs, their
  ``answer/1.0`` files and turn evidence, the NLI cache and the run-local audit, averages item scores to ``group_id`` first (D-27)
  and writes ``generation/metrics.json`` through ``records.write_metrics_file``: ``metric-record/1.0`` rows (family
  ``generation_quality``) per condition and language (``en``, ``vi``, ``all``) plus the blocks listed in :func:`cmd_score_generation`.
  It needs no GPU, no Ollama and no transformers: the scorer it hands to the metric functions is a cache reader that refuses
  (``upstream_missing``) a pair the NLI pass never scored.

P(item) is the fixed premise set of D-26: the frozen R3 top-10 after provenance (``retrieval/R3/results.jsonl``, rows with the R3
fingerprint of the retrieval meta) united with the chunks that are span-relevant to a gold nugget of the item, identical for every
condition. Outputs the router answered with a template and outputs that failed are counted and kept out of the metrics (D-22).

With ``m1_provenance == synthetic_test_fixture`` every generation_quality row is BLOCKED with the reason ``no_trained_model`` and no
value (D-02, D-50): the metrics are never computed from a synthetic M1. The language-adherence thresholds do not depend on M1
quality, so a dev run proposes ``t_vi`` and ``t_en`` (``language_adherence.thresholds_proposed``, read by ``freeze --stage joint``)
in every case; a test run reads them from ``frozen.joint.language_adherence_thresholds``.

Top-level imports stay on the standard library and ``eval_rag_cmds``; every ``wsi_ai`` import is inside a function.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from eval_rag_cmds import generation as gen
from eval_rag_cmds._common import (
    EvalContext,
    add_common_args,
    emit_json,
    load_context,
)

SPLITS = ("dev", "test")
CONDITIONS = gen.CONDITIONS
GENERATION_DIR = gen.GENERATION_DIR
METRICS_FILENAME = "metrics.json"
JUDGMENTS_DIR = "judgments"
NLI_DIR = "nli"
NLI_CACHE_FILENAME = "cache.jsonl"
NLI_META_FILENAME = "meta.json"
NLI_META_SCHEMA = "rag-nli-meta/1.0"
LANGS = ("all", "en", "vi")
DEV_LABEL = "dev (used for decisions)"
DRY_NOTE = "synthetic world, never publishable"
CROSS_LINGUAL_NOTE = "VI answers are scored against EN nuggets (cross-lingual, D-26)"
SYNTHETIC_M1 = "synthetic_test_fixture"
BLOCKED_REASON = "no_trained_model"
EVALUATOR_PROFILE = "character_profile"

#: The NLI-based item metrics (``nli`` evaluator), then the two that need no model; the order is the order of the records.
NLI_METRICS = (
    "supported_sentence_cited",
    "supported_sentence_corpus",
    "contradiction_cited",
    "contradiction_corpus",
    "alce_citation_recall",
    "alce_citation_precision",
    "fully_grounded_answer",
    "nugget_recall",
)
PROFILE_METRICS = ("language_adherence",)
STRUCTURAL_METRICS = ("structural_citation_validity",)
ITEM_METRICS = (*NLI_METRICS, *PROFILE_METRICS, *STRUCTURAL_METRICS)
#: The request-level metrics read from the run-local audit (R1-R3 only: R0 has no audit rows).
AUDIT_METRICS = (
    "filter_action_rate",
    "outcome_generated_rate",
    "outcome_repaired_rate",
    "outcome_fallback_rate",
    "outcome_refused_rate",
    "repairs_per_answer",
    "number_grounding_attempt0",
    "number_grounding_final",
)
ALL_METRICS = (*ITEM_METRICS, *AUDIT_METRICS)
RETRIEVAL_CONDITIONS = gen.RETRIEVAL_CONDITIONS


# --------------------------------------------------------------------------- registration
def register(subparsers: argparse._SubParsersAction) -> None:
    """Register ``nli`` and ``score-generation`` on the dispatcher."""
    nli = subparsers.add_parser(
        "nli",
        help="score the NLI pairs of the generation outputs on CPU (mDeBERTa; the stub only in a dry run)",
        description=cmd_nli.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    nli.add_argument("--split", choices=SPLITS, default="dev", help="the split whose outputs are scored (default dev)")
    add_common_args(nli)
    nli.set_defaults(handler=cmd_nli)

    score = subparsers.add_parser(
        "score-generation",
        help="compute the D-26 generation metrics of a split and write generation/metrics.json",
        description=cmd_score_generation.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    score.add_argument("--split", choices=SPLITS, default="dev", help="the split to score (default dev)")
    add_common_args(score)
    score.set_defaults(handler=cmd_score_generation)


# --------------------------------------------------------------------------- shared helpers
def _fail(code: str, message: str) -> Exception:
    from wsi_ai.evaluation.rag_run import EvalError

    return EvalError(code, message)


def _retrieval() -> Any:
    from eval_rag_cmds import retrieval

    return retrieval


def _run_dir(ctx: EvalContext) -> Path:
    assert ctx.run is not None
    return ctx.run.run_dir


def _read_json(path: Path, what: str) -> dict[str, Any]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise _fail("upstream_missing", f"{what} cannot be read ({type(exc).__name__})") from exc
    except ValueError as exc:
        raise _fail("internal", f"{what} is not valid JSON") from exc
    if not isinstance(document, dict):
        raise _fail("internal", f"{what} is not a JSON object")
    return document


def _scorer_key(identity: Mapping[str, Any]) -> str:
    """A short stable key of a scorer identity: a row written by the stub is never mistaken for one of the real scorer."""
    return hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------- the inputs of both commands
@dataclass(frozen=True)
class _Prepared:
    """One scored output with everything the metrics read: its units, this turn's chunks, P(item) and the gold nuggets."""

    row: Mapping[str, Any]
    units: tuple[Any, ...]
    attempt0: Any | None
    """The ``Attempt0Units`` of an R0 output (its parse verdict is counted); ``None`` for R1-R3."""
    chunks: Mapping[str, str]
    """This turn's evidence key (``E1``...) to chunk text; empty for R0 and for an answer without evidence."""
    valid_keys: frozenset[str]
    premise_set: frozenset[tuple[str, str]]
    nuggets: tuple[tuple[str, str], ...]

    @property
    def out_id(self) -> str:
        return str(self.row["out_id"])

    @property
    def condition(self) -> str:
        return str(self.row["condition"])

    @property
    def lang(self) -> str:
        return str(self.row["lang"])

    @property
    def group_id(self) -> str:
        return str(self.row["group_id"])

    @property
    def text(self) -> str:
        """What the model wrote (the units, joined): the text the language profile reads."""
        return " ".join(unit.text for unit in self.units)


@dataclass(frozen=True)
class _Inputs:
    split: str
    meta: Mapping[str, Any]
    gold_set: Any
    prepared: tuple[_Prepared, ...]
    exclusions: Mapping[str, Any]
    router: Mapping[str, Any]
    parse_failures: Mapping[str, Any]

    @property
    def m1_provenance(self) -> str | None:
        value = self.meta.get("m1_provenance")
        return None if value is None else str(value)


def _gen_meta(ctx: EvalContext, split: str) -> dict[str, Any]:
    path = _run_dir(ctx) / GENERATION_DIR / gen.META_FILENAME
    if not path.is_file():
        raise _fail("upstream_missing", "generation/meta.json is missing from the run; run generate first")
    meta = _read_json(path, "generation/meta.json")
    if meta.get("split") != split:
        raise _fail(
            "upstream_missing",
            f"the generation rows of this run are of the {meta.get('split')} split, not {split}; run generate --split {split} first",
        )
    return meta


def _output_rows(ctx: EvalContext, split: str, conditions: Sequence[str]) -> dict[str, list[dict[str, Any]]]:
    rv = _retrieval()
    rows: dict[str, list[dict[str, Any]]] = {}
    for condition in conditions:
        path = _run_dir(ctx) / GENERATION_DIR / condition / gen.OUTPUTS_FILENAME
        if path.is_file():
            rows[condition] = [row for row in rv._read_jsonl(path) if row.get("split") == split]
    return rows


def _premise_sets(ctx: EvalContext, gold_set: Any, split: str, meta: Mapping[str, Any]) -> dict[str, frozenset[tuple[str, str]]]:
    """``{item_id: P(item)}``: the R3 top-10 after provenance united with the gold span-relevant chunks (D-26), one object per item."""
    from wsi_ai.evaluation import relevance
    from wsi_ai.evaluation.generation import build_premise_set
    from wsi_ai.knowledge.index_files import iter_chunk_rows

    rv = _retrieval()
    run_dir = _run_dir(ctx)
    retrieval_meta_path = run_dir / rv.RETRIEVAL_DIR / rv.META_FILENAME
    results_path = run_dir / rv.RETRIEVAL_DIR / "R3" / "results.jsonl"
    if not retrieval_meta_path.is_file() or not results_path.is_file():
        raise _fail(
            "upstream_missing",
            "P(item) needs the R3 retrieval rows of the split (retrieval/R3/results.jsonl); run retrieve --systems R3 first",
        )
    split_meta = (_read_json(retrieval_meta_path, "retrieval/meta.json").get("splits") or {}).get(split) or {}
    fingerprint = (split_meta.get("fingerprints") or {}).get("R3")
    if fingerprint is None:
        raise _fail("upstream_missing", f"retrieval/meta.json has no R3 fingerprint for the {split} split; run retrieve first")
    if split_meta.get("index_id") != meta.get("index_id"):
        raise _fail("config_drift", "the retrieval rows and the generation rows were made over different indexes")
    index_dir = ctx.resolved.indexes_dir / str(meta["index_id"])
    payloads = list(iter_chunk_rows(index_dir))
    text_of = {payload.chunk_id: payload.text for payload in payloads}
    spans = relevance.chunk_spans_from_payloads(payload.model_dump(mode="json") for payload in payloads)
    ranked: dict[str, dict[str, str]] = {}
    for row in rv._read_jsonl(results_path):
        if row.get("split") != split or row.get("fingerprint") != fingerprint:
            continue
        group = ranked.setdefault(str(row["item_id"]), {})
        for entry in row["post_provenance"]:
            chunk_id = str(entry["chunk_id"])
            if chunk_id not in text_of:
                raise _fail("internal", "a retrieved chunk is not in the index of the run")
            group[chunk_id] = text_of[chunk_id]
    gold_items = {item.qid: item for item in gold_set.items}
    sets: dict[str, frozenset[tuple[str, str]]] = {}
    for item_id in sorted(ranked):
        relevant: dict[str, str] = {}
        if item_id in gold_items:
            for chunk_ids in relevance.nugget_relevant_chunks(gold_items[item_id], spans).values():
                relevant.update({chunk_id: text_of[chunk_id] for chunk_id in chunk_ids})
        sets[item_id] = build_premise_set(ranked[item_id], relevant)
    return sets


def _chunk_texts(run_dir: Path, row: Mapping[str, Any], contract: Any) -> dict[str, str]:
    """This turn's ``{E-key: chunk text}``: the contract names the chunk of each key, the turn's evidence.json holds its text."""
    from wsi_ai.evaluation.provenance_audit import default_evidence_path
    from wsi_ai.evidence_io import read_evidence_json

    path = default_evidence_path(run_dir, GENERATION_DIR, str(row["condition"]), str(row["out_id"]))
    if not path.is_file():
        return {}
    by_chunk = {str(item["chunk_id"]): str(item["text"]) for pack in read_evidence_json(path) for item in pack["items"]}
    return {item.cite_key: by_chunk[item.chunk_id] for item in contract.evidence if item.chunk_id in by_chunk}


def _prepare_output(
    run_dir: Path,
    row: Mapping[str, Any],
    *,
    texts: Any,
    premise_sets: Mapping[str, frozenset[tuple[str, str]]],
    nuggets: Mapping[str, tuple[tuple[str, str], ...]],
) -> _Prepared:
    from wsi_ai.evaluation.units import extract_attempt0_units, extract_units
    from wsi_ai.generation.answer_contract import AnswerContract

    answer_path = run_dir / str(row["answer_path"])
    item_id = str(row["item_id"])
    if item_id not in premise_sets:
        raise _fail("upstream_missing", "an output has no P(item): the R3 retrieval rows do not cover every item; run retrieve first")
    if row["condition"] == "R0":
        record = _read_json(answer_path, "an R0 answer record")
        attempt0 = extract_attempt0_units(record.get("text"), str(row["out_id"]), kind=str(row["kind"]))
        return _Prepared(row, attempt0.units, attempt0, {}, frozenset({"M1"}), premise_sets[item_id], nuggets.get(item_id, ()))
    contract = AnswerContract.model_validate(_read_json(answer_path, "an answer file"))
    units = tuple(extract_units(contract, texts, out_id=str(row["out_id"])))
    valid = frozenset({"M1", *(item.cite_key for item in contract.evidence)})
    return _Prepared(row, units, None, _chunk_texts(run_dir, row, contract), valid, premise_sets[item_id], nuggets.get(item_id, ()))


def _collect(ctx: EvalContext, split: str) -> _Inputs:
    """Read the split's outputs, classify them (scored, router terminal, failed) and prepare every scored one (D-22, D-26)."""
    from wsi_ai.evaluation.generation import count_parse_failures, split_router_terminal
    from wsi_ai.generation.safety_texts import load_text_set

    rv = _retrieval()
    run_dir = _run_dir(ctx)
    gold_set = rv._load_gold(ctx)
    meta = _gen_meta(ctx, split)
    rows = _output_rows(ctx, split, [c for c in CONDITIONS if c in (meta.get("conditions") or CONDITIONS)])
    if not rows or not any(rows.values()):
        raise _fail("upstream_missing", f"no generation output of the {split} split in the run; run generate first")
    gold_items = {item.qid: item for item in gold_set.items}
    nuggets = {qid: tuple((n.nid, n.text) for n in item.nuggets) for qid, item in gold_items.items()}
    premise_sets = _premise_sets(ctx, gold_set, split, meta)
    texts = load_text_set()

    def answerable(row: Mapping[str, Any]) -> bool:
        item = gold_items.get(str(row["item_id"]))
        return True if item is None else item.expected_behavior == "answer"

    prepared: list[_Prepared] = []
    errors: dict[str, dict[str, int]] = {}
    router: dict[str, Any] = {}
    parse_failures: dict[str, Any] = {}
    for condition, condition_rows in rows.items():
        failed = [row for row in condition_rows if row["outcome"] == gen.OUTCOME_ERROR or not row.get("answer_path")]
        if failed:
            errors[condition] = dict(sorted(Counter(str(row["outcome_detail"]) for row in failed).items()))
        usable = [{**row, "answerable": answerable(row)} for row in condition_rows if row not in failed]
        split_rows = split_router_terminal(usable)
        router[condition] = {
            "outputs": len(condition_rows),
            "scored": len(split_rows.scored),
            "router_false_positives": len(split_rows.router_false_positives),
            "terminal_unanswerable": len(split_rows.terminal_unanswerable),
            "router_false_positive_rate": split_rows.router_false_positive_rate.value,
            "router_false_positive_reason": split_rows.router_false_positive_rate.reason,
            "n_answerable": split_rows.router_false_positive_rate.n_items,
            "failed": len(failed),
        }
        scored = [
            _prepare_output(run_dir, row, texts=texts, premise_sets=premise_sets, nuggets=nuggets) for row in split_rows.scored
        ]
        prepared.extend(scored)
        if condition == "R0":
            parse_failures[condition] = count_parse_failures(p.attempt0 for p in scored)
    return _Inputs(
        split,
        meta,
        gold_set,
        tuple(prepared),
        {"failed_outputs": errors},
        router,
        parse_failures,
    )


# --------------------------------------------------------------------------- scorers
class _CollectingScorer:
    """Records the pairs a metric function asks for and answers ``neutral`` to all of them.

    Running the metric functions against it yields exactly the pairs they will later read, so the NLI pass can never score a
    different set of pairs than the one the metrics need.
    """

    def __init__(self) -> None:
        self.pairs: list[tuple[str, str]] = []

    def score(self, pairs: Sequence[tuple[str, str]]) -> list[Any]:
        from wsi_ai.evaluation.nli import NliResult

        self.pairs.extend(pairs)
        return [NliResult("neutral", (0.05, 0.9, 0.05)) for _ in pairs]

    def identity(self) -> dict[str, Any]:
        return {"evaluator_id": "pair_collector", "stub": True}


class _CacheOnlyScorer:
    """A scorer that cannot score: a pair missing from the NLI cache means the NLI pass has not covered the outputs."""

    def __init__(self, identity: Mapping[str, Any]) -> None:
        self._identity = dict(identity)

    def identity(self) -> dict[str, Any]:
        return dict(self._identity)

    def score(self, pairs: Sequence[tuple[str, str]]) -> list[Any]:
        raise _fail(
            "upstream_missing",
            f"{len(pairs)} NLI pair(s) of the outputs were never scored by this scorer; run nli --split on this run first",
        )


@dataclass(frozen=True)
class _Verdicts:
    """Every NLI-based reading of one output, from Phase 17's metric functions."""

    support: Any
    contradiction: Any
    alce: Any
    nugget: Any
    grounded: tuple[float | None, str | None]


def _verdicts(p: _Prepared, scorer: Any, cache: Any) -> _Verdicts:
    from wsi_ai.evaluation import generation as gm

    support = gm.supported_sentence_rate(
        p.units, condition=p.condition, chunks=p.chunks, premise_set=p.premise_set, scorer=scorer, cache=cache
    )
    contradiction = gm.contradiction_rate(
        p.units, condition=p.condition, chunks=p.chunks, premise_set=p.premise_set, scorer=scorer, cache=cache
    )
    alce = gm.alce_scores(p.units, p.chunks, scorer, condition=p.condition, cache=cache)
    nugget = gm.nugget_recall(p.units, p.nuggets, scorer, lang=p.lang, cache=cache)
    flags = (support.corpus if p.condition == "R0" else support.cited).per_unit
    grounded = gm.fully_grounded_rate({p.out_id: flags})
    return _Verdicts(support, contradiction, alce, nugget, (grounded.value, None if grounded.value is not None else "no_units"))


def _pairs_of(p: _Prepared) -> list[tuple[str, str]]:
    collector = _CollectingScorer()
    _verdicts(p, collector, None)
    return list(dict.fromkeys(collector.pairs))


def _item_scores(p: _Prepared, v: _Verdicts) -> dict[str, tuple[float | None, str | None]]:
    from wsi_ai.evaluation import generation as gm

    if p.condition == "R0":
        structural: tuple[float | None, str | None] = (None, "r0_no_citations")
    else:
        structural = gm.structural_citation_validity(p.units, p.valid_keys).pair
    return {
        "supported_sentence_cited": v.support.cited.pair,
        "supported_sentence_corpus": v.support.corpus.pair,
        "contradiction_cited": v.contradiction.cited.pair,
        "contradiction_corpus": v.contradiction.corpus.pair,
        "alce_citation_recall": v.alce.recall.pair,
        "alce_citation_precision": v.alce.precision.pair,
        "fully_grounded_answer": v.grounded,
        "nugget_recall": v.nugget.rate.pair,
        "structural_citation_validity": structural,
    }


# --------------------------------------------------------------------------- nli
def _require_nli_runtime() -> None:
    """``nli_runtime_missing`` (exit 4) naming the interpreter, before anything else is read, locked or loaded (D-28)."""
    import importlib.util

    missing = [name for name in ("torch", "transformers") if importlib.util.find_spec(name) is None]
    if missing:
        raise _fail(
            "nli_runtime_missing",
            f"{' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} not importable in this interpreter ({sys.executable}); "
            "run the NLI pass with the isolated evaluation environment (experiments/.venv-eval, see "
            "experiments/requirements-eval.lock) or, for a synthetic test, with --allow-synthetic-dry-run",
        )


def _require_no_loaded_model(host: str) -> None:
    """``gpu_busy`` (exit 5) unless ``/api/ps`` lists no loaded model after the unload; an unreachable server holds none (D-32)."""
    from wsi_ai.runtime import gpu_lease

    try:
        loaded = gpu_lease._get_ps(host, 2.0)
    except (OSError, ValueError):
        return
    if loaded:
        raise _fail(
            "gpu_busy",
            f"{len(loaded)} Ollama model(s) are still loaded after the unload; the NLI pass runs only next to an empty /api/ps",
        )


def _make_scorer(ctx: EvalContext) -> Any:
    """The stub in a dry run, the pinned mDeBERTa (CPU, verified local files) otherwise."""
    if ctx.dry_run:
        from wsi_ai.evaluation.nli import StubNliScorer

        return StubNliScorer()
    from wsi_ai.evaluation.evaluator_specs import get_evaluator_spec
    from wsi_ai.evaluation.evaluator_weights import evaluator_dir
    from wsi_ai.evaluation.nli_mdeberta import MDebertaNliScorer

    spec = get_evaluator_spec(ctx.loaded.cfg.evaluators.nli)
    return MDebertaNliScorer(evaluator_dir(spec, ctx.resolved.evaluators_dir), spec=spec)


def _nli_dir(ctx: EvalContext) -> Path:
    return _run_dir(ctx) / JUDGMENTS_DIR / NLI_DIR


def _write_nli_rows(ctx: EvalContext, prepared: Sequence[_Prepared], scorer: Any, cache: Any) -> dict[str, int]:
    """The per-unit and per-nugget verdicts, read back from the (now complete) cache: ``{file stem: rows written}``."""
    from wsi_ai.evaluation.rag_run import JsonlTable

    key = _scorer_key(scorer.identity())
    tables: dict[str, JsonlTable] = {}
    written: Counter[str] = Counter()

    def table(task: str, condition: str, key_field: str) -> JsonlTable:
        stem = f"{task}_{condition}"
        if stem not in tables:
            tables[stem] = JsonlTable(_nli_dir(ctx) / f"{stem}.jsonl", key_fields=("out_id", key_field, "scorer"))
        return tables[stem]

    for p in prepared:
        v = _verdicts(p, scorer, cache)
        for unit in p.units:
            row = {
                "out_id": p.out_id,
                "sent_id": unit.sent_id,
                "scorer": key,
                "task": "support",
                "condition": p.condition,
                "lang": p.lang,
                "group_id": p.group_id,
                "cited_supported": v.support.cited.per_unit.get(unit.sent_id),
                "corpus_supported": v.support.corpus.per_unit.get(unit.sent_id),
                "cited_contradicted": v.contradiction.cited.per_unit.get(unit.sent_id),
                "corpus_contradicted": v.contradiction.corpus.per_unit.get(unit.sent_id),
            }
            written[f"support_{p.condition}"] += int(table("support", p.condition, "sent_id").append(row))
        for nugget_id, present in v.nugget.per_nugget.items():
            row = {
                "out_id": p.out_id,
                "nugget_id": nugget_id,
                "scorer": key,
                "task": "nugget",
                "condition": p.condition,
                "lang": p.lang,
                "group_id": p.group_id,
                "present": present,
                "cross_lingual": v.nugget.cross_lingual,
            }
            written[f"nugget_{p.condition}"] += int(table("nugget", p.condition, "nugget_id").append(row))
    return dict(sorted(written.items()))


def cmd_nli(args: argparse.Namespace) -> int:
    """Score the NLI pairs of the generation outputs of a split on CPU and write judgments/nli/.

    A separate process (normally the eval environment's interpreter). CUDA_VISIBLE_DEVICES is emptied before torch can be
    imported; the pass holds the lease (eval_nli_cpu, MemAvailable >= min_free_gib.nli) and refuses with gpu_busy (exit 5) unless
    /api/ps lists no loaded model after the unload. Without transformers it exits 4 nli_runtime_missing and names the
    interpreter. Pairs are the D-29 pairs of every scored output (cited chunks, concatenations, ALCE leave-one-out sets, P(item),
    nuggets); only pairs missing from judgments/nli/cache.jsonl are scored, so a second run scores nothing. The stub scorer is
    used only with --allow-synthetic-dry-run. Prints one JSON line with the pair counts.
    """
    os.environ["CUDA_VISIBLE_DEVICES"] = ""  # first of all: this process must never create a CUDA context (D-32)
    from wsi_ai.evaluation.nli import NliCache, run_nli_pass
    from wsi_ai.evaluation.nli_mdeberta import NliLabelOrderError
    from wsi_ai.evaluation.rag_run import eval_pass
    from wsi_ai.runtime.gpu_lease import resolve_ollama_host

    rv = _retrieval()
    if not getattr(args, "allow_synthetic_dry_run", False):
        _require_nli_runtime()
    ctx = load_context(args, need_run=True)
    cfg = ctx.loaded.cfg
    split = args.split
    inputs = _collect(ctx, split)
    cache = NliCache(_nli_dir(ctx) / NLI_CACHE_FILENAME)
    item_pairs = [_pairs_of(p) for p in inputs.prepared]
    distinct = len({pair for pairs in item_pairs for pair in pairs})
    host = resolve_ollama_host(ctx.environ.get("WSI_OLLAMA_HOST"))
    try:
        with rv._mapped_errors(), eval_pass(
            "eval_nli_cpu",
            run_id=ctx.run.run_id if ctx.run is not None else "",
            host=host,
            min_free_gib=cfg.min_free_gib.nli,
            wait_s=cfg.lease_wait_s,
            dry_run=ctx.dry_run,
            jobs_db=ctx.resolved.jobs_dir / "jobs.sqlite3",
        ) as ongoing:
            _require_no_loaded_model(host)
            scorer = _make_scorer(ctx)
            identity = scorer.identity()
            cached_before = sum(1 for pair in {p for pairs in item_pairs for p in pairs} if cache.get(pair[0], pair[1], identity) is not None)
            run_nli_pass(scorer, item_pairs, cache=cache, pass_ctx=ongoing)
            written = _write_nli_rows(ctx, inputs.prepared, scorer, cache)
            truncated = int(getattr(scorer, "truncated_count", 0))
    except NliLabelOrderError as exc:  # its code is not in EXIT_BY_CODE: print the D-11 line here, with the exit of its own
        print(exc.to_json(), file=sys.stderr)
        return int(exc.exit_code)
    meta = {
        "schema": NLI_META_SCHEMA,
        "split": split,
        "identity": identity,
        "scorer_key": _scorer_key(identity),
        "dry_run": ctx.dry_run,
        "pairs_total": distinct,
        "pairs_cached_before": cached_before,
        "pairs_scored": distinct - cached_before,
        "truncated_pairs": truncated,
        "n_outputs": len(inputs.prepared),
    }
    rv._write_json(_nli_dir(ctx) / NLI_META_FILENAME, meta)
    emit_json(
        {
            "run_dir": str(_run_dir(ctx)),
            "split": split,
            "evaluator": identity.get("evaluator_id"),
            **{key: meta[key] for key in ("pairs_total", "pairs_cached_before", "pairs_scored", "truncated_pairs", "n_outputs")},
            "rows_written": written,
        }
    )
    return 0


# --------------------------------------------------------------------------- score-generation
@dataclass
class _Scored:
    """One scored output: its group, language and condition, and the (value, reason) of every item metric."""

    out_id: str
    group_id: str
    lang: str
    condition: str
    scores: dict[str, tuple[float | None, str | None]] = field(default_factory=dict)


def _cell(items: Sequence[_Scored], metric: str, lang: str) -> tuple[float | None, str | None, int, int]:
    """``(value, reason, n_items, n_groups)``: the mean of the group means of the defined item scores (the unit is ``group_id``, D-27)."""
    from wsi_ai.evaluation.rag_stats import group_mean_scores

    subset = [i for i in items if lang == "all" or i.lang == lang]
    pseudo = [{"group_id": i.group_id, "lang": i.lang, "v": i.scores[metric][0]} for i in subset]
    means, _excluded = group_mean_scores(pseudo, value_key="v")
    n_items = sum(1 for row in pseudo if row["v"] is not None)
    if means:
        return sum(means.values()) / len(means), None, n_items, len(means)
    reasons = Counter(i.scores[metric][1] for i in subset if i.scores[metric][1])
    return None, (reasons.most_common(1)[0][0] if reasons else "no_items"), 0, 0


def _evaluator_of(metric: str, identity: Mapping[str, Any]) -> str | None:
    if metric in NLI_METRICS:
        return str(identity.get("evaluator_id"))
    if metric in PROFILE_METRICS:
        return EVALUATOR_PROFILE
    return None


def _honesty(ctx: EvalContext, split: str, blocked: bool) -> tuple[str, str | None]:
    if blocked:
        return "BLOCKED", f"BLOCKED (reason {BLOCKED_REASON})"
    notes = [DEV_LABEL] if split == "dev" else []
    if ctx.dry_run:
        notes.append(DRY_NOTE)
    return ("SYNTHETIC-TESTED" if ctx.dry_run else "REAL-VERIFIED"), ("; ".join(notes) or None)


def _record(
    metric: str,
    *,
    value: float | None,
    reason: str | None,
    n_items: int | None,
    n_groups: int | None,
    unit: str,
    split: str,
    lang: str,
    condition: str,
    evaluator: str | None,
    honesty: str,
    note: str | None,
    m1_provenance: str | None,
    test_access_count: int,
    ci95: tuple[float, float] | None = None,
    ci_method: str | None = None,
) -> dict[str, Any]:
    from wsi_ai.evaluation.records import metric_record

    extra = [CROSS_LINGUAL_NOTE] if metric == "nugget_recall" and lang in ("vi", "all") and honesty != "BLOCKED" else []
    notes = "; ".join([n for n in (note, *extra) if n]) or None
    return metric_record(
        metric=metric,
        metric_family="generation_quality",
        value=value,
        reason=reason,
        ci95=ci95,
        ci_method=ci_method,
        n_items=n_items,
        n_groups=n_groups,
        unit=unit,
        split=split,
        lang=lang,
        system_or_condition=condition,
        intent="all",
        category=None,
        evaluator=evaluator,
        honesty_level=honesty,
        honesty_note=notes,
        m1_provenance=m1_provenance,
        test_access_count=test_access_count,
    )


def _blocked_records(conditions: Sequence[str], *, split: str, m1_provenance: str | None, test_access_count: int) -> list[dict[str, Any]]:
    """Every generation_quality cell of a synthetic-M1 run: ``BLOCKED``, ``no_trained_model``, no value (D-02, D-50)."""
    return [
        _record(
            metric,
            value=None,
            reason=BLOCKED_REASON,
            n_items=None,
            n_groups=None,
            unit="request_id" if metric in AUDIT_METRICS else "group_id",
            split=split,
            lang=lang,
            condition=condition,
            evaluator=None,
            honesty="BLOCKED",
            note=f"BLOCKED (reason {BLOCKED_REASON})",
            m1_provenance=m1_provenance,
            test_access_count=test_access_count,
        )
        for condition in conditions
        for lang in LANGS
        for metric in ALL_METRICS
        if not (metric in AUDIT_METRICS and condition == "R0")
    ]


def _adherence_profiles(prepared: Sequence[_Prepared]) -> dict[str, Any]:
    """``{out_id: LanguageProfile}`` of every scored output that has model text (an answer without units has none)."""
    from wsi_ai.evaluation.generation import language_profile

    return {p.out_id: language_profile(p.text) for p in prepared if p.units}


def _propose(prepared: Sequence[_Prepared], profiles: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """The dev thresholds from the profiles of every scored dev output, per request language (D-26); CJK outputs are not sampled."""
    from wsi_ai.evaluation.generation import propose_thresholds

    shares: dict[str, list[float]] = {"vi": [], "en": []}
    cjk = 0
    for p in prepared:
        profile = profiles.get(p.out_id)
        if profile is None:
            continue
        if profile.has_cjk:
            cjk += 1
            continue
        shares[p.lang].append(profile.vi_share if profile.vi_share is not None else None)  # type: ignore[arg-type]
    try:
        proposed = propose_thresholds(shares)
    except ValueError as exc:
        return None, str(exc)
    proposed["n_cjk_excluded"] = cjk
    proposed["basis"] = "every scored dev output of every condition, by request language"
    return proposed, None


def _adherence_block(
    prepared: Sequence[_Prepared],
    profiles: Mapping[str, Any],
    *,
    thresholds: Mapping[str, float] | None,
    source: str | None,
    proposed: Mapping[str, Any] | None,
    proposed_reason: str | None,
    m1_provenance: str | None,
) -> tuple[dict[str, Any], dict[str, tuple[float | None, str | None]]]:
    """``(the language_adherence block, {out_id: (1.0 or 0.0, reason)})``; without thresholds nothing is judged."""
    from wsi_ai.evaluation import generation as gm

    per_item: dict[str, tuple[float | None, str | None]] = {}
    per_condition: dict[str, dict[str, Any]] = {}
    for p in prepared:
        if p.out_id not in profiles:
            per_item[p.out_id] = (None, "no_units")
            continue
        if thresholds is None:
            per_item[p.out_id] = (None, "thresholds_unavailable")
            continue
        result = gm.language_adherence(p.text, p.lang, t_vi=float(thresholds["t_vi"]), t_en=float(thresholds["t_en"]))
        per_item[p.out_id] = (1.0 if result.passed else 0.0, result.reason)
        per_condition.setdefault(p.condition, {}).setdefault(p.lang, []).append(result)
    rates: dict[str, dict[str, Any]] = {}
    for condition, by_lang in sorted(per_condition.items()):
        for lang, results in sorted(by_lang.items()):
            rate = gm.language_adherence_rate(results)
            rates.setdefault(condition, {})[lang] = {
                "rate": rate.value,
                "reason": rate.reason,
                "n": rate.n_items,
                "passed": rate.n_positive,
                "failures": dict(rate.detail),
            }
    block = {
        "formula": gm.LANGUAGE_ADHERENCE_FORMULA,
        "m1_provenance": m1_provenance,
        "thresholds_proposed": dict(proposed) if proposed is not None else None,
        "thresholds_proposed_reason": proposed_reason,
        "thresholds_used": (
            {"t_vi": float(thresholds["t_vi"]), "t_en": float(thresholds["t_en"]), "source": source} if thresholds is not None else None
        ),
        "n_profiled": dict(sorted(Counter(p.lang for p in prepared if p.out_id in profiles).items())),
        "n_without_text": sum(1 for p in prepared if p.out_id not in profiles),
        "per_condition": rates,
    }
    return block, per_item


def _frozen_thresholds(frozen: Any) -> dict[str, float]:
    values = frozen.joint.language_adherence_thresholds
    try:
        return {"t_vi": float(values["t_vi"]), "t_en": float(values["t_en"])}
    except (KeyError, TypeError, ValueError) as exc:
        raise _fail("protocol_not_frozen", "the joint freeze carries no usable language-adherence thresholds (t_vi, t_en)") from exc


def _audit_records(
    ctx: EvalContext,
    prepared: Sequence[_Prepared],
    *,
    split: str,
    honesty: str,
    note: str | None,
    m1_provenance: str | None,
    test_access_count: int,
) -> list[dict[str, Any]]:
    """The request-level metrics of R1-R3 from the run-local audit (D-26): filter actions, outcome mix, number grounding."""
    from wsi_ai.evaluation import generation as gm

    audit_db = _run_dir(ctx) / GENERATION_DIR / gen.AUDIT_FILENAME
    records: list[dict[str, Any]] = []
    for condition in RETRIEVAL_CONDITIONS:
        for lang in LANGS:
            chosen = [p for p in prepared if p.condition == condition and (lang == "all" or p.lang == lang) and p.row.get("request_id")]
            if not chosen:
                continue
            ids = [str(p.row["request_id"]) for p in chosen]
            groups = len({p.group_id for p in chosen})
            mix = gm.outcome_mix(audit_db, request_ids=ids)
            cells = {
                "filter_action_rate": gm.filter_action_rate(audit_db, request_ids=ids).rate,
                "outcome_generated_rate": mix.rates["generated"],
                "outcome_repaired_rate": mix.rates["repaired"],
                "outcome_fallback_rate": mix.rates["fallback"],
                "outcome_refused_rate": mix.rates["refused"],
                "repairs_per_answer": mix.repairs_per_answer,
            }
            grounding = gm.number_grounding_pass_rate(audit_db, request_ids=ids)
            cells["number_grounding_attempt0"] = grounding.attempt0
            cells["number_grounding_final"] = grounding.final
            for metric in AUDIT_METRICS:
                rate = cells[metric]
                records.append(
                    _record(
                        metric,
                        value=rate.value,
                        reason=rate.reason,
                        n_items=rate.n_items,
                        n_groups=groups,
                        unit="request_id",
                        split=split,
                        lang=lang,
                        condition=condition,
                        evaluator=None,
                        honesty=honesty,
                        note=note,
                        m1_provenance=m1_provenance,
                        test_access_count=test_access_count,
                    )
                )
    return records


def _load_nli_identity(ctx: EvalContext, split: str) -> dict[str, Any]:
    path = _nli_dir(ctx) / NLI_META_FILENAME
    if not path.is_file():
        raise _fail("upstream_missing", "judgments/nli/meta.json is missing from the run; run nli --split first")
    meta = _read_json(path, "judgments/nli/meta.json")
    if meta.get("split") != split:
        raise _fail("upstream_missing", f"the NLI judgments are of the {meta.get('split')} split, not {split}; run nli --split {split} first")
    if bool(meta.get("dry_run")) != ctx.dry_run:
        raise _fail(
            "synthetic_refused",
            "the NLI judgments of this run were made by the stub scorer (a dry run); a real scoring never reads them"
            if meta.get("dry_run")
            else "the NLI judgments of this run are real; score-generation without --allow-synthetic-dry-run is the matching mode",
        )
    return dict(meta["identity"])


def cmd_score_generation(args: argparse.Namespace) -> int:
    """Compute the D-26 generation metrics of a split and write generation/metrics.json (metric-records/1.0).

    Item scores come from the NLI cache (nli must have run), the answers and the turn evidence; they are averaged to group_id
    first and then over groups, per condition x {en, vi, all}. metrics.json is {schema, records, split, label, conditions,
    m1_provenance, evaluator, exclusions, router, parse_failures, language_adherence, test_access_count, dry_run}; records are
    metric-record/1.0 rows of the family generation_quality. language_adherence carries thresholds_proposed (a dev run, from
    propose_thresholds; read by freeze --stage joint) or the frozen thresholds (a test run). A dev run is labelled
    "dev (used for decisions)". With a synthetic M1 every generation_quality row is BLOCKED (no_trained_model, no value).
    --split test applies the same gates as generate --split test and reads (never takes) the held-out access. Prints one JSON line.
    """
    from wsi_ai.evaluation.nli import NliCache
    from wsi_ai.evaluation.rag_run import check_drift
    from wsi_ai.evaluation.records import write_metrics_file

    rv = _retrieval()
    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    split = args.split
    frozen = None
    if split == "test":
        frozen, _prereg = rv._require_test_freeze(ctx)
    inputs = _collect(ctx, split)
    if frozen is not None:
        check_drift({"gcfg": frozen.joint.gcfg}, {"gcfg": inputs.meta.get("gcfg")})
    test_access_count = rv._lock_count(ctx, inputs.gold_set)
    conditions = [c for c in CONDITIONS if c in {p.condition for p in inputs.prepared} | set(inputs.router)]
    m1_provenance = inputs.m1_provenance
    blocked = m1_provenance == SYNTHETIC_M1
    honesty, note = _honesty(ctx, split, blocked)

    profiles = _adherence_profiles(inputs.prepared)
    proposed, proposed_reason = (None, None)
    if split == "dev":
        proposed, proposed_reason = _propose(inputs.prepared, profiles)
        thresholds = {"t_vi": proposed["t_vi"], "t_en": proposed["t_en"]} if proposed is not None else None
        source = "dev_proposed"
    else:
        thresholds = _frozen_thresholds(frozen)
        source = "frozen_joint"
    adherence, adherence_items = _adherence_block(
        inputs.prepared,
        profiles,
        thresholds=thresholds,
        source=source,
        proposed=proposed,
        proposed_reason=proposed_reason,
        m1_provenance=m1_provenance,
    )

    identity: dict[str, Any] = {}
    records: list[dict[str, Any]]
    if blocked:
        records = _blocked_records(conditions, split=split, m1_provenance=m1_provenance, test_access_count=test_access_count)
    else:
        identity = _load_nli_identity(ctx, split)
        scorer = _CacheOnlyScorer(identity)
        cache = NliCache(_nli_dir(ctx) / NLI_CACHE_FILENAME)
        scored: list[_Scored] = []
        for p in inputs.prepared:
            item = _Scored(p.out_id, p.group_id, p.lang, p.condition)
            item.scores = _item_scores(p, _verdicts(p, scorer, cache))
            item.scores["language_adherence"] = adherence_items[p.out_id]
            scored.append(item)
        records = []
        for condition in conditions:
            of_condition = [s for s in scored if s.condition == condition]
            for lang in LANGS:
                if not any(lang == "all" or s.lang == lang for s in of_condition):
                    continue
                for metric in ITEM_METRICS:
                    value, reason, n_items, n_groups = _cell(of_condition, metric, lang)
                    records.append(
                        _record(
                            metric,
                            value=value,
                            reason=reason,
                            n_items=n_items,
                            n_groups=n_groups,
                            unit="group_id",
                            split=split,
                            lang=lang,
                            condition=condition,
                            evaluator=_evaluator_of(metric, identity),
                            honesty=honesty,
                            note=note,
                            m1_provenance=m1_provenance,
                            test_access_count=test_access_count,
                        )
                    )
        records += _audit_records(
            ctx, inputs.prepared, split=split, honesty=honesty, note=note, m1_provenance=m1_provenance, test_access_count=test_access_count
        )
    path = write_metrics_file(
        _run_dir(ctx) / GENERATION_DIR / METRICS_FILENAME,
        records,
        split=split,
        label=DEV_LABEL if split == "dev" else None,
        conditions=conditions,
        m1_provenance=m1_provenance,
        evaluator=identity or None,
        exclusions=dict(inputs.exclusions),
        router=None if blocked else dict(inputs.router),
        parse_failures=None if blocked else dict(inputs.parse_failures),
        language_adherence=adherence,
        gcfg=inputs.meta.get("gcfg"),
        test_access_count=test_access_count,
        dry_run=ctx.dry_run,
    )
    emit_json(
        {
            "metrics": str(path),
            "split": split,
            "conditions": conditions,
            "n_records": len(records),
            "blocked": blocked,
            "label": DEV_LABEL if split == "dev" else None,
            "test_access_count": test_access_count,
        }
    )
    return 0
