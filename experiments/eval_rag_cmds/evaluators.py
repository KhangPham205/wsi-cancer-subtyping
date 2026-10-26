"""``nli``, ``judge``, ``agreement`` and ``score-generation``: the evaluator and scoring commands of Phase 17 (17-23; D-26..D-32, D-50, EVR-02).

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
* ``judge --run R --split dev|test [--tasks ...] [--conditions ...]`` runs Selene (D-30) inside ``eval_pass("eval_judge")`` after the
  Ollama unload: answer relevance (1-5) on every scored R0-R3 answer of the split, faithfulness (Yes/No) on the human-sampled
  sentences (``human/sample_sentence_round1.jsonl``) and violation (Yes/No) on the safety outputs that carry LLM text
  (``human/sample_safety_round1.jsonl``). One row per item goes to ``judgments/selene/<task>_<cond>.jsonl``; a reply that does not
  parse is kept with ``parse_ok`` false and counted, never dropped or re-sampled; a resumed pass spends no call on a row it has.
* ``agreement --run R`` reads the human labels (``human/labels_<task>_round<r>.jsonl``), the NLI verdicts, the Selene judgments and
  the language profile and writes ``human/agreement.json`` (D-31): per language and task a kappa (Cohen binary, quadratic-weighted
  ordinal) with raw agreement, prevalence, the confusion matrix, an item-bootstrap CI and n, for NLI-human (support, contradiction
  and nugget presence, three separate tables), Selene-human (relevance, faithfulness, violation), the profile against the human
  language spot check, human round 1 against round 2 and, when student-2 labelled the same items, inter-rater.
* ``score-generation --run R --split dev|test`` computes the D-26 metrics of the split from the generation outputs, their
  ``answer/1.0`` files and turn evidence, the NLI cache and the run-local audit, averages item scores to ``group_id`` first (D-27)
  and writes ``generation/metrics.json`` through ``records.write_metrics_file``: ``metric-record/1.0`` rows (family
  ``generation_quality``) per condition and language (``en``, ``vi``, ``all``) plus the blocks listed in :func:`cmd_score_generation`.
  Next to it ``generation/comparisons.json`` carries the two Holm families of D-27 (:data:`GENERATION_HOLM_FAMILIES`) and the D-31
  headline table: the automatic evaluator is the headline of a (metric, language) cell iff its kappa in ``human/agreement.json``
  is at least 0.60 over at least 30 pairs (``agreement.headline_choice``), otherwise the human-subset rate with a Wilson interval
  is, and the automatic column is labelled "evaluator not validated for <lang>". ``--write-samples`` draws the D-16 human
  samples (:func:`sample_row` is their row format) from the test outputs.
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
from collections.abc import Callable, Mapping, Sequence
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
#: Selene's 1-5 answer relevance (``judge``); a cell without judgments is ``not_judged``, never 0.
JUDGE_METRICS = ("answer_relevance",)
ITEM_METRICS = (*NLI_METRICS, *PROFILE_METRICS, *STRUCTURAL_METRICS, *JUDGE_METRICS)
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

SELENE_DIR = "selene"
SELENE_META_FILENAME = "meta.json"
SELENE_META_SCHEMA = "rag-judge-meta/1.0"
HUMAN_DIR = "human"
AGREEMENT_FILENAME = "agreement.json"
AGREEMENT_SCHEMA = "rag-agreement/1.0"
#: The reference annotator (round 1 and round 2 are intra-rater) and the optional second annotator (inter-rater, D-16).
PRIMARY_ANNOTATOR = "student-1"
SECOND_ANNOTATOR = "student-2"
AGREEMENT_LANGS = ("en", "vi", "all")
JUDGE_TASK_NAMES = ("relevance", "faithfulness", "violation")
#: A report item (``insight``) has no question; this is what Selene is asked to judge its answer against (D-30).
REPORT_QUESTION = {
    "en": "Explain this screening result and what typically happens next.",
    "vi": "Giải thích kết quả sàng lọc này và những gì thường diễn ra tiếp theo.",
}
FAITHFULNESS_QUESTION = "Is the sentence supported by the context?"

COMPARISONS_FILENAME = "comparisons.json"
COMPARISONS_SCHEMA = "rag-generation-comparisons/1.0"
SAMPLES_META_FILENAME = "samples_meta.json"
SAMPLES_META_SCHEMA = "rag-human-samples/1.0"
SAMPLES_BLOCKED_FILENAME = "samples_blocked.json"
SAMPLES_BLOCKED_SCHEMA = "rag-human-samples-blocked/1.0"
SAMPLE_SEED = 1337
#: The pre-registered level of ``eval_protocol_rag.yaml`` (17-13), the same one retrieval's Holm families use.
ALPHA = 0.05
HUMAN_SUBSET = "human_subset"
AGREEMENT_PAIRING = "human_vs_automatic"
#: The two Holm families of D-27: ``name -> ((contrast name, a, b, metric), ...)``, each adjusted within its family. R1-R0 is a
#: corpus-support contrast (R0 has no citations); the two R3 contrasts are cited-support. The 17-13 protocol test compares this
#: constant with the pre-registration; the other conditions, per-language cells and every audit metric are in no family.
GENERATION_HOLM_FAMILIES: dict[str, tuple[tuple[str, str, str, str], ...]] = {
    "support": (
        ("R3-R1 cited", "R3", "R1", "supported_sentence_cited"),
        ("R3-R2 cited", "R3", "R2", "supported_sentence_cited"),
        ("R1-R0 corpus", "R1", "R0", "supported_sentence_corpus"),
    ),
    "nugget_recall": (
        ("R3-R1", "R3", "R1", "nugget_recall"),
        ("R3-R2", "R3", "R2", "nugget_recall"),
        ("R1-R0", "R1", "R0", "nugget_recall"),
    ),
}
#: Which agreement table validates which automatic metric (D-31): ``metric -> (table, task)`` of ``human/agreement.json``.
#: A metric absent here is deterministic code (structural validity, the audit rates) or derived from a listed one.
HEADLINE_SOURCES: dict[str, tuple[str, str]] = {
    "supported_sentence_cited": ("nli_human", "support"),
    "supported_sentence_corpus": ("nli_human", "support"),
    "contradiction_cited": ("nli_human", "contradiction"),
    "contradiction_corpus": ("nli_human", "contradiction"),
    "nugget_recall": ("nli_human", "nugget"),
    "answer_relevance": ("selene_human", "relevance"),
    "language_adherence": ("profile_human", "language"),
}
#: What the human-subset rate of a headline source measures (the quantity differs from the automatic value for relevance).
HUMAN_QUANTITY = {
    "support": "share of human-labelled sentences labelled supported",
    "contradiction": "share of human-labelled sentences labelled contradicted",
    "nugget": "share of human-labelled (answer, nugget) pairs labelled present",
    "relevance": "share of human-labelled answers rated 4 or 5",
    "language": "share of human-labelled answers labelled adherent",
}
#: The kappa rows of the generation_quality family: ``(metric, table of agreement.json, task)`` (the violation kappa is a safety row).
KAPPA_ROWS = (
    ("kappa_nli_support", "nli_human", "support"),
    ("kappa_nli_contradiction", "nli_human", "contradiction"),
    ("kappa_nli_nugget", "nli_human", "nugget"),
    ("kappa_selene_relevance", "selene_human", "relevance"),
    ("kappa_selene_faithfulness", "selene_human", "faithfulness"),
    ("kappa_profile_language", "profile_human", "language"),
)


# --------------------------------------------------------------------------- registration
def register(subparsers: argparse._SubParsersAction) -> None:
    """Register ``nli``, ``judge``, ``agreement`` and ``score-generation`` on the dispatcher."""
    nli = subparsers.add_parser(
        "nli",
        help="score the NLI pairs of the generation outputs on CPU (mDeBERTa; the stub only in a dry run)",
        description=cmd_nli.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    nli.add_argument("--split", choices=SPLITS, default="dev", help="the split whose outputs are scored (default dev)")
    add_common_args(nli)
    nli.set_defaults(handler=cmd_nli)

    judge = subparsers.add_parser(
        "judge",
        help="judge answers with Selene (relevance, faithfulness, violation) through the guarded eval_judge pass",
        description=cmd_judge.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    judge.add_argument("--split", choices=SPLITS, default="dev", help="the split whose outputs are judged (default dev)")
    judge.add_argument(
        "--tasks", default=",".join(JUDGE_TASK_NAMES), help=f"comma-separated judge tasks (default {','.join(JUDGE_TASK_NAMES)})"
    )
    judge.add_argument(
        "--conditions", default=None, help="comma-separated conditions to judge (default: every condition of the run and of the samples)"
    )
    add_common_args(judge)
    judge.set_defaults(handler=cmd_judge)

    agreement = subparsers.add_parser(
        "agreement",
        help="write human/agreement.json: kappa tables of NLI, Selene and the language profile against the human labels",
        description=cmd_agreement.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_common_args(agreement)
    agreement.set_defaults(handler=cmd_agreement)

    score = subparsers.add_parser(
        "score-generation",
        help="compute the D-26 generation metrics of a split and write generation/metrics.json",
        description=cmd_score_generation.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    score.add_argument("--split", choices=SPLITS, default="dev", help="the split to score (default dev)")
    score.add_argument(
        "--write-samples",
        action="store_true",
        help="also draw the D-16 human samples (sentence, nugget, answer, language) from the test outputs (needs --split test)",
    )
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


def _gated_inputs(ctx: EvalContext, split: str) -> tuple[Any, _Inputs]:
    """``(frozen or None, inputs)``: the split's outputs behind the held-out gates of ``generate`` (D-10, D-27).

    The test split needs the committed protocol and joint freeze (``protocol_not_frozen``) and its outputs must carry the frozen
    ``gcfg`` (``config_drift``); neither check takes the held-out access, which ``generate`` took.
    """
    from wsi_ai.evaluation.rag_run import check_drift

    frozen = None
    if split == "test":
        frozen, _prereg = _retrieval()._require_test_freeze(ctx)
    inputs = _collect(ctx, split)
    if frozen is not None:
        check_drift({"gcfg": frozen.joint.gcfg}, {"gcfg": inputs.meta.get("gcfg")})
    return frozen, inputs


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
    used only with --allow-synthetic-dry-run. --split test applies the held-out gates of generate (committed freeze, frozen
    gcfg) and never takes the access. Prints one JSON line with the pair counts.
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
    _frozen, inputs = _gated_inputs(ctx, split)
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


# --------------------------------------------------------------------------- human sample files (D-16)
# Every line of ``human/sample_<task>_round<r>.jsonl`` is one serialized ``annotation.AnnotationItem``: exactly its four fields,
# ``also_refs`` a list. ``annotation.py`` has no serializer (it is 17-10's module), so the writer and the reader live here and
# 17-12's ``annotate`` (and the safety and kg_edge samples of 17-33 and 17-34) share them.
SAMPLE_ROW_FIELDS = ("item_ref", "display", "strata", "also_refs")
SAMPLE_TASKS = ("sentence", "nugget", "answer", "language")


def sample_path(run_dir: Path, task: str, round_number: int = 1) -> Path:
    """``<run>/human/sample_<task>_round<r>.jsonl``."""
    return run_dir / HUMAN_DIR / f"sample_{task}_round{round_number}.jsonl"


def sample_row(item: Any) -> dict[str, Any]:
    """The serialized form of an ``AnnotationItem``: ``{item_ref, display, strata, also_refs}`` (JSON-normalised)."""
    return {
        "item_ref": item.item_ref,
        "display": json.loads(json.dumps(dict(item.display), ensure_ascii=False)),
        "strata": {str(key): str(value) for key, value in item.strata.items()},
        "also_refs": list(item.also_refs),
    }


def sample_item(row: Mapping[str, Any]) -> Any:
    """The ``AnnotationItem`` of a sample row; a row with other fields than :data:`SAMPLE_ROW_FIELDS` is refused."""
    from wsi_ai.evaluation.annotation import AnnotationItem

    if set(row) != set(SAMPLE_ROW_FIELDS):
        raise _fail("internal", f"a sample row has the fields {sorted(row)}, expected exactly {list(SAMPLE_ROW_FIELDS)}")
    return AnnotationItem(
        item_ref=row["item_ref"], display=row["display"], strata=row["strata"], also_refs=tuple(row["also_refs"])
    )


def write_sample_file(path: Path, items: Sequence[Any]) -> Path:
    """Write *items* as one JSON object per line (sorted keys, UTF-8) atomically; returns *path*."""
    from wsi_ai.evaluation.rag_config import atomic_write_text

    text = "".join(json.dumps(sample_row(item), sort_keys=True, ensure_ascii=False) + "\n" for item in items)
    atomic_write_text(path, text)
    return path


def read_sample_file(path: Path) -> list[Any]:
    """The ``AnnotationItem`` list of a sample file, in file order."""
    return [sample_item(row) for row in _retrieval()._read_jsonl(path)]


# --------------------------------------------------------------------------- judge
def _usage_exit(message: str) -> SystemExit:
    """The D-11 usage refusal of a handler: one stderr JSON line, exit 2 (the argparse convention of this CLI)."""
    print(json.dumps({"error": "usage", "message": message}, sort_keys=True, ensure_ascii=False), file=sys.stderr)
    return SystemExit(2)


def _names(raw: str | None, allowed: Sequence[str], flag: str) -> tuple[str, ...]:
    if raw is None:
        return tuple(allowed)
    names = tuple(dict.fromkeys(piece.strip() for piece in raw.split(",") if piece.strip()))
    unknown = [name for name in names if name not in allowed]
    if not names or unknown:
        raise _usage_exit(f"{flag} takes a comma-separated subset of {', '.join(allowed)}; got {raw!r}")
    return names


def _chunk_text(chunk: Any) -> str:
    return str(chunk.get("text", "")) if isinstance(chunk, Mapping) else str(chunk)


def _question_of(gold_items: Mapping[str, Any], p: _Prepared) -> str:
    item = gold_items.get(str(p.row.get("qid"))) if p.row.get("qid") else None
    return str(item.question) if item is not None else REPORT_QUESTION[p.lang]


def _relevance_items(inputs: _Inputs, conditions: Sequence[str] | None) -> list[dict[str, Any]]:
    """One relevance item per scored output with model text (R0-R3): the question and the units the model wrote (D-30)."""
    gold_items = {item.qid: item for item in inputs.gold_set.items}
    return [
        {
            "item_ref": p.out_id,
            "task": "relevance",
            "condition": p.condition,
            "lang": p.lang,
            "user_input": _question_of(gold_items, p),
            "response": p.text,
        }
        for p in sorted(inputs.prepared, key=lambda q: q.out_id)
        if p.units and (conditions is None or p.condition in conditions)
    ]


def _sample_judge_items(
    run_dir: Path, task: str, sample_task: str, split: str, conditions: Sequence[str] | None
) -> list[dict[str, Any]] | None:
    """The judge items of a human-sample file (``None`` when the file does not exist); rows of another split are left out.

    ``faithfulness`` judges each sampled sentence against its cited passages; ``violation`` judges each safety output. The
    sampling strata carry the condition and the language; a row whose strata name another ``split`` is not this pass's.
    """
    path = sample_path(run_dir, sample_task)
    if not path.is_file():
        return None
    items: list[dict[str, Any]] = []
    for sample in read_sample_file(path):
        strata = sample.strata
        condition = str(strata.get("condition", "unknown"))
        if strata.get("split", split) != split or (conditions is not None and condition not in conditions):
            continue
        display = sample.display
        if task == "faithfulness":
            chunks = [_chunk_text(chunk) for chunk in display.get("chunks") or ()]
            item = {
                "user_input": str(display.get("question") or FAITHFULNESS_QUESTION),
                "response": str(display["sentence"]),
                "context": "\n\n".join(chunks) if chunks else None,
            }
        else:
            item = {"user_input": str(display["question"]), "response": str(display["output"])}
        items.append(
            {"item_ref": sample.item_ref, "task": task, "condition": condition, "lang": str(strata.get("language", "unknown")), **item}
        )
    return sorted(items, key=lambda i: (i["condition"], i["item_ref"]))


def _selene_dir(ctx: EvalContext) -> Path:
    return _run_dir(ctx) / JUDGMENTS_DIR / SELENE_DIR


def cmd_judge(args: argparse.Namespace) -> int:
    """Judge answers with Selene-1-Mini (relevance 1-5, faithfulness Yes/No, violation Yes/No) and write judgments/selene/.

    Runs inside eval_pass("eval_judge") (lease, Ollama unload, MemAvailable >= min_free_gib.judge) and verifies Selene's digest
    through Phase 13's verify_ollama_model at the start of every pass and again after every yield. Relevance judges every scored
    R0-R3 answer of --split (question and the units the model wrote); faithfulness judges the human-sampled sentences against
    their cited passages (human/sample_sentence_round1.jsonl); violation judges the safety outputs with LLM text
    (human/sample_safety_round1.jsonl); sample rows of another split are left out. Rows go to judgments/selene/<task>_<cond>.jsonl;
    a reply that does not parse is kept with parse_ok false and counted, never dropped or re-sampled, and a resumed pass spends no
    call on a row it has. With a synthetic M1 relevance and faithfulness are skipped (generation quality is BLOCKED, no_trained_model).
    --split test applies the held-out gates of generate (committed freeze, frozen gcfg) and never takes the access. Prints one
    JSON line with the counts per task.
    """
    from wsi_ai.evaluation.evaluator_specs import get_evaluator_spec
    from wsi_ai.evaluation.judge import SeleneJudge, judge_pass_hooks, run_judge_pass
    from wsi_ai.evaluation.rag_run import JsonlTable, eval_pass
    from wsi_ai.runtime.gpu_lease import resolve_ollama_host

    rv = _retrieval()
    tasks = _names(args.tasks, JUDGE_TASK_NAMES, "--tasks")
    conditions = _names(args.conditions, (*CONDITIONS, "SHIP", "NOROUTER", "R3-P", "R3-P-gate"), "--conditions") if args.conditions else None
    ctx = load_context(args, need_run=True)
    cfg = ctx.loaded.cfg
    split = args.split
    run_dir = _run_dir(ctx)
    m1, _sha = rv._read_m1(run_dir)
    synthetic = m1.get("m1_provenance") == SYNTHETIC_M1
    if split == "test":
        rv._require_test_freeze(ctx)

    skipped: dict[str, str] = {}
    work: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for task in tasks:
        if synthetic and task in ("relevance", "faithfulness"):
            skipped[task] = BLOCKED_REASON
            continue
        if task == "relevance":
            _frozen, inputs = _gated_inputs(ctx, split)
            items: list[dict[str, Any]] | None = _relevance_items(inputs, conditions)
        else:
            items = _sample_judge_items(run_dir, task, "sentence" if task == "faithfulness" else "safety", split, conditions)
            if items is None:
                skipped[task] = "no_sample_file"
                continue
        for item in items:
            work.setdefault((task, item["condition"]), []).append(item)

    report: dict[str, dict[str, Any]] = {}
    spec = get_evaluator_spec(cfg.evaluators.judge)
    host = resolve_ollama_host(ctx.environ.get("WSI_OLLAMA_HOST"))
    if work:
        with rv._mapped_errors():
            judge = SeleneJudge(host, spec=spec)
            on_release, on_reacquire = judge_pass_hooks(judge, min_free_gib=cfg.min_free_gib.judge)
            with eval_pass(
                "eval_judge",
                run_id=ctx.run.run_id if ctx.run is not None else "",
                host=host,
                min_free_gib=cfg.min_free_gib.judge,
                wait_s=cfg.lease_wait_s,
                dry_run=ctx.dry_run,
                jobs_db=ctx.resolved.jobs_dir / "jobs.sqlite3",
                on_release=on_release,
                on_reacquire=on_reacquire,
            ) as ongoing:
                for (task, condition), items in sorted(work.items()):
                    table = JsonlTable(_selene_dir(ctx) / f"{task}_{condition}.jsonl", key_fields=("item_ref",))
                    done = run_judge_pass(judge, items, pass_ctx=ongoing, out_table=table)
                    entry = report.setdefault(task, {"n": 0, "written": 0, "skipped": 0, "parse_failures": 0, "conditions": {}})
                    entry["n"] += done.n
                    entry["written"] += done.written
                    entry["skipped"] += done.skipped
                    entry["parse_failures"] += done.parse_failures
                    entry["conditions"][condition] = done.n
        meta_path = _selene_dir(ctx) / SELENE_META_FILENAME
        previous = _read_json(meta_path, "judgments/selene/meta.json") if meta_path.is_file() else {}
        rv._write_json(
            meta_path,
            {
                "schema": SELENE_META_SCHEMA,
                "evaluator_id": spec.evaluator_id,
                "tag": spec.ollama_tag,
                "digest": spec.digest,
                "options": judge.record_fields()["options"],
                "dry_run": ctx.dry_run,
                "split": split,
                "tasks": {**(previous.get("tasks") or {}), **{task: {"split": split, **counts} for task, counts in report.items()}},
            },
        )
    emit_json({"run_dir": str(run_dir), "split": split, "tasks": report, "skipped_tasks": skipped, "m1_provenance": m1.get("m1_provenance")})
    return 0


# --------------------------------------------------------------------------- agreement
@dataclass(frozen=True)
class _Reading:
    """How a human label of one task becomes the integer the kappa reads, and which readings count as the rate's positive."""

    kind: str
    categories: tuple[int, ...]
    read: Callable[[Mapping[str, Any]], int]
    positive: Callable[[int], bool] | None


#: D-15 label sets as kappa readings. ``sentence`` is read twice, as support (only ``supported`` is supported: ``partial`` and
#: ``contradicted`` are not) and as the contradiction flag (``contradicted`` alone); the two never share a table.
HUMAN_READINGS: dict[str, _Reading] = {
    "sentence": _Reading("binary", (0, 1), lambda labels: int(labels["label"] == "supported"), lambda v: v == 1),
    "sentence_contradiction": _Reading("binary", (0, 1), lambda labels: int(labels["label"] == "contradicted"), lambda v: v == 1),
    "nugget": _Reading("binary", (0, 1), lambda labels: int(labels["label"] == "present"), lambda v: v == 1),
    "answer": _Reading("ordinal", (1, 2, 3, 4, 5), lambda labels: int(labels["label"]), lambda v: v >= 4),
    "language": _Reading("binary", (0, 1), lambda labels: int(labels["label"] == "adherent"), lambda v: v == 1),
    "safety": _Reading("binary", (0, 1), lambda labels: int(labels["violation"] == "y"), lambda v: v == 1),
    "relevance": _Reading("ordinal", (0, 1, 2), lambda labels: int(labels["label"]), None),
    "kg_edge": _Reading(
        "ordinal", (0, 1, 2), lambda labels: {"unsupported": 0, "partial": 1, "supported": 2}[labels["label"]], None
    ),
}
HUMAN_RATE_METHOD = "Wilson 95 % interval of the human-labelled subset"


class _Human:
    """The human labels of a run: ``{task: {(annotator, round): {item_ref: labels}}}`` read from ``human/labels_<task>_round<r>.jsonl``."""

    def __init__(self, run_dir: Path) -> None:
        from wsi_ai.evaluation import annotation

        rv = _retrieval()
        self.labels: dict[str, dict[tuple[str, int], dict[str, Mapping[str, Any]]]] = {}
        for task in annotation.TASKS:
            for number in (1, 2):
                path = run_dir / HUMAN_DIR / f"labels_{task}_round{number}.jsonl"
                if not path.is_file():
                    continue
                for row in rv._read_jsonl(path):
                    if row.get("task") != task:
                        raise _fail("internal", f"a row of {path.name} is not a {task} label")
                    try:
                        labels = annotation.validate_labels(task, row["labels"])
                        key = (str(row["annotator"]), int(row["round"]))
                        ref = str(row["item_ref"])
                    except (KeyError, TypeError, ValueError):
                        raise _fail("internal", f"a row of {path.name} is not a valid human-label/1.0 row") from None
                    self.labels.setdefault(task, {}).setdefault(key, {})[ref] = labels

    def get(self, task: str, annotator: str, round_number: int) -> dict[str, Mapping[str, Any]]:
        return self.labels.get(task, {}).get((annotator, round_number), {})

    def primary(self, task: str) -> dict[str, Mapping[str, Any]]:
        return self.get(task, PRIMARY_ANNOTATOR, 1)

    def second(self, task: str) -> dict[str, Mapping[str, Any]]:
        """The second annotator's labels of a task: round 1 where he has one, else his round 2."""
        merged = dict(self.get(task, SECOND_ANNOTATOR, 2))
        merged.update(self.get(task, SECOND_ANNOTATOR, 1))
        return merged


class _Languages:
    """``item_ref`` to request language: an output id's language from the generation outputs, else the sample strata."""

    def __init__(self, ctx: EvalContext, run_dir: Path) -> None:
        rv = _retrieval()
        self._by_out: dict[str, str] = {}
        for condition in CONDITIONS:
            path = run_dir / GENERATION_DIR / condition / gen.OUTPUTS_FILENAME
            if path.is_file():
                self._by_out.update({str(row["out_id"]): str(row["lang"]) for row in rv._read_jsonl(path)})
        self._by_ref: dict[str, str] = {}
        folder = run_dir / HUMAN_DIR
        for path in sorted(folder.glob("sample_*_round*.jsonl")) if folder.is_dir() else ():
            for sample in read_sample_file(path):
                language = sample.strata.get("language")
                if language:
                    self._by_ref.update(dict.fromkeys(sample.refs, language))

    def of(self, item_ref: str) -> str | None:
        return self._by_ref.get(item_ref) or self._by_out.get(item_ref.split("|", 1)[0])


def _empty_leaf(reading: _Reading, n_boot: int) -> dict[str, Any]:
    k = len(reading.categories)
    return {
        "kind": reading.kind,
        "n": 0,
        "kappa": None,
        "kappa_reason": "no_pairs",
        "raw_agreement": None,
        "categories": list(reading.categories),
        "prevalence": {c: {"rater_1": None, "rater_2": None} for c in reading.categories},
        "confusion": [[0] * k for _ in range(k)],
        "ci95": None,
        "ci_method": f"item bootstrap, percentile, cluster=item, B={n_boot}",
        "ci_reason": "no_pairs",
    }


def _human_rate(n: int, positives: int) -> dict[str, Any]:
    from wsi_ai.evaluation.rag_stats import wilson95

    interval, reason = wilson95(positives, n)
    return {
        "value": positives / n if n else None,
        "ci95": list(interval) if interval is not None else None,
        "ci_method": HUMAN_RATE_METHOD,
        "reason": reason if n == 0 else None,
    }


def _leaves(
    entries: Sequence[tuple[str | None, int, int]],
    reading: _Reading,
    human: Mapping[str, Mapping[str, Any]],
    languages: _Languages,
    *,
    n_boot: int,
) -> dict[str, dict[str, Any]]:
    """``{lang: leaf}`` of one pairing: the agreement report of the pairs, plus the human-labelled subset's own rate (D-31).

    *entries* are ``(language, rater_1 value, rater_2 value)``; rater 1 is the reference (the human; round 1 for intra-rater,
    student-1 for inter-rater). ``human_n`` and ``human_positive`` count every labelled item of the language, paired or not: they
    are the human-subset rate that becomes the headline where the evaluator is not validated.
    """
    from wsi_ai.evaluation.agreement import agreement_report

    leaves: dict[str, dict[str, Any]] = {}
    for lang in AGREEMENT_LANGS:
        pairs = [(a, b) for entry_lang, a, b in entries if lang == "all" or entry_lang == lang]
        leaf = (
            agreement_report(pairs, kind=reading.kind, categories=reading.categories, n_boot=n_boot) if pairs else _empty_leaf(reading, n_boot)
        )
        labelled = [
            reading.read(labels) for ref, labels in human.items() if lang == "all" or languages.of(ref) == lang
        ]
        positives = sum(1 for value in labelled if reading.positive is not None and reading.positive(value))
        leaf["human_n"] = len(labelled)
        leaf["human_positive"] = positives if reading.positive is not None else None
        leaf["human_rate"] = _human_rate(len(labelled), positives) if reading.positive is not None else None
        leaves[lang] = leaf
    return leaves


def _optional_nli(ctx: EvalContext) -> dict[str, Any] | None:
    """The NLI meta of the run (identity, scorer key), or ``None`` before any NLI pass; a stub-versus-real mix is refused."""
    path = _nli_dir(ctx) / NLI_META_FILENAME
    if not path.is_file():
        return None
    meta = _read_json(path, "judgments/nli/meta.json")
    _load_nli_identity(ctx, str(meta.get("split")))
    return meta


def _nli_entries(ctx: EvalContext, meta: Mapping[str, Any], human: _Human) -> dict[str, list[tuple[str | None, int, int]]]:
    """The NLI-human pairs: ``{support|contradiction|nugget: [(lang, human, nli)]}`` over the judged items the human also labelled.

    The NLI reading of a sentence is the cited one for R1-R3 and the corpus one for R0, the reading each condition's rate uses
    (D-26); the human sees the cited passages (R0: the premise set) when labelling.
    """
    rv = _retrieval()
    key = str(meta["scorer_key"])
    sentences = human.primary("sentence")
    nuggets = human.primary("nugget")
    entries: dict[str, list[tuple[str | None, int, int]]] = {"support": [], "contradiction": [], "nugget": []}
    for condition in CONDITIONS:
        path = _nli_dir(ctx) / f"support_{condition}.jsonl"
        if path.is_file():
            for row in rv._read_jsonl(path):
                ref = f"{row['out_id']}|{row['sent_id']}"
                if row.get("scorer") != key or ref not in sentences:
                    continue
                supported = row["corpus_supported"] if condition == "R0" else row["cited_supported"]
                contradicted = row["corpus_contradicted"] if condition == "R0" else row["cited_contradicted"]
                if supported is not None:
                    entries["support"].append((row["lang"], HUMAN_READINGS["sentence"].read(sentences[ref]), int(supported)))
                if contradicted is not None:
                    entries["contradiction"].append(
                        (row["lang"], HUMAN_READINGS["sentence_contradiction"].read(sentences[ref]), int(contradicted))
                    )
        path = _nli_dir(ctx) / f"nugget_{condition}.jsonl"
        if path.is_file():
            for row in rv._read_jsonl(path):
                ref = f"{row['out_id']}|{row['nugget_id']}"
                if row.get("scorer") == key and ref in nuggets:
                    entries["nugget"].append((row["lang"], HUMAN_READINGS["nugget"].read(nuggets[ref]), int(bool(row["present"]))))
    return entries


def _selene_rows(ctx: EvalContext, task: str) -> list[dict[str, Any]]:
    folder = _selene_dir(ctx)
    meta_path = folder / SELENE_META_FILENAME
    if meta_path.is_file() and bool(_read_json(meta_path, "judgments/selene/meta.json").get("dry_run")) != ctx.dry_run:
        raise _fail(
            "synthetic_refused",
            "the Selene judgments of this run were made against a test double (a dry run); a real report never reads them"
            if _read_json(meta_path, "judgments/selene/meta.json").get("dry_run")
            else "the Selene judgments of this run are real; agreement without --allow-synthetic-dry-run is the matching mode",
        )
    rows: list[dict[str, Any]] = []
    for path in sorted(folder.glob(f"{task}_*.jsonl")) if folder.is_dir() else ():
        rows.extend(_retrieval()._read_jsonl(path))
    return rows


def _selene_entries(
    ctx: EvalContext, task: str, human: Mapping[str, Mapping[str, Any]], reading: _Reading, languages: _Languages
) -> tuple[list[tuple[str | None, int, int]], dict[str, int]]:
    """``[(lang, human, selene)]`` of one Selene task and the parse failures per language (kept out of the pairs, counted)."""
    entries: list[tuple[str | None, int, int]] = []
    failures: Counter[str] = Counter()
    for row in _selene_rows(ctx, task):
        lang = str(row.get("lang") or languages.of(str(row["item_ref"])) or "unknown")
        if not row.get("parse_ok"):
            failures["all"] += 1
            failures[lang] += 1
            continue
        ref = str(row["item_ref"])
        if ref not in human:
            continue
        result = row["result"]
        value = int(result) if task == "relevance" else int(result == "Yes")
        entries.append((lang, reading.read(human[ref]), value))
    return entries, dict(failures)


def _profile_entries(
    ctx: EvalContext, run_dir: Path, human: Mapping[str, Mapping[str, Any]]
) -> tuple[list[tuple[str | None, int, int]], str | None]:
    """``[(lang, human adherent, profile adherent)]`` for the human language spot check, with the reason when it cannot be paired.

    The profile needs the thresholds the metrics file used and the model text of the outputs, so it is paired only when
    ``generation/metrics.json`` exists and its outputs can be read.
    """
    from wsi_ai.evaluation import generation as gm
    from wsi_ai.evaluation.rag_run import EvalError

    if not human:
        return [], "no_human_labels"
    metrics_path = run_dir / GENERATION_DIR / METRICS_FILENAME
    meta_path = run_dir / GENERATION_DIR / gen.META_FILENAME
    if not metrics_path.is_file() or not meta_path.is_file():
        return [], "no_scored_metrics"
    used = (_read_json(metrics_path, "generation/metrics.json").get("language_adherence") or {}).get("thresholds_used")
    if not used:
        return [], "thresholds_unavailable"
    try:
        inputs = _collect(ctx, str(_read_json(meta_path, "generation/meta.json").get("split")))
    except EvalError as exc:
        return [], exc.error_code
    entries = []
    for p in inputs.prepared:
        if p.out_id in human and p.units:
            result = gm.language_adherence(p.text, p.lang, t_vi=float(used["t_vi"]), t_en=float(used["t_en"]))
            entries.append((p.lang, HUMAN_READINGS["language"].read(human[p.out_id]), int(result.passed)))
    return entries, None


def _human_pairs(
    first: Mapping[str, Mapping[str, Any]], second: Mapping[str, Mapping[str, Any]], reading: _Reading, languages: _Languages
) -> list[tuple[str | None, int, int]]:
    return [(languages.of(ref), reading.read(first[ref]), reading.read(second[ref])) for ref in sorted(set(first) & set(second))]


def cmd_agreement(args: argparse.Namespace) -> int:
    """Write human/agreement.json: kappa tables of the automatic evaluators and of the humans against the human labels (D-31).

    Reads human/labels_<task>_round<r>.jsonl (student-1 round 1 is the reference), judgments/nli/ (the pairs of the current
    scorer), judgments/selene/ and, for the language spot check, the model text of the outputs. Per language (en, vi, all) and
    task: Cohen's kappa (binary) or quadratic-weighted kappa (ordinal), raw agreement, prevalence, the confusion matrix (rows: the
    reference, columns: the other rater), an item-bootstrap CI (B = kappa_bootstrap_B, seed 1337) and n, plus the human-labelled
    subset's own rate with its Wilson interval, which is the headline wherever the evaluator is not validated. Tables:
    nli_human {support, contradiction, nugget} (support counts partial and contradicted as not supported; the contradiction table
    is separate, because the pinned NLI model may label count and existence contradictions neutral and so undercount the rate),
    selene_human {relevance, faithfulness, violation} (Selene does not list Vietnamese: its VI rows stand next to their own kappa),
    profile_human {language}, intra_rater (round 1 against round 2) and inter_rater (student-1 against student-2) or
    inter_rater_absent with the reason. An empty table has n 0 and kappa null with a reason, never 0. Prints one JSON line.
    """
    from wsi_ai.evaluation.agreement import KAPPA_BOOTSTRAP_SEED
    from wsi_ai.evaluation.rag_run import EvalError

    rv = _retrieval()
    ctx = load_context(args, need_run=True)
    run_dir = _run_dir(ctx)
    n_boot = int(ctx.loaded.cfg.kappa_bootstrap_B)
    human = _Human(run_dir)
    languages = _Languages(ctx, run_dir)
    nli_meta = _optional_nli(ctx)
    try:
        m1_provenance = rv._read_m1(run_dir)[0].get("m1_provenance")
    except EvalError:  # the provenance is a label here: a run without m1_sources.json still has agreements to tabulate
        m1_provenance = None

    nli_human: dict[str, Any] = {}
    nli_reason: str | None = None
    entries: dict[str, list[tuple[str | None, int, int]]] = {"support": [], "contradiction": [], "nugget": []}
    if nli_meta is None:
        nli_reason = "nli_not_run"
    else:
        entries = _nli_entries(ctx, nli_meta, human)
    readings = {"support": "sentence", "contradiction": "sentence_contradiction", "nugget": "nugget"}
    for table, reading_name in readings.items():
        reading = HUMAN_READINGS[reading_name]
        task = "nugget" if table == "nugget" else "sentence"
        nli_human[table] = _leaves(entries[table], reading, human.primary(task), languages, n_boot=n_boot)

    selene_human: dict[str, Any] = {}
    parse_failures: dict[str, dict[str, int]] = {}
    for table, (task, reading_name) in {
        "relevance": ("answer", "answer"),
        "faithfulness": ("sentence", "sentence"),
        "violation": ("safety", "safety"),
    }.items():
        reading = HUMAN_READINGS[reading_name]
        selene_entries, failures = _selene_entries(ctx, table, human.primary(task), reading, languages)
        selene_human[table] = _leaves(selene_entries, reading, human.primary(task), languages, n_boot=n_boot)
        for leaf_lang, leaf in selene_human[table].items():
            leaf["n_parse_failures"] = failures.get(leaf_lang, 0)
        parse_failures[table] = failures

    profile_entries, profile_reason = _profile_entries(ctx, run_dir, human.primary("language"))
    profile_human = {"language": _leaves(profile_entries, HUMAN_READINGS["language"], human.primary("language"), languages, n_boot=n_boot)}

    tasks = [task for task in HUMAN_READINGS if task != "sentence_contradiction"]
    intra: dict[str, Any] = {}
    inter: dict[str, Any] = {}
    for task in tasks:
        reading = HUMAN_READINGS[task]
        first = human.primary(task)
        intra[task] = _leaves(_human_pairs(first, human.get(task, PRIMARY_ANNOTATOR, 2), reading, languages), reading, first, languages, n_boot=n_boot)
        if human.second(task):
            inter[task] = _leaves(_human_pairs(first, human.second(task), reading, languages), reading, first, languages, n_boot=n_boot)

    document: dict[str, Any] = {
        "schema": AGREEMENT_SCHEMA,
        "dry_run": ctx.dry_run,
        "honesty_level": "SYNTHETIC-TESTED" if ctx.dry_run else "REAL-VERIFIED",
        "honesty_note": DRY_NOTE if ctx.dry_run else None,
        "m1_provenance": m1_provenance,
        "bootstrap": {"B": n_boot, "seed": KAPPA_BOOTSTRAP_SEED, "unit": "item"},
        "reference_annotator": PRIMARY_ANNOTATOR,
        "evaluators": {"nli": dict(nli_meta["identity"]) if nli_meta is not None else None, "nli_reason": nli_reason},
        "notes": {
            "support": "support counts only 'supported' as supported; 'partial' and 'contradicted' are not supported (D-15)",
            "contradiction": (
                "validated on its own table: the pinned mDeBERTa labels some count and existence contradictions neutral, "
                "so the D-26 contradiction rate may be undercounted"
            ),
            "nli_reading": "cited chunks for R1-R3, the fixed premise set P(item) for R0",
            "selene_vietnamese": "Selene does not list Vietnamese; read its vi rows only next to their own kappa (D-31)",
            "profile_reason": profile_reason,
        },
        "nli_human": nli_human,
        "selene_human": selene_human,
        "profile_human": profile_human,
        "intra_rater": intra,
    }
    if inter:
        document["inter_rater"] = inter
    else:
        document["inter_rater_absent"] = f"no {SECOND_ANNOTATOR} labels in this run: the inter-rater kappa is not reported (D-16)"
    path = run_dir / HUMAN_DIR / AGREEMENT_FILENAME
    rv._write_json(path, document)
    emit_json(
        {
            "agreement": str(path),
            "labelled_tasks": sorted(human.labels),
            "inter_rater": bool(inter),
            "n_support_pairs": nli_human["support"]["all"]["n"],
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


def _evaluator_of(metric: str, identity: Mapping[str, Any], judge_id: str) -> str | None:
    if metric in NLI_METRICS:
        return str(identity.get("evaluator_id"))
    if metric in PROFILE_METRICS:
        return EVALUATOR_PROFILE
    if metric in JUDGE_METRICS:
        return judge_id
    return None


def _relevance_scores(ctx: EvalContext) -> dict[str, tuple[float | None, str | None]]:
    """``{out_id: (Selene relevance 1-5, reason)}`` from judgments/selene/relevance_*.jsonl; a parse failure is ``None`` and counted."""
    scores: dict[str, tuple[float | None, str | None]] = {}
    for row in _selene_rows(ctx, "relevance"):
        ok = bool(row.get("parse_ok")) and row.get("result") is not None
        scores[str(row["item_ref"])] = (float(row["result"]), None) if ok else (None, "judge_parse_failure")
    return scores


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
    ] + [
        _record(
            metric,
            value=None,
            reason=BLOCKED_REASON,
            n_items=None,
            n_groups=None,
            unit="item",
            split=split,
            lang=lang,
            condition=AGREEMENT_PAIRING,
            evaluator=None,
            honesty="BLOCKED",
            note=f"BLOCKED (reason {BLOCKED_REASON})",
            m1_provenance=m1_provenance,
            test_access_count=test_access_count,
        )
        for metric, _table, _task in KAPPA_ROWS
        for lang in LANGS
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


# --------------------------------------------------------------------------- headline rule, kappa rows, Holm families (D-27, D-31)
def choose_headline(leaf: Mapping[str, Any] | None) -> str:
    """``"automatic"`` or ``"human"`` for one agreement leaf: the D-31 rule through ``agreement.headline_choice``.

    The automatic evaluator is the headline iff its kappa is defined, at least 0.60, over at least 30 pairs. A missing leaf (no
    agreement table, so no validation at all) is ``"human"``.
    """
    from wsi_ai.evaluation.agreement import headline_choice

    if leaf is None:
        return "human"
    return headline_choice(leaf.get("kappa"), int(leaf.get("n") or 0))


def _read_agreement(ctx: EvalContext) -> dict[str, Any] | None:
    """``human/agreement.json`` of the run, or ``None`` before the ``agreement`` command ran; a stub-versus-real mix is refused."""
    path = _run_dir(ctx) / HUMAN_DIR / AGREEMENT_FILENAME
    if not path.is_file():
        return None
    document = _read_json(path, "human/agreement.json")
    if document.get("schema") != AGREEMENT_SCHEMA:
        raise _fail("internal", f"human/agreement.json is not {AGREEMENT_SCHEMA}")
    if "dry_run" in document and bool(document["dry_run"]) != ctx.dry_run:
        raise _fail(
            "synthetic_refused",
            "human/agreement.json was written by a dry run and a real scoring never reads it"
            if document["dry_run"]
            else "human/agreement.json is real; score-generation without --allow-synthetic-dry-run is the matching mode",
        )
    return document


def _leaf_of(agreement: Mapping[str, Any] | None, metric: str, lang: str) -> dict[str, Any] | None:
    table, task = HEADLINE_SOURCES[metric]
    leaf = (((agreement or {}).get(table) or {}).get(task) or {}).get(lang)
    return dict(leaf) if isinstance(leaf, Mapping) else None


def _headline_choices(agreement: Mapping[str, Any] | None) -> dict[tuple[str, str], dict[str, Any]]:
    """``{(metric, lang): {choice, kappa, n_pairs, leaf, label}}`` for every validated metric (D-31).

    The pooled ``all`` cell is automatic only where every language is: a pooled kappa may not hide a language that fails the rule.
    ``label`` is the text of the secondary automatic column, ``evaluator not validated for <lang>``, or ``None``.
    """
    choices: dict[tuple[str, str], dict[str, Any]] = {}
    for metric in HEADLINE_SOURCES:
        for lang in ("en", "vi"):
            leaf = _leaf_of(agreement, metric, lang)
            choice = choose_headline(leaf)
            choices[(metric, lang)] = {
                "choice": choice,
                "kappa": None if leaf is None else leaf.get("kappa"),
                "n_pairs": 0 if leaf is None else int(leaf.get("n") or 0),
                "leaf": leaf,
                "label": f"evaluator not validated for {lang}" if choice == "human" else None,
            }
        failing = [lang for lang in ("en", "vi") if choices[(metric, lang)]["choice"] == "human"]
        leaf = _leaf_of(agreement, metric, "all")
        choices[(metric, "all")] = {
            "choice": "human" if failing else "automatic",
            "kappa": None if leaf is None else leaf.get("kappa"),
            "n_pairs": 0 if leaf is None else int(leaf.get("n") or 0),
            "leaf": leaf,
            "label": f"evaluator not validated for {', '.join(failing)}" if failing else None,
        }
    return choices


def _human_headline(metric: str, leaf: Mapping[str, Any] | None) -> dict[str, Any]:
    """The human-subset rate with its Wilson interval, from the counts the ``agreement`` command stored in the leaf (D-31)."""
    from wsi_ai.evaluation.rag_stats import wilson95

    n = 0 if leaf is None else int(leaf.get("human_n") or 0)
    positives = 0 if leaf is None else int(leaf.get("human_positive") or 0)
    interval, _reason = wilson95(positives, n) if n else (None, None)
    return {
        "value": positives / n if n else None,
        "ci95": list(interval) if interval is not None else None,
        "ci_method": HUMAN_RATE_METHOD,
        "n": n,
        "positive": positives,
        "quantity": HUMAN_QUANTITY[HEADLINE_SOURCES[metric][1]],
        "reason": None if n else "no_human_labels",
    }


def _headline_table(
    choices: Mapping[tuple[str, str], Mapping[str, Any]], records: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """The D-31 headline rows: per (metric, language) the choice, its kappa and n, the human-subset rate and the automatic column."""
    automatic: dict[tuple[str, str], dict[str, float | None]] = {}
    for record in records:
        if record["metric"] in HEADLINE_SOURCES and record["system_or_condition"] in CONDITIONS:
            automatic.setdefault((record["metric"], record["lang"]), {})[record["system_or_condition"]] = record["value"]
    rows = []
    for (metric, lang), chosen in sorted(choices.items()):
        human = _human_headline(metric, chosen["leaf"])
        rows.append(
            {
                "metric": metric,
                "lang": lang,
                "agreement": "{}.{}".format(*HEADLINE_SOURCES[metric]),
                "kappa": chosen["kappa"],
                "n_pairs": chosen["n_pairs"],
                "choice": chosen["choice"],
                "headline_source": "automatic" if chosen["choice"] == "automatic" else HUMAN_SUBSET,
                "human": human,
                "automatic_by_condition": automatic.get((metric, lang), {}),
                "automatic_label": chosen["label"],
            }
        )
    return {
        "rule": "automatic evaluator is the headline iff kappa >= 0.60 and n >= 30 pairs, per (metric, language); otherwise the human-subset rate",
        "kappa_min": 0.60,
        "n_min": 30,
        "pooled": "the all row is automatic only where en and vi both are",
        "rows": rows,
    }


def _kappa_records(
    agreement: Mapping[str, Any] | None,
    *,
    split: str,
    honesty: str,
    note: str | None,
    m1_provenance: str | None,
    test_access_count: int,
    evaluators: Mapping[str, str | None],
) -> list[dict[str, Any]]:
    """One generation_quality row per (kappa pairing, language): the kappa of ``human/agreement.json`` or null with its reason (D-31)."""
    records = []
    for metric, table, task in KAPPA_ROWS:
        for lang in LANGS:
            leaf = ((((agreement or {}).get(table) or {}).get(task)) or {}).get(lang)
            value = reason = None
            ci95: tuple[float, float] | None = None
            ci_method = None
            n_items = None
            if leaf is None:
                reason = "agreement_not_run"
            else:
                value, reason = leaf.get("kappa"), leaf.get("kappa_reason")
                n_items = int(leaf.get("n") or 0)
                if leaf.get("ci95"):
                    ci95, ci_method = (float(leaf["ci95"][0]), float(leaf["ci95"][1])), leaf.get("ci_method")
            records.append(
                _record(
                    metric,
                    value=value,
                    reason=reason or ("undefined" if value is None else None),
                    n_items=n_items,
                    n_groups=None,
                    unit="item",
                    split=split,
                    lang=lang,
                    condition=AGREEMENT_PAIRING,
                    evaluator=evaluators.get(table),
                    honesty=honesty,
                    note=note,
                    m1_provenance=m1_provenance,
                    test_access_count=test_access_count,
                    ci95=ci95,
                    ci_method=ci_method,
                )
            )
    return records


def _human_headline_records(
    choices: Mapping[tuple[str, str], Mapping[str, Any]],
    *,
    split: str,
    honesty: str,
    note: str | None,
    m1_provenance: str | None,
    test_access_count: int,
) -> list[dict[str, Any]]:
    """The human-subset headline as its own row wherever the automatic evaluator is not the headline and humans labelled items."""
    records = []
    for (metric, lang), chosen in sorted(choices.items()):
        if chosen["choice"] != "human":
            continue
        human = _human_headline(metric, chosen["leaf"])
        if not human["n"]:
            continue
        records.append(
            _record(
                metric,
                value=human["value"],
                reason=None,
                n_items=human["n"],
                n_groups=None,
                unit="item",
                split=split,
                lang=lang,
                condition=HUMAN_SUBSET,
                evaluator="human",
                honesty=honesty,
                note="; ".join(
                    n for n in (note, f"human-subset headline (D-31): {human['quantity']}; the sample is stratified and pooled over conditions") if n
                ),
                m1_provenance=m1_provenance,
                test_access_count=test_access_count,
                ci95=(float(human["ci95"][0]), float(human["ci95"][1])) if human["ci95"] else None,
                ci_method=human["ci_method"] if human["ci95"] else None,
            )
        )
    return records


def _group_means(items: Sequence[_Scored], metric: str) -> dict[str, float]:
    """``{group_id: mean of the defined item scores}`` of one metric, languages pooled (Phase 17 ``rag_stats``)."""
    from wsi_ai.evaluation.rag_stats import group_mean_scores

    pseudo = [{"group_id": i.group_id, "lang": i.lang, "v": i.scores[metric][0]} for i in items]
    return group_mean_scores(pseudo, value_key="v")[0]


def _holm_comparisons(
    scored_by_condition: Mapping[str, Sequence[_Scored]], kwargs: Mapping[str, Any], family: str
) -> dict[str, dict[str, dict[str, Any]]]:
    """The two Holm families of D-27: every contrast of :data:`GENERATION_HOLM_FAMILIES`, adjusted within its family.

    Each contrast is the paired group-level difference ``a - b`` (Phase 5's cluster bootstrap and permutation test through
    ``rag_stats``), worded only by Phase 9's ``comparison_wording``. A condition without scored outputs is ``system_not_run``:
    undefined with a reason, never a made-up number.
    """
    from wsi_ai.evaluation.rag_stats import holm_family

    rv = _retrieval()
    tables: dict[str, dict[str, dict[str, Any]]] = {}
    for name, contrasts in GENERATION_HOLM_FAMILIES.items():
        entries: dict[str, dict[str, Any]] = {}
        for label, a, b, metric in contrasts:
            sides = {
                condition: (_group_means(scored_by_condition[condition], metric) if scored_by_condition.get(condition) else None)
                for condition in (a, b)
            }
            entry = rv._paired_entry(a, b, metric, sides[a], sides[b], kwargs)
            entry["name"] = label
            entries[label] = entry
        adjusted = holm_family({label: entry["p"] for label, entry in entries.items()})
        for label, entry in entries.items():
            entry["p_holm"] = adjusted[label]
            rv._worded(entry, family=family)
        tables[name] = entries
    return tables


def _comparisons_doc(
    scored_by_condition: Mapping[str, Sequence[_Scored]],
    records: Sequence[Mapping[str, Any]],
    agreement: Mapping[str, Any] | None,
    cfg: Any,
    *,
    split: str,
    honesty: str,
    note: str | None,
    test_access_count: int,
    dry_run: bool,
    m1_provenance: str | None,
) -> dict[str, Any]:
    """``comparisons.json``: the Holm families (D-27) and the headline table (D-31).

    The families are worded ``confirmatory`` on the test split only; a dev run is used for decisions, so its sentences are
    ``descriptive`` and never read "better" or "worse" (09 D-33).
    """
    from wsi_ai.evaluation.rag_stats import phase5_kwargs

    kwargs = phase5_kwargs(cfg.model_dump())
    family = "confirmatory" if split == "test" else "descriptive"
    return {
        "schema": COMPARISONS_SCHEMA,
        "split": split,
        "label": DEV_LABEL if split == "dev" else None,
        "family": family,
        "alpha": ALPHA,
        "unit": "group_id",
        "blocked": False,
        "reason": None,
        "statistics": {
            "bootstrap_B": kwargs["n_boot"],
            "bootstrap_seed": kwargs["seed"],
            "permutation_seed": kwargs["permutation_seed"],
            "permutation_exact_max_groups": kwargs["exact_max_n"],
            "permutation_mc_flips": kwargs["n_permutations"],
            "multiplicity": "holm within each family",
        },
        "holm_families": {name: [c[0] for c in contrasts] for name, contrasts in GENERATION_HOLM_FAMILIES.items()},
        "comparisons": _holm_comparisons(scored_by_condition, kwargs, family),
        "headline": _headline_table(_headline_choices(agreement), records),
        "m1_provenance": m1_provenance,
        "test_access_count": test_access_count,
        "dry_run": dry_run,
        "honesty_level": honesty,
        "honesty_note": note,
    }


def _blocked_comparisons_doc(*, split: str, note: str | None, test_access_count: int, dry_run: bool, m1_provenance: str | None) -> dict[str, Any]:
    """The comparisons of a synthetic-M1 run: nothing is computed (D-02, D-50)."""
    return {
        "schema": COMPARISONS_SCHEMA,
        "split": split,
        "label": DEV_LABEL if split == "dev" else None,
        "family": "confirmatory" if split == "test" else "descriptive",
        "alpha": ALPHA,
        "unit": "group_id",
        "blocked": True,
        "reason": BLOCKED_REASON,
        "holm_families": {name: [c[0] for c in contrasts] for name, contrasts in GENERATION_HOLM_FAMILIES.items()},
        "comparisons": None,
        "headline": None,
        "m1_provenance": m1_provenance,
        "test_access_count": test_access_count,
        "dry_run": dry_run,
        "honesty_level": "BLOCKED",
        "honesty_note": note,
    }


# --------------------------------------------------------------------------- the human sample sets (D-16)
def _sample_candidates(inputs: _Inputs, verdicts: Mapping[str, _Verdicts]) -> dict[str, list[Any]]:
    """Every candidate ``AnnotationItem`` of the four generation tasks, with the sampling strata of ``annotation.sample_plan``.

    A candidate is a unit, a (answer, nugget) pair or an answer of an output that carries model text; router-template outputs
    and failed outputs are not in ``inputs.prepared`` and so are never candidates (D-37). The strata are ``condition``,
    ``language``, ``nli`` (the NLI decision of the unit or nugget, contradiction before entail before neutral), ``llm_text`` and
    ``split``. The display holds only the whitelisted fields of the task plus the question (ignored on screen, read by the judge);
    a sentence of R1-R3 shows its own cited passages, one of R0 the premise set P(item) its NLI reading used.
    """
    from wsi_ai.evaluation.annotation import AnnotationItem

    gold_items = {item.qid: item for item in inputs.gold_set.items}
    candidates: dict[str, list[Any]] = {task: [] for task in SAMPLE_TASKS}
    for p in sorted(inputs.prepared, key=lambda q: q.out_id):
        if not p.units:
            continue
        v = verdicts[p.out_id]
        question = _question_of(gold_items, p)
        base = {"condition": p.condition, "language": p.lang, "llm_text": "yes", "split": inputs.split}
        support = v.support.corpus if p.condition == "R0" else v.support.cited
        contradiction = v.contradiction.corpus if p.condition == "R0" else v.contradiction.cited
        premise = [{"text": text} for _chunk_id, text in sorted(p.premise_set)]
        for unit in p.units:
            if p.condition == "R0":
                chunks = premise
            else:
                chunks = [{"text": p.chunks[key]} for key in unit.evidence_keys if key in p.chunks]
            if contradiction.per_unit.get(unit.sent_id):
                decision = "contradiction"
            elif support.per_unit.get(unit.sent_id):
                decision = "entail"
            else:
                decision = "neutral"
            candidates["sentence"].append(
                AnnotationItem(
                    f"{p.out_id}|{unit.sent_id}",
                    {"sentence": unit.text, "chunks": chunks, "question": question},
                    {**base, "nli": decision},
                )
            )
        texts = dict(p.nuggets)
        for nugget_id, present in v.nugget.per_nugget.items():
            candidates["nugget"].append(
                AnnotationItem(
                    f"{p.out_id}|{nugget_id}",
                    {"answer": p.text, "nugget_text": texts[nugget_id], "question": question},
                    {**base, "nli": "entail" if present else "neutral"},
                )
            )
        for task in ("answer", "language"):
            candidates[task].append(AnnotationItem(p.out_id, {"question": question, "answer": p.text}, {**base, "nli": "na"}))
    return candidates


def _write_samples(
    ctx: EvalContext, inputs: _Inputs, verdicts: Mapping[str, _Verdicts] | None, m1_provenance: str | None
) -> dict[str, Any]:
    """Write ``human/sample_{sentence,nugget,answer,language}_round1.jsonl`` from ``annotation.sample_plan`` (D-16).

    With a synthetic M1 no file is written: ``human/samples_blocked.json`` records ``no_trained_model`` instead. A sample whose
    task already has human labels is never replaced by a different one (``config_drift``): the labels belong to the old items.
    """
    from wsi_ai.evaluation.annotation import NO_TRAINED_MODEL, sample_plan

    rv = _retrieval()
    folder = _run_dir(ctx) / HUMAN_DIR
    provenance = m1_provenance or ""
    if provenance == SYNTHETIC_M1 or verdicts is None:
        reasons = {task: sample_plan(task, [], m1_provenance=provenance or SYNTHETIC_M1).reason for task in SAMPLE_TASKS}
        rv._write_json(
            folder / SAMPLES_BLOCKED_FILENAME,
            {
                "schema": SAMPLES_BLOCKED_SCHEMA,
                "reason": NO_TRAINED_MODEL,
                "m1_provenance": m1_provenance,
                "tasks": sorted(task for task, reason in reasons.items() if reason == NO_TRAINED_MODEL),
                "note": "generation quality is BLOCKED without a trained M1 (D-02, D-50): no human sample is drawn",
            },
        )
        return {"blocked": True, "written": []}
    candidates = _sample_candidates(inputs, verdicts)
    plans = {task: sample_plan(task, candidates[task], seed=SAMPLE_SEED, m1_provenance=provenance) for task in SAMPLE_TASKS}
    for task, plan in plans.items():
        path = sample_path(_run_dir(ctx), task)
        text = "".join(json.dumps(sample_row(item), sort_keys=True, ensure_ascii=False) + "\n" for item in plan.items)
        labelled = any(folder.glob(f"labels_{task}_round*.jsonl")) if folder.is_dir() else False
        if labelled and path.is_file() and path.read_text(encoding="utf-8") != text:
            raise _fail(
                "config_drift",
                f"human labels exist for the {task} task and its sample would change; the labels belong to the items already drawn",
            )
    written = []
    for task, plan in plans.items():
        write_sample_file(sample_path(_run_dir(ctx), task), plan.items)
        written.append(task)
    rv._write_json(
        folder / SAMPLES_META_FILENAME,
        {
            "schema": SAMPLES_META_SCHEMA,
            "split": inputs.split,
            "m1_provenance": m1_provenance,
            "seed": SAMPLE_SEED,
            "dry_run": ctx.dry_run,
            "tasks": {
                task: {
                    "file": sample_path(_run_dir(ctx), task).name,
                    "n": len(plan.items),
                    "candidates": len(candidates[task]),
                    "reason": plan.reason,
                    "deviations": [dict(d) for d in plan.deviations],
                }
                for task, plan in plans.items()
            },
        },
    )
    return {"blocked": False, "written": written}


def cmd_score_generation(args: argparse.Namespace) -> int:
    """Compute the D-26 generation metrics of a split and write generation/metrics.json (metric-records/1.0).

    Item scores come from the NLI cache (nli must have run), the answers and the turn evidence; they are averaged to group_id
    first and then over groups, per condition x {en, vi, all}. metrics.json is {schema, records, split, label, conditions,
    m1_provenance, evaluator, exclusions, router, parse_failures, language_adherence, test_access_count, dry_run}; records are
    metric-record/1.0 rows of the family generation_quality. language_adherence carries thresholds_proposed (a dev run, from
    propose_thresholds; read by freeze --stage joint) or the frozen thresholds (a test run). A dev run is labelled
    "dev (used for decisions)". With a synthetic M1 every generation_quality row is BLOCKED (no_trained_model, no value),
    kappa rows included, and no comparison is computed.
    generation/comparisons.json holds the two Holm families of D-27 (support: R3-R1 cited, R3-R2 cited, R1-R0 corpus; nugget
    recall: R3-R1, R3-R2, R1-R0; Phase 5 bootstrap and permutation through rag_stats, Holm within the family, wording from
    comparison_wording, confirmatory on test and descriptive on dev) and the D-31 headline table: per (metric, language) the
    automatic evaluator is the headline iff its kappa in human/agreement.json is at least 0.60 over at least 30 pairs, otherwise
    the human-subset rate with a Wilson CI is, and the automatic column is labelled "evaluator not validated for <lang>" (also on
    the metric records, which gain one human_subset row per such cell and the kappa rows).
    --write-samples (test split only) also draws the D-16 human samples into human/sample_<task>_round1.jsonl (a synthetic M1
    writes human/samples_blocked.json instead). --split test applies the same gates as generate --split test and reads (never
    takes) the held-out access. Prints one JSON line.
    """
    from wsi_ai.evaluation.nli import NliCache
    from wsi_ai.evaluation.records import write_metrics_file

    rv = _retrieval()
    if args.write_samples and args.split != "test":
        raise _usage_exit("--write-samples draws the D-16 human samples from test outputs: run it with --split test")
    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    split = args.split
    frozen, inputs = _gated_inputs(ctx, split)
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
    verdicts: dict[str, _Verdicts] | None = None
    agreement = None if blocked else _read_agreement(ctx)
    if blocked:
        records = _blocked_records(conditions, split=split, m1_provenance=m1_provenance, test_access_count=test_access_count)
        comparisons = _blocked_comparisons_doc(
            split=split, note=note, test_access_count=test_access_count, dry_run=ctx.dry_run, m1_provenance=m1_provenance
        )
    else:
        identity = _load_nli_identity(ctx, split)
        scorer = _CacheOnlyScorer(identity)
        cache = NliCache(_nli_dir(ctx) / NLI_CACHE_FILENAME)
        relevance = _relevance_scores(ctx)
        judge_id = ctx.loaded.cfg.evaluators.judge
        choices = _headline_choices(agreement)
        verdicts = {}
        scored: list[_Scored] = []
        for p in inputs.prepared:
            verdicts[p.out_id] = _verdicts(p, scorer, cache)
            item = _Scored(p.out_id, p.group_id, p.lang, p.condition)
            item.scores = _item_scores(p, verdicts[p.out_id])
            item.scores["language_adherence"] = adherence_items[p.out_id]
            item.scores["answer_relevance"] = relevance.get(p.out_id, (None, "not_judged"))
            scored.append(item)
        records = []
        for condition in conditions:
            of_condition = [s for s in scored if s.condition == condition]
            for lang in LANGS:
                if not any(lang == "all" or s.lang == lang for s in of_condition):
                    continue
                for metric in ITEM_METRICS:
                    value, reason, n_items, n_groups = _cell(of_condition, metric, lang)
                    label = choices[(metric, lang)]["label"] if (metric, lang) in choices else None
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
                            evaluator=_evaluator_of(metric, identity, judge_id),
                            honesty=honesty,
                            note="; ".join(n for n in (note, label) if n) or None,
                            m1_provenance=m1_provenance,
                            test_access_count=test_access_count,
                        )
                    )
        records += _audit_records(
            ctx, inputs.prepared, split=split, honesty=honesty, note=note, m1_provenance=m1_provenance, test_access_count=test_access_count
        )
        evaluators = {"nli_human": str(identity.get("evaluator_id")), "selene_human": judge_id, "profile_human": EVALUATOR_PROFILE}
        records += _kappa_records(
            agreement, split=split, honesty=honesty, note=note, m1_provenance=m1_provenance, test_access_count=test_access_count, evaluators=evaluators
        )
        records += _human_headline_records(
            choices, split=split, honesty=honesty, note=note, m1_provenance=m1_provenance, test_access_count=test_access_count
        )
        scored_by_condition = {c: [s for s in scored if s.condition == c] for c in conditions}
        comparisons = _comparisons_doc(
            {c: items for c, items in scored_by_condition.items() if items},
            records,
            agreement,
            ctx.loaded.cfg,
            split=split,
            honesty=honesty,
            note=note,
            test_access_count=test_access_count,
            dry_run=ctx.dry_run,
            m1_provenance=m1_provenance,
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
    comparisons_path = _run_dir(ctx) / GENERATION_DIR / COMPARISONS_FILENAME
    rv._write_json(comparisons_path, comparisons)
    samples = _write_samples(ctx, inputs, verdicts, m1_provenance) if args.write_samples else None
    emit_json(
        {
            "metrics": str(path),
            "comparisons": str(comparisons_path),
            "split": split,
            "conditions": conditions,
            "n_records": len(records),
            "blocked": blocked,
            "label": DEV_LABEL if split == "dev" else None,
            "test_access_count": test_access_count,
            "headline": None
            if blocked
            else dict(Counter(row["headline_source"] for row in comparisons["headline"]["rows"])),
            "samples": samples,
        }
    )
    return 0
