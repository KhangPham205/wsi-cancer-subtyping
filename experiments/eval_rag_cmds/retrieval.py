"""``retrieve``, ``score-retrieval`` and ``tune``: the retrieval evaluation of Phase 17 (17-11; D-17..D-21, EVR-01).

* ``retrieve --run R --split dev|test [--systems [B0,]R1,R2,R3]`` runs every gold item of the split (the Q&A questions as
  ``follow_up`` requests and the report items as ``summary`` and ``next_steps`` requests) through Phase 12's shipped
  ``GraphRAGRetriever.retrieve_with_trace``. The three systems differ only in ``dataclasses.replace(cfg, mode=...)``: R1
  ``vector_only``, R2 ``kg_only``, R3 ``hybrid``. Provenance, dedup and the budget are Phase 12's in every mode. B0 is
  ``bm25.BM25Index`` over the texts of the index chunks (Q&A items only: a report request carries no question).
  Retrieval inputs mirror production: the question goes through Phase 13 ``sanitize_question``, ``predicted_label`` is the
  gold label, the confidence is the M1 record of ``<run>/m1_sources.json`` (``high`` for questions, the item's own bucket for
  report items) and the language is the item's. The index is opened only through ``RetrievalSettings.from_env`` and
  ``open_rag_index`` over the run's own environ (R-46). Rows go to ``retrieval/<system>/results.jsonl`` through
  ``JsonlTable`` (a rerun resumes); a kg_only request that short-circuits to ``insufficient_evidence`` keeps its row with an
  empty ranking (D-18, RESEARCH Pitfall 9).
* ``retrieve --split test`` and ``score-retrieval --split test`` refuse (exit 2) unless the protocol and the freeze file pass
  the HEAD gate and ``frozen.joint`` exists, recompute ``rcfg`` from the live index and refuse ``config_drift`` against
  ``frozen.joint.rcfg``, then take the ``rag_gold_v1`` access with the joint subject (D-10, D-21, XR-18). The held-out access
  is taken last, after everything that could fail cheaply has passed. A different joint subject (a changed ``rcfg``) is a second
  access only with ``--new-test-access --reason TEXT`` (at least 10 non-space characters): ``retrieve`` and ``score-retrieval``
  carry the same two flags and the same rule as ``pool`` and ``annotate`` (``_common``), so a new campaign can start with
  ``retrieve``; without the flags the refusal stays ``config_drift`` or ``test_access_refused``.
* ``score-retrieval --run R --split dev|test`` scores the rows against the group-level qrels (D-14) with the D-19 metrics,
  averages item scores to group means (the unit is ``group_id``) and writes ``retrieval/metrics.json`` as ``metric-record/1.0``
  rows (family ``retrieval``) plus the exclusion, empty-ranking, drop-count and latency blocks. It also writes
  ``retrieval/judged_at_k.json`` (and refuses ``unjudged_pool`` on the test split until judged@10 is 1.0 for every scored
  system, D-14) and ``retrieval/comparisons.json`` (D-21): the two Holm families {R3-R1, R3-R2, R1-R2} x {nDCG@10,
  nugget_coverage@6} with Phase 5 statistics (``rag_stats``), the paired EN/VI gap, the VI/EN Recall@5 ratio, the descriptive
  B0 and per-intent tables and the report groups in their own "unblinded" table (no test).

* ``tune --run R [--apply] [--challenger-index IDX]`` is the dev-only tuning of D-20, in the two steps the human judgments
  force. Without ``--apply`` it retrieves: the 9 grid combinations on R3 (``k_vec`` 20) and, when a challenger index is given,
  R3 at the shipped defaults over that index, all over this run's dev Q&A items, into ``retrieval/tuning/<combo_id>/results.jsonl``
  (``pool`` collects them for the relevance judgments). With ``--apply``, after the judgments, it scores those rows without
  retrieving again, applies the pre-registered adoption rules and writes ``retrieval/tuning.json`` and ``retrieval/ADR_draft.md``.
  ``--split test`` is refused before anything is read; Phase 12 smoke runs are never read.

Top-level imports stay on the standard library and ``eval_rag_cmds._common``; every ``wsi_ai`` import is inside a handler.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from eval_rag_cmds._common import (
    EvalContext,
    add_common_args,
    add_labels_dir_arg,
    add_new_test_access_args,
    check_new_test_access_args,
    emit_json,
    is_contained,
    load_context,
    load_label_provenance,
    refuse_dry_run_default_in_checkout,
)

SYSTEMS = ("B0", "R1", "R2", "R3")
#: R1 vector_only, R2 kg_only, R3 hybrid (D-17); B0 has no retriever mode.
SYSTEM_MODES = {"R1": "vector_only", "R2": "kg_only", "R3": "hybrid"}
SPLITS = ("dev", "test")
LOCK_NAME = "rag_gold_v1"
#: The resume key of a results row: the item, its request intent, the system and the system's configuration fingerprint.
KEY_FIELDS = ("item_id", "intent", "system", "fingerprint")

RETRIEVAL_DIR = "retrieval"
META_FILENAME = "meta.json"
METRICS_FILENAME = "metrics.json"
M1_SOURCES_FILENAME = "m1_sources.json"
M1_SOURCES_SCHEMA = "m1-sources/1.0"
META_SCHEMA = "rag-retrieval-meta/1.0"
#: The qrels file of D-14 (committed, repo-root-relative).
DEFAULT_QRELS = "knowledge/eval/qrels/qrels_v1.jsonl"
DEV_LABEL = "dev (used for decisions)"
DRY_NOTE = "synthetic world, never publishable"
_TIMING_KEYS = ("hydrate", "embed", "search", "kg", "fuse", "provenance", "select", "total")

JUDGED_FILENAME = "judged_at_k.json"
COMPARISONS_FILENAME = "comparisons.json"
JUDGED_SCHEMA = "rag-retrieval-judged/1.0"
COMPARISONS_SCHEMA = "rag-retrieval-comparisons/1.0"
#: The two Holm families of D-21: the contrasts of each confirmatory metric, adjusted within the metric. The 17-13 protocol test
#: compares this constant with the pre-registration; B0, per-intent tables and report groups are in no family.
RETRIEVAL_HOLM_FAMILIES: dict[str, tuple[str, ...]] = {
    "nDCG@10": ("R3-R1", "R3-R2", "R1-R2"),
    "nugget_coverage@6": ("R3-R1", "R3-R2", "R1-R2"),
}
#: The pre-registered level of ``eval_protocol_rag.yaml`` (17-13; the same alpha as Phase 5's protocol).
ALPHA = 0.05
#: A VI/EN Recall@5 ratio below this is a flagged limitation, not a gate (D-21).
VI_EN_RATIO_FLOOR = 0.9
TUNING_DIR = "tuning"
ARMS_FILENAME = "arms.json"
TUNING_FILENAME = "tuning.json"
ADR_FILENAME = "ADR_draft.md"
CHALLENGER_ARM = "challenger"
ARMS_SCHEMA = "rag-retrieval-tuning-arms/1.0"
TUNING_SCHEMA = "rag-retrieval-tuning/1.0"
#: The one metric the tuning rules read (D-20): group-averaged dev nDCG@10, EN and VI pooled.
TUNING_METRIC = "nDCG@10"
#: ``RetrieverConfig`` fields that no tuning arm may change (D-20).
NEVER_TUNED = ("max_items", "max_tokens_est")
_INDEX_ID = re.compile(r"^idx_[0-9a-f]{16}$")
_OOM_TEXT = re.compile(r"\boom\b|out of memory|more system memory|insufficient memory|cuda error", re.IGNORECASE)
#: ``judged_at_k.json`` reports the pool depth (the gate of the test split) and this shallower depth.
JUDGED_EXTRA_K = 5
REPORT_NOTE = (
    "Report groups (retrieval intents summary and next_steps) have only a label x confidence band as input and no relevance "
    "judgments, so this table describes what was retrieved; it is unblinded, descriptive only and enters no test (D-21, 12 D-42)."
)


# --------------------------------------------------------------------------- registration
def register(subparsers: argparse._SubParsersAction) -> None:
    """Register ``retrieve``, ``score-retrieval`` and ``tune`` on the dispatcher."""
    retrieve = subparsers.add_parser(
        "retrieve",
        help="run the gold items of a split through R1/R2/R3 (and optionally B0)",
        description=cmd_retrieve.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    retrieve.add_argument("--split", choices=SPLITS, default="dev", help="test needs the committed joint freeze (default dev)")
    retrieve.add_argument(
        "--systems",
        default=None,
        metavar="LIST",
        help="comma-separated subset of B0,R1,R2,R3 (default: the config systems, plus B0 when baseline_bm25 is true)",
    )
    add_new_test_access_args(retrieve)
    add_common_args(retrieve)
    retrieve.set_defaults(handler=cmd_retrieve)

    score = subparsers.add_parser(
        "score-retrieval",
        help="score the retrieval rows of a split against the group-level qrels",
        description=cmd_score_retrieval.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    score.add_argument("--split", choices=SPLITS, default="dev", help="test needs the committed joint freeze (default dev)")
    score.add_argument(
        "--qrels",
        default=None,
        metavar="JSONL",
        help=f"qrels file (default {DEFAULT_QRELS} against the repository root; a relative value is taken from the CWD; a dry run in the project checkout must name its own)",
    )
    add_labels_dir_arg(score)
    add_new_test_access_args(score)
    add_common_args(score)
    score.set_defaults(handler=cmd_score_retrieval)

    tune = subparsers.add_parser(
        "tune",
        help="dev-only tuning grid on R3 and the embedder A/B, with the pre-registered adoption rules",
        description=cmd_tune.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    tune.add_argument("--split", choices=SPLITS, default="dev", help="dev only; test is refused (D-20)")
    tune.add_argument(
        "--apply",
        action="store_true",
        help="score the retrieved arms against the qrels, apply the adoption rules and write tuning.json and ADR_draft.md",
    )
    tune.add_argument(
        "--challenger-index",
        default=None,
        metavar="IDX",
        help="a published index built with the challenger embedder (never activated); runs the embedder A/B on R3",
    )
    tune.add_argument(
        "--qrels",
        default=None,
        metavar="JSONL",
        help=f"qrels file for --apply (default {DEFAULT_QRELS} against the repository root; a dry run in the project checkout must name its own)",
    )
    add_common_args(tune)
    tune.set_defaults(handler=cmd_tune)


# --------------------------------------------------------------------------- shared helpers
def _fail(code: str, message: str) -> Exception:
    from wsi_ai.evaluation.rag_run import EvalError

    return EvalError(code, message)


def _write_json(path: Path, doc: Mapping[str, Any]) -> None:
    from wsi_ai.evaluation.rag_config import atomic_write_text

    atomic_write_text(path, json.dumps(doc, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise _fail("internal", f"line {number} of a retrieval results file is not valid JSON") from None
        if not isinstance(row, dict):
            raise _fail("internal", f"line {number} of a retrieval results file is not an object")
        rows.append(row)
    return rows


def _as_eval_error(exc: Exception) -> Exception:
    """A library failure that carries a D-11 ``error_code`` (``llm_unavailable``, ``index_unavailable``...) keeps it."""
    from wsi_ai.evaluation.rag_config import EXIT_BY_CODE
    from wsi_ai.evaluation.rag_run import EvalError

    if isinstance(exc, EvalError):
        return exc
    code = getattr(exc, "error_code", None)
    if code in ("index_missing", "index_corrupt", "index_incompatible"):
        code = "index_unavailable"
    if isinstance(code, str) and code in EXIT_BY_CODE and code != "internal":
        reason = getattr(exc, "reason", None)
        detail = getattr(exc, "detail", None)
        text = f"{code}" + (f": {reason}" if reason else "") + (f" ({detail})" if detail else "")
        return EvalError(code, text)
    return exc


@contextmanager
def _mapped_errors() -> Iterator[None]:
    """Re-raise a library failure that carries a D-11 code as its ``EvalError``; anything else passes through unchanged."""
    try:
        yield
    except Exception as exc:
        mapped = _as_eval_error(exc)
        if mapped is exc:
            raise
        raise mapped from exc


def _parse_systems(raw: str | None, cfg: Any) -> tuple[str, ...]:
    if raw is None:
        wanted = list(cfg.systems) + (["B0"] if cfg.baseline_bm25 else [])
    else:
        wanted = [part.strip() for part in raw.split(",") if part.strip()]
    unknown = sorted(set(wanted) - set(SYSTEMS))
    if unknown or not wanted or len(set(wanted)) != len(wanted):
        raise _fail("path_outside_repo", f"--systems must be a non-empty, duplicate-free list of {', '.join(SYSTEMS)}")
    return tuple(system for system in SYSTEMS if system in wanted)


def _retrieval_dir(ctx: EvalContext) -> Path:
    assert ctx.run is not None
    return ctx.run.run_dir / RETRIEVAL_DIR


def _load_gold(ctx: EvalContext) -> Any:
    """The gold set through Phase 12's loader with its spans re-verified against the normalised corpus (D-12)."""
    from wsi_ai.evaluation.gold import GoldError
    from wsi_ai.evaluation.relevance import GoldSpanStaleError, load_gold_for_eval
    from wsi_ai.runtime import paths as rt_paths

    normalized = rt_paths.knowledge_data_dir(ctx.environ) / "normalized"
    if not is_contained(normalized):
        raise _fail("path_outside_repo", "the normalised corpus directory lies outside the repository")
    try:
        return load_gold_for_eval(ctx.resolved.gold_set, normalized_dir=normalized)
    except GoldSpanStaleError as exc:
        raise _fail("gold_span_stale", "; ".join(exc.problems[:3])) from exc
    except GoldError as exc:
        raise _fail("internal", "the gold set is invalid: " + "; ".join(exc.problems[:3])) from exc
    except OSError as exc:
        raise _fail("internal", f"the gold set cannot be read ({type(exc).__name__})") from exc


def gold_test_ids(gold_set: Any) -> list[str]:
    """The ids of the gold test partition: every test-split question id plus every test-split report item id.

    This is the ``test_ids`` of the ``rag_gold_v1`` lock for every command that spends the held-out access; retrieval and
    generation must pass the same set so that they share the one joint subject (D-10, F-01).
    """
    split_of_group = {group.group_id: group.split for group in gold_set.groups}
    ids = [item.qid for item in gold_set.items if item.split == "test"]
    ids += [item.item_id for item in gold_set.report_items if split_of_group.get(item.group_id) == "test"]
    return sorted(ids)


def _lock_count(ctx: EvalContext, gold_set: Any) -> int:
    """The current ``rag_gold_v1`` access count (a pure read; 0 when the lock does not exist yet)."""
    from wsi_ai.evaluation.rag_run import test_set_sha256
    from wsi_ai.evaluation.test_lock import TestLock

    ids = gold_test_ids(gold_set)
    if not ids:
        return 0
    return TestLock(LOCK_NAME, test_set_sha256(ids), root=ctx.resolved.eval_locks_dir).access_count()


# --------------------------------------------------------------------------- M1 sources
def _read_m1(run_dir: Path) -> tuple[dict[str, Any], str]:
    """``(document, sha256)`` of ``<run>/m1_sources.json``; a run without it is refused (D-02, D-17)."""
    path = run_dir / M1_SOURCES_FILENAME
    if not path.is_file():
        raise _fail("upstream_missing", f"{M1_SOURCES_FILENAME} is missing from the run; run select-m1 first")
    raw = path.read_bytes()
    try:
        doc = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise _fail("internal", f"{M1_SOURCES_FILENAME} is not valid JSON") from None
    if not isinstance(doc, dict) or doc.get("schema") != M1_SOURCES_SCHEMA:
        raise _fail("internal", f"{M1_SOURCES_FILENAME} is not {M1_SOURCES_SCHEMA}")
    return doc, hashlib.sha256(raw).hexdigest()


def _m1_confidence(m1: Mapping[str, Any], label: str, bucket: str) -> Any:
    """The ``{value, calibrated}`` of one M1 bucket as a ``ConfidenceInput`` (read as written by select-m1, R-30)."""
    from wsi_ai.retrieval.request import ConfidenceInput

    labels = m1.get("buckets")
    entry = (labels.get(label) or {}).get(bucket) if isinstance(labels, dict) else None
    if not isinstance(entry, dict) or "value" not in entry or "calibrated" not in entry:
        raise _fail("upstream_missing", f"{M1_SOURCES_FILENAME} has no usable {bucket!r} record for label {label}")
    return ConfidenceInput(value=float(entry["value"]), calibrated=bool(entry["calibrated"]))


# --------------------------------------------------------------------------- the items of a split
@dataclass(frozen=True)
class _Entry:
    """One retrieval request of the split: a question (``qa``) or one intent of a report item (``report``)."""

    item_id: str
    group_id: str
    split: str
    lang: str
    intent: str  # the gold intent of a question; the retrieval intent of a report item
    kind: str
    request: Any
    query: str | None  # the sanitised question text (B0 query); None for a report request


def _entries(gold_set: Any, split: str, cfg: Any, m1: Mapping[str, Any]) -> list[_Entry]:
    from wsi_ai.generation.sanitize import sanitize_question
    from wsi_ai.retrieval.request import RetrievalRequest

    groups = {group.group_id: group for group in gold_set.groups}
    entries: list[_Entry] = []
    for item in sorted((i for i in gold_set.items if i.split == split), key=lambda i: i.qid):
        sanitized = sanitize_question(item.question)
        request = RetrievalRequest(
            task_id=cfg.task_id,
            predicted_label=item.label,
            intent="follow_up",
            question=sanitized.text,
            confidence=_m1_confidence(m1, item.label, "high"),
            output_language=item.lang,
        )
        entries.append(_Entry(item.qid, item.group_id, split, item.lang, item.intent, "qa", request, sanitized.text))
    for report in sorted(gold_set.report_items, key=lambda r: r.item_id):
        group = groups[report.group_id]
        if group.split != split:
            continue
        for intent in group.retrieval_intents or ():
            request = RetrievalRequest(
                task_id=cfg.task_id,
                predicted_label=report.label,
                intent=intent,
                question=None,
                confidence=_m1_confidence(m1, report.label, report.confidence_bucket),
                output_language=report.lang,
            )
            entries.append(_Entry(report.item_id, report.group_id, split, report.lang, intent, "report", request, None))
    return entries


# --------------------------------------------------------------------------- configuration identity
def _base_config(frozen: Any | None) -> Any:
    """The shipped ``RetrieverConfig``; with a freeze file, its tuned ``tau``, ``w_kg`` and ``k_vec`` applied (D-20, F-20).

    Without a freeze file (development before ``freeze --stage retrieval``) the code defaults are the shipped configuration;
    after the freeze, the recorded values are, on both splits, so a dev rerun and the held-out run use one configuration.
    """
    from wsi_ai.retrieval.config import RetrieverConfig

    config = RetrieverConfig()
    tuned = frozen.retrieval.tuned_params if frozen is not None and frozen.retrieval is not None else {}
    changes: dict[str, Any] = {}
    if "tau" in tuned:
        changes["similarity_floor"] = float(tuned["tau"])
    if "w_kg" in tuned:
        changes["w_kg"] = float(tuned["w_kg"])
    if "k_vec" in tuned:
        changes["k_vec"] = int(tuned["k_vec"])
    return dataclasses.replace(config, **changes) if changes else config


def _rcfg(manifest: Any, config: Any) -> str:
    """The ``rcfg`` fingerprint of one retriever configuration over a published index (D-01, F-20)."""
    from wsi_ai.evaluation.rag_run import rcfg_payload
    from wsi_ai.evaluation.records import config_fingerprint
    from wsi_ai.retrieval import RETRIEVER_VERSION, SUPPORTED_QF_VERSIONS

    embedder = {"model": manifest.embedder["model"], "digest": manifest.embedder["digest"]}
    return config_fingerprint(
        "rcfg_",
        rcfg_payload(
            index_id=manifest.index_id,
            vectors_id=manifest.vectors_id,
            corpus_version=manifest.corpus_version,
            kg_version=manifest.kg_version,
            embedder=embedder,
            qf_version=SUPPORTED_QF_VERSIONS[0],
            retriever_version=RETRIEVER_VERSION,
            retriever_config=config,
        ),
    )


def _b0_fingerprint(manifest: Any) -> str:
    """The identity of the B0 configuration (a row key only; B0 never enters ``rcfg``, the Holm families or the shipped retriever)."""
    from wsi_ai.evaluation import bm25
    from wsi_ai.evaluation.records import config_fingerprint

    return config_fingerprint(
        "rcfg_",
        {
            "system": "B0",
            "algorithm": "okapi_bm25",
            "k1": bm25.K1,
            "b": bm25.B,
            "index_id": manifest.index_id,
            "corpus_version": manifest.corpus_version,
        },
    )


def _optional_frozen(ctx: EvalContext) -> Any | None:
    """The freeze file when one exists (the shipped tuned parameters and index of a dev run), else ``None``; a corrupt one is refused."""
    from wsi_ai.evaluation.rag_config import RagConfigError, load_rag_frozen

    if not ctx.resolved.frozen.is_file():
        return None
    try:
        return load_rag_frozen(ctx.resolved.frozen).frozen
    except (RagConfigError, ValueError) as exc:
        raise _fail("internal", f"the freeze file is not usable ({type(exc).__name__})") from exc


def _pinned_index_id(ctx: EvalContext, frozen: Any | None) -> str | None:
    """The index to open: the config pin, else the freeze file's index id, else ``None`` (the active pointer)."""
    pinned = ctx.loaded.cfg.index_id
    if pinned is None and frozen is not None and frozen.retrieval is not None:
        value = (frozen.retrieval.rcfg_payload or {}).get("index_id")
        pinned = value if isinstance(value, str) else None
    return pinned


# --------------------------------------------------------------------------- the held-out gates (D-10, D-21, XR-18)
def _require_test_freeze(ctx: EvalContext) -> tuple[Any, str]:
    """``(frozen, protocol sha256)``: the HEAD gate on the protocol and the freeze file, and a joint block (XR-18)."""
    from wsi_ai.evaluation.rag_config import RagConfigError, load_rag_frozen
    from wsi_ai.evaluation.rag_run import require_committed

    from eval_rag_cmds.harness import _require_frozen_joint

    prereg_sha = require_committed(ctx.resolved.protocol, what="protocol")
    try:
        _require_frozen_joint(ctx)
        frozen = load_rag_frozen(ctx.resolved.frozen).frozen
    except (RagConfigError, ValueError) as exc:
        raise _fail("protocol_not_frozen", f"the freeze file is not usable ({type(exc).__name__})") from exc
    return frozen, prereg_sha


def _check_drift(frozen: Any, manifest: Any) -> None:
    """Refuse ``config_drift`` when the live hybrid ``rcfg`` differs from ``frozen.joint.rcfg`` (D-01, D-21)."""
    from wsi_ai.evaluation.rag_run import check_drift

    live = _rcfg(manifest, dataclasses.replace(_base_config(frozen), mode="hybrid"))
    check_drift({"rcfg": frozen.joint.rcfg}, {"rcfg": live})


def _acquire_test_access(ctx: EvalContext, gold_set: Any, frozen: Any, prereg_sha: str, args: argparse.Namespace | None = None) -> Any:
    """Take (or repeat) the ``rag_gold_v1`` access with the joint subject, shared by every held-out retrieval command.

    ``--new-test-access`` and ``--reason`` of *args* (``retrieve``, ``score-retrieval``, ``pool``, ``annotate``) reach
    ``acquire_test_access`` unchanged: a different joint subject is a second access only with both, and the first stays recorded.
    """
    from wsi_ai.evaluation.rag_run import acquire_test_access

    assert ctx.run is not None
    return acquire_test_access(
        LOCK_NAME,
        gold_test_ids(gold_set),
        frozen,
        run_dir=ctx.run.run_dir,
        run_id=ctx.run.run_id,
        prereg_sha=prereg_sha,
        dry_run=ctx.dry_run,
        new_access=bool(getattr(args, "new_test_access", False)),
        reason=getattr(args, "reason", None),
        locks_root=ctx.resolved.eval_locks_dir,
    )


def _manifest_of(ctx: EvalContext, index_id: str | None) -> Any:
    """The published manifest of *index_id* (or the active index) without opening or hydrating it."""
    from wsi_ai.knowledge.errors import IndexUnavailableError
    from wsi_ai.knowledge.index_files import read_active_index, read_index_manifest

    try:
        target = read_active_index(ctx.resolved.indexes_dir, index_id)
        if target is None:
            raise _fail("index_unavailable", "no index id is pinned and no activation pointer exists")
        return read_index_manifest(ctx.resolved.indexes_dir, target)
    except IndexUnavailableError as exc:
        raise _fail("index_unavailable", f"{exc.reason}: {exc.detail}") from exc


# --------------------------------------------------------------------------- retrieve
def _open_index(ctx: EvalContext, pinned: str | None) -> tuple[Any, Any]:
    """``(RagIndex, settings)``, opened only through ``RetrievalSettings.from_env`` and ``open_rag_index`` (R-46)."""
    from wsi_ai.retrieval.config import RetrievalSettings
    from wsi_ai.retrieval.index import open_rag_index

    env = dict(ctx.environ)
    if pinned is not None:
        env["WSI_RAG_INDEX_ID"] = pinned
    settings = RetrievalSettings.from_env(
        env,
        indexes_dir=ctx.resolved.indexes_dir,
        knowledge_dir=ctx.resolved.knowledge_dir,
        ollama_host=env.get("WSI_OLLAMA_HOST"),
    )
    with _mapped_errors():
        return open_rag_index(settings, pinned, embedder=None), settings


def _query_embedder(index: Any, settings: Any) -> Any:
    """The pinned query embedder of the index manifest (the digest check runs; same construction as the Phase 12 CLI)."""
    from wsi_ai.retrieval.embedding import make_query_embedder

    return make_query_embedder(
        dict(index.manifest.embedder),
        host=settings.ollama_host,
        timeout_s=settings.embed_timeout_s,
        environ=settings.opener_environ(),
    )


def _post_provenance_entries(trace: Any, depth: int) -> list[dict[str, Any]]:
    """The top *depth* chunks after provenance and dedup, before the budget (D-18), with the fused score and best list."""
    fused = {entry.chunk_id: entry for entry in trace.fused}
    entries: list[dict[str, Any]] = []
    for position, chunk_id in enumerate(trace.post_provenance[:depth], start=1):
        candidate = fused[chunk_id]
        cosines = list(candidate.vector.values())
        list_id = min(candidate.ranks.items(), key=lambda pair: (pair[1], pair[0]))[0] if candidate.ranks else "fused"
        entries.append(
            {
                "chunk_id": chunk_id,
                "rank": position,
                "score": candidate.fused_score,
                "cosine": max(cosines) if cosines else None,
                "list_id": list_id,
            }
        )
    return entries


def _drop_counts(pack: Any) -> tuple[dict[str, int], dict[str, str]]:
    """``({reason: n}, {reason: stage})`` over the drops of a pack; a reason seen at two stages is keyed ``stage/reason``."""
    counts: Counter[str] = Counter()
    stages: dict[str, str] = {}
    for drop in pack.dropped:
        key = drop.reason if stages.get(drop.reason, drop.stage) == drop.stage else f"{drop.stage}/{drop.reason}"
        stages[key] = drop.stage
        counts[key] += 1
    return dict(sorted(counts.items())), dict(sorted(stages.items()))


def _base_row(entry: _Entry, system: str, fingerprint: str) -> dict[str, Any]:
    return {
        "item_id": entry.item_id,
        "group_id": entry.group_id,
        "split": entry.split,
        "lang": entry.lang,
        "intent": entry.intent,
        "kind": entry.kind,
        "system": system,
        "fingerprint": fingerprint,
    }


def _retriever_row(entry: _Entry, system: str, fingerprint: str, pack: Any, trace: Any, depth: int) -> dict[str, Any]:
    from wsi_ai.evaluation.retrieval import kg_only_ties

    post = _post_provenance_entries(trace, depth)
    drops, drop_stages = _drop_counts(pack)
    ties = kg_only_ties([SimpleNamespace(rank=e["rank"], score=e["score"]) for e in post]) if system == "R2" else ()
    row = _base_row(entry, system, fingerprint)
    row.update(
        {
            "status": pack.status,
            "status_reason": pack.status_reason,
            "post_provenance": post,
            "selected": list(trace.selected),
            "drops": drops,
            "drop_stages": drop_stages,
            "timings_ms": {key: float(value) for key, value in pack.timings_ms.model_dump().items()},
            "r2_ties": list(ties),
        }
    )
    return row


def _b0_row(entry: _Entry, fingerprint: str, hits: Sequence[tuple[str, float]], prompt_k: int, depth: int, ms: float) -> dict[str, Any]:
    row = _base_row(entry, "B0", fingerprint)
    row.update(
        {
            "status": "ok" if hits else "insufficient_evidence",
            "status_reason": "complete" if hits else "no_lexical_match",
            "post_provenance": [
                {"chunk_id": chunk_id, "rank": rank, "score": round(score, 6), "cosine": None, "list_id": "bm25"}
                for rank, (chunk_id, score) in enumerate(hits[:depth], start=1)
            ],
            "selected": [chunk_id for chunk_id, _ in hits[:prompt_k]],
            "drops": {},
            "drop_stages": {},
            "timings_ms": {"total": ms},
            "r2_ties": [],
        }
    )
    return row


def _depth(cfg: Any) -> int:
    """How many ranked chunks a row keeps: every cut-off of the metrics must fit (the plan's top 10 with the shipped config)."""
    return max(cfg.k.pool_depth, cfg.k.mrr, *cfg.k.recall, *cfg.k.ndcg)


def _update_meta(ctx: EvalContext, split: str, payload: Mapping[str, Any]) -> Path:
    path = _retrieval_dir(ctx) / META_FILENAME
    doc: dict[str, Any] = {"schema": META_SCHEMA, "splits": {}}
    if path.is_file():
        doc = json.loads(path.read_text(encoding="utf-8"))
    doc["splits"][split] = dict(payload)
    _write_json(path, doc)
    return path


def cmd_retrieve(args: argparse.Namespace) -> int:
    """Run the gold items of a split through R1, R2, R3 (and B0) and append the rows to retrieval/<system>/results.jsonl.

    --split test needs the committed protocol and freeze file with a joint block, an unchanged live rcfg and takes the
    rag_gold_v1 access with the joint subject (after the index and the M1 record were read, so a refusal never spends it);
    a different subject needs --new-test-access --reason TEXT.
    A run without m1_sources.json is refused. Prints one JSON line with the per-system row counts.
    """
    import time

    from wsi_ai.evaluation import bm25
    from wsi_ai.evaluation.rag_run import JsonlTable, eval_pass
    from wsi_ai.retrieval.retriever import GraphRAGRetriever
    from wsi_ai.runtime.gpu_lease import resolve_ollama_host

    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    cfg = ctx.loaded.cfg
    split = args.split
    check_new_test_access_args(args)
    systems = _parse_systems(args.systems, cfg)

    frozen, prereg_sha = (None, "")  # frozen is set for the test split only: it is the gate, and the access follows it
    if split == "test":
        frozen, prereg_sha = _require_test_freeze(ctx)
    shipped = frozen if frozen is not None else _optional_frozen(ctx)  # a dev run follows the freeze file when there is one
    gold_set = _load_gold(ctx)
    m1, m1_sha = _read_m1(ctx.run.run_dir)
    entries = _entries(gold_set, split, cfg, m1)
    if not entries:
        raise _fail("internal", f"the gold set has no item in the {split} split")

    index, settings = _open_index(ctx, _pinned_index_id(ctx, shipped))
    try:
        manifest = index.manifest
        base = _base_config(shipped)
        if frozen is not None:
            _check_drift(frozen, manifest)
        configs = {s: dataclasses.replace(base, mode=SYSTEM_MODES[s]) for s in systems if s != "B0"}
        fingerprints = {s: _rcfg(manifest, configs[s]) for s in configs}
        if "B0" in systems:
            fingerprints["B0"] = _b0_fingerprint(manifest)
        embedder = _query_embedder(index, settings) if configs else None
        retrievers = {s: GraphRAGRetriever(index, embedder, config=configs[s]) for s in configs}
        lexical = bm25.BM25Index({chunk.chunk_id: chunk.text for chunk in index.chunks}) if "B0" in systems else None
        depth = _depth(cfg)
        tables = {s: JsonlTable(_retrieval_dir(ctx) / s / "results.jsonl", key_fields=KEY_FIELDS) for s in systems}

        grant = _acquire_test_access(ctx, gold_set, frozen, prereg_sha, args) if frozen is not None else None
        counts = {s: {"rows": 0, "written": 0, "resumed": 0, "empty": 0} for s in systems}
        host = resolve_ollama_host(ctx.environ.get("WSI_OLLAMA_HOST"))
        with _mapped_errors(), eval_pass(
            "eval_retrieval",
            run_id=ctx.run.run_id,
            host=host,
            min_free_gib=cfg.min_free_gib.embed,
            wait_s=cfg.lease_wait_s,
            dry_run=ctx.dry_run,
            jobs_db=ctx.resolved.jobs_dir / "jobs.sqlite3",
        ) as ongoing:
            for number, entry in enumerate(entries, start=1):
                for system in systems:
                    if system == "B0" and entry.query is None:
                        continue  # a report request has no question to match lexically
                    key = (entry.item_id, entry.intent, system, fingerprints[system])
                    counts[system]["rows"] += 1
                    if tables[system].has(key):
                        counts[system]["resumed"] += 1
                        continue
                    if system == "B0":
                        assert lexical is not None and entry.query is not None
                        started = time.perf_counter()
                        hits = lexical.search(entry.query, k=max(depth, cfg.k.prompt))
                        row = _b0_row(entry, fingerprints[system], hits, cfg.k.prompt, depth, (time.perf_counter() - started) * 1000.0)
                    else:
                        pack, trace = retrievers[system].retrieve_with_trace(entry.request)
                        row = _retriever_row(entry, system, fingerprints[system], pack, trace, depth)
                    tables[system].append(row)
                    counts[system]["written"] += 1
                    counts[system]["empty"] += 0 if row["post_provenance"] else 1
                ongoing.boundary(number, len(entries))

        meta = {
            "split": split,
            "systems": list(systems),
            "index_id": index.index_id,
            "vectors_id": index.vectors_id,
            "corpus_version": index.corpus_version,
            "kg_version": index.kg_version,
            "embedder": {"model": manifest.embedder["model"], "digest": manifest.embedder["digest"]},
            "fingerprints": fingerprints,
            "retriever_configs": {s: dataclasses.asdict(c) for s, c in configs.items()},
            "m1_sources_sha256": m1_sha,
            "m1_provenance": m1.get("m1_provenance"),
            "n_entries": len(entries),
            "depth": depth,
            "dry_run": ctx.dry_run,
            "test_access_count": grant.test_access_count if grant is not None else _lock_count(ctx, gold_set),
        }
        meta_path = _update_meta(ctx, split, meta)
    finally:
        index.close()
    emit_json(
        {
            "run_dir": str(ctx.run.run_dir),
            "split": split,
            "systems": counts,
            "meta": str(meta_path),
            "test_access_count": meta["test_access_count"],
        }
    )
    return 0


# --------------------------------------------------------------------------- score-retrieval
def _qrels_path(ctx: EvalContext, raw: str | None) -> Path:
    from wsi_ai.runtime import paths as rt_paths

    if raw is None:
        refuse_dry_run_default_in_checkout(dry_run=ctx.dry_run, what="qrels file", flag="--qrels with a path of your own")
        path = rt_paths.repo_root() / DEFAULT_QRELS
    else:
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
    if not is_contained(path):
        raise _fail("path_outside_repo", "the qrels file must lie inside the repository (or the system temp directory)")
    return path


def _load_judgments(
    ctx: EvalContext, qrels_arg: str | None, gold_set: Any, split: str, index_id: str
) -> tuple[dict[str, Any], dict[str, dict[str, int]], dict[str, Any]]:
    """``(items, grades_by_group, relevant_by_item)`` of a split: the group-level qrels (D-14) and the D-13 span relevance."""
    from wsi_ai.evaluation import pooling, relevance
    from wsi_ai.knowledge.index_files import iter_chunk_rows

    qrels_file = _qrels_path(ctx, qrels_arg)
    if not qrels_file.is_file():
        raise _fail("upstream_missing", "the qrels file does not exist; run pool and annotate first")
    index_dir = ctx.resolved.indexes_dir / index_id
    chunk_spans = relevance.chunk_spans_from_payloads(row.model_dump(mode="json") for row in iter_chunk_rows(index_dir))
    items = {item.qid: item for item in gold_set.items if item.split == split}
    try:
        grades_by_group = pooling.group_grades(pooling.load_qrels(qrels_file), items.values())
    except ValueError as exc:
        raise _fail("internal", f"the qrels file cannot be used: {exc}") from exc
    relevant_by_item = {qid: relevance.nugget_relevant_chunks(item, chunk_spans) for qid, item in items.items()}
    return items, grades_by_group, relevant_by_item


def _load_rows(run_dir: Path, split: str, fingerprints: Mapping[str, str] | None = None) -> dict[str, list[dict[str, Any]]]:
    """``{system: rows of the split}`` for every system that has a results file with rows of the split.

    ``results.jsonl`` is append-only and keyed by the rcfg, so a retriever change (ADR-63) leaves the superseded rows next to the
    current ones. *fingerprints* is the ``fingerprints`` of the split's retrieval meta: a system it names is read at that rcfg only,
    a system it does not name (not run by the last ``retrieve``) keeps every row.
    """
    found: dict[str, list[dict[str, Any]]] = {}
    for system in SYSTEMS:
        path = run_dir / RETRIEVAL_DIR / system / "results.jsonl"
        if not path.is_file():
            continue
        current = (fingerprints or {}).get(system)
        rows = [
            row for row in _read_jsonl(path) if row.get("split") == split and (current is None or row.get("fingerprint") == current)
        ]
        if rows:
            found[system] = rows
    return found


def _item_scores(
    row: Mapping[str, Any],
    item: Any,
    grades: Mapping[str, int],
    relevant_by_nugget: Mapping[str, frozenset[str]],
    cfg: Any,
) -> dict[str, tuple[float | None, str | None]]:
    """The D-19 metrics of one Q&A row: ranked metrics over the stored top 10, nugget coverage over ``selected``."""
    from wsi_ai.evaluation import retrieval as ir

    ranked = [entry["chunk_id"] for entry in row["post_provenance"]]
    scores: dict[str, tuple[float | None, str | None]] = {}
    for k in cfg.k.recall:
        scores[f"Recall@{k}"] = ir.recall_at_k(ranked, grades, k)
    scores[f"MRR@{cfg.k.mrr}"] = ir.mrr_at_k(ranked, grades, cfg.k.mrr)
    for k in cfg.k.ndcg:
        scores[f"nDCG@{k}"] = ir.ndcg_at_k(ranked, grades, k)
    scores[f"nugget_coverage@{cfg.k.prompt}"] = ir.nugget_coverage(row["selected"][: cfg.k.prompt], item, relevant_by_nugget)
    scores[f"judged@{cfg.k.pool_depth}"] = ir.judged_at_k(ranked, set(grades), cfg.k.pool_depth)
    return scores


def _cell(scored: Sequence[Mapping[str, Any]], metric: str) -> tuple[float | None, str | None, int, int]:
    """``(value, reason, n_items, n_groups)``: the mean of the group means of the defined item scores (D-21 unit: group_id)."""
    from wsi_ai.evaluation.rag_stats import group_mean_scores

    pseudo = [{"group_id": s["group_id"], "lang": s["lang"], "v": s["scores"][metric][0]} for s in scored]
    means, _excluded = group_mean_scores(pseudo, value_key="v")
    n_items = sum(1 for p in pseudo if p["v"] is not None)
    if means:
        return sum(means.values()) / len(means), None, n_items, len(means)
    reasons = Counter(s["scores"][metric][1] for s in scored if s["scores"][metric][1])
    return None, (reasons.most_common(1)[0][0] if reasons else "no_items"), 0, 0


def _percentiles(values: Sequence[float]) -> dict[str, float | int] | None:
    import numpy as np

    if not values:
        return None
    p50, p95 = np.percentile(np.asarray(values, dtype=np.float64), [50, 95])
    return {"p50": float(p50), "p95": float(p95), "n": len(values)}


def _score_system(
    rows: Sequence[Mapping[str, Any]],
    items: Mapping[str, Any],
    grades_by_group: Mapping[str, Mapping[str, int]],
    relevant_by_item: Mapping[str, Mapping[str, frozenset[str]]],
    cfg: Any,
) -> list[dict[str, Any]]:
    scored = []
    for row in rows:
        if row.get("kind") != "qa":
            continue  # report groups are their own descriptive table (unblinded)
        item = items[row["item_id"]]
        scores = _item_scores(row, item, grades_by_group.get(row["group_id"], {}), relevant_by_item[row["item_id"]], cfg)
        scored.append({"group_id": row["group_id"], "lang": row["lang"], "intent": row["intent"], "scores": scores, "row": row})
    return scored


def _records(
    system: str,
    scored: Sequence[Mapping[str, Any]],
    *,
    split: str,
    honesty: str,
    note: str | None,
    m1_provenance: str | None,
    test_access_count: int,
) -> list[dict[str, Any]]:
    from wsi_ai.evaluation.records import metric_record

    if not scored:
        return []
    metrics = list(scored[0]["scores"])
    intents = sorted({s["intent"] for s in scored})
    records = []
    for lang in (None, "en", "vi"):
        for intent in (None, *intents):
            subset = [s for s in scored if (lang is None or s["lang"] == lang) and (intent is None or s["intent"] == intent)]
            if not subset:
                continue
            for metric in metrics:
                value, reason, n_items, n_groups = _cell(subset, metric)
                records.append(
                    metric_record(
                        metric=metric,
                        metric_family="retrieval",
                        value=value,
                        reason=reason,
                        ci95=None,
                        ci_method=None,
                        n_items=n_items,
                        n_groups=n_groups,
                        unit="group_id",
                        split=split,
                        lang=lang or "all",
                        system_or_condition=system,
                        intent=intent or "all",
                        category=None,
                        evaluator=None,
                        honesty_level=honesty,
                        honesty_note=note,
                        m1_provenance=m1_provenance,
                        test_access_count=test_access_count,
                    )
                )
    return records


# --------------------------------------------------------------------------- blocks of metrics.json and comparisons.json
def _drop_block(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """``{stage: {reason: n}}``: the provenance drop counts of the rows, by the stage that dropped them."""
    stages: dict[str, Counter[str]] = {}
    for row in rows:
        for reason, count in (row.get("drops") or {}).items():
            stages.setdefault((row.get("drop_stages") or {}).get(reason, "unknown"), Counter())[reason] += count
    return {stage: dict(sorted(counter.items())) for stage, counter in sorted(stages.items())}


def _timing_block(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """``{timing key: {p50, p95, n}}`` over the ``timings_ms`` of the rows (``EvidencePack.timings_ms``, D-21)."""
    return {
        key: summary
        for key in _TIMING_KEYS
        if (summary := _percentiles([row["timings_ms"][key] for row in rows if key in row.get("timings_ms", {})])) is not None
    }


def _group_means(scored: Sequence[Mapping[str, Any]], metric: str, lang: str | None = None) -> dict[str, float]:
    """``{group_id: mean of the defined item scores}`` of one metric, optionally of one language (Phase 17 ``rag_stats``)."""
    from wsi_ai.evaluation.rag_stats import group_mean_scores

    pseudo = [{"group_id": s["group_id"], "lang": s["lang"], "v": s["scores"][metric][0]} for s in scored]
    return group_mean_scores(pseudo, value_key="v", lang=lang)[0]


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def vi_en_ratio(en_by_group: Mapping[str, float], vi_by_group: Mapping[str, float]) -> dict[str, Any]:
    """The VI/EN ratio of a group-mean metric (Recall@5 in D-21); a ratio below :data:`VI_EN_RATIO_FLOOR` is a flagged limitation.

    ``en`` and ``vi`` are the means of the group means of each language. A system with no scored group or with a zero EN value
    has no ratio (``None`` and a reason, never a made-up number) and no limitation flag.
    """
    en = _mean(list(en_by_group.values()))
    vi = _mean(list(vi_by_group.values()))
    block: dict[str, Any] = {
        "en": en,
        "vi": vi,
        "n_groups_en": len(en_by_group),
        "n_groups_vi": len(vi_by_group),
        "floor": VI_EN_RATIO_FLOOR,
        "ratio": None,
        "limitation": False,
        "reason": None,
    }
    if en is None or vi is None:
        block["reason"] = "no_scored_groups"
    elif en <= 0.0:
        block["reason"] = "en_recall_zero"
    else:
        block["ratio"] = vi / en
        block["limitation"] = round(vi / en, 9) < VI_EN_RATIO_FLOOR  # rounding keeps 0.72 / 0.8 on the right side of 0.9
    return block


def _paired_entry(
    a: str,
    b: str,
    metric: str,
    a_by_group: Mapping[str, float] | None,
    b_by_group: Mapping[str, float] | None,
    kwargs: Mapping[str, Any],
) -> dict[str, Any]:
    """The paired group-level contrast ``a - b`` with Phase 5's cluster-bootstrap CI and permutation p (R-36).

    A side that is ``None`` is a system that was not run: the entry is undefined with the reason ``system_not_run``.
    """
    from wsi_ai.evaluation.rag_stats import paired_group_delta

    entry: dict[str, Any] = {"a": a, "b": b, "metric": metric}
    if a_by_group is None or b_by_group is None:
        missing = [name for name, side in ((a, a_by_group), (b, b_by_group)) if side is None]
        result = paired_group_delta({}, {}, **kwargs)
        result["reason"] = f"system_not_run: {', '.join(missing)}"
    else:
        result = paired_group_delta(a_by_group, b_by_group, **kwargs)
    entry.update(
        {
            "delta": result["delta"],
            "ci95": result["ci95"],
            "ci_method": result["ci_method"],
            "p": result["p_value"],
            "p_method": result["p_method"],
            "n_groups": result["n_groups"],
            "n_excluded": result["n_excluded"],
            "reason": result["reason"],
        }
    )
    return entry


def _worded(entry: dict[str, Any], *, family: str) -> dict[str, Any]:
    """Attach the one comparison sentence of the entry, worded only by Phase 9's ``comparison_wording`` (09 D-33)."""
    from wsi_ai.evaluation.wording import comparison_wording

    entry["wording"] = comparison_wording(
        a=entry["a"],
        b=entry["b"],
        metric=entry["metric"],
        delta=entry["delta"],
        ci95=entry["ci95"],
        p_adj=entry.get("p_holm"),
        alpha=ALPHA,
        family=family,
    )
    return entry


def _holm_comparisons(
    scored_by_system: Mapping[str, Sequence[Mapping[str, Any]]], kwargs: Mapping[str, Any], family: str
) -> dict[str, dict[str, dict[str, Any]]]:
    """The two Holm families of D-21: every contrast of :data:`RETRIEVAL_HOLM_FAMILIES`, adjusted within its metric."""
    from wsi_ai.evaluation.rag_stats import holm_family

    out: dict[str, dict[str, dict[str, Any]]] = {}
    for metric, contrasts in RETRIEVAL_HOLM_FAMILIES.items():
        entries: dict[str, dict[str, Any]] = {}
        for name in contrasts:
            a, b = name.split("-")
            sides = {
                system: (_group_means(scored_by_system[system], metric) if system in scored_by_system else None)
                for system in (a, b)
            }
            entries[name] = _paired_entry(a, b, metric, sides[a], sides[b], kwargs)
        adjusted = holm_family({name: entry["p"] for name, entry in entries.items()})
        for name, entry in entries.items():
            entry["p_holm"] = adjusted[name]
            _worded(entry, family=family)
        out[metric] = entries
    return out


def _en_vi_gap(scored_by_system: Mapping[str, Sequence[Mapping[str, Any]]], kwargs: Mapping[str, Any]) -> dict[str, Any]:
    """Per system: the paired group-level Δ(EN - VI) of each family metric and the VI/EN Recall@5 ratio (D-21, descriptive)."""
    gap: dict[str, Any] = {}
    for system, scored in scored_by_system.items():
        block: dict[str, Any] = {}
        for metric in RETRIEVAL_HOLM_FAMILIES:
            en, vi = _group_means(scored, metric, "en"), _group_means(scored, metric, "vi")
            block[metric] = _worded(_paired_entry("EN", "VI", metric, en, vi, kwargs), family="descriptive")
        recall = "Recall@5"
        if scored and recall in scored[0]["scores"]:
            block["recall@5_vi_en_ratio"] = vi_en_ratio(_group_means(scored, recall, "en"), _group_means(scored, recall, "vi"))
        else:
            block["recall@5_vi_en_ratio"] = {"ratio": None, "limitation": False, "reason": "metric_not_scored"}
        gap[system] = block
    return gap


def _descriptive_tables(scored_by_system: Mapping[str, Sequence[Mapping[str, Any]]]) -> dict[str, Any]:
    """B0 and the per-intent values of the family metrics: descriptive only, never tested (D-21)."""
    table: dict[str, Any] = {
        "note": "descriptive only: B0 and the per-intent tables are no member of a Holm family and carry no test",
    }
    if "B0" in scored_by_system:
        table["B0"] = {
            metric: dict(zip(("value", "reason", "n_items", "n_groups"), _cell(scored_by_system["B0"], metric), strict=True))
            for metric in RETRIEVAL_HOLM_FAMILIES
        }
    per_intent: dict[str, Any] = {}
    for system, scored in scored_by_system.items():
        for intent in sorted({s["intent"] for s in scored}):
            subset = [s for s in scored if s["intent"] == intent]
            per_intent.setdefault(intent, {})[system] = {
                metric: dict(zip(("value", "reason", "n_items", "n_groups"), _cell(subset, metric), strict=True))
                for metric in RETRIEVAL_HOLM_FAMILIES
            }
    table["per_intent"] = per_intent
    return table


def _report_groups(rows_by_system: Mapping[str, Sequence[Mapping[str, Any]]]) -> dict[str, Any]:
    """What the retrievers returned for the report items: an unblinded descriptive table, outside every test (D-21, 12 D-42)."""
    systems: dict[str, Any] = {}
    for system, rows in rows_by_system.items():
        report = [row for row in rows if row.get("kind") == "report"]
        if not report:
            continue
        systems[system] = {
            "rows": len(report),
            "intents": dict(sorted(Counter(row["intent"] for row in report).items())),
            "languages": dict(sorted(Counter(row["lang"] for row in report).items())),
            "empty": sum(1 for row in report if not row["post_provenance"]),
            "selected_mean": _mean([float(len(row["selected"])) for row in report]),
            "ranked_mean": _mean([float(len(row["post_provenance"])) for row in report]),
            "drop_counts": _drop_block(report),
            "timings_ms": _timing_block(report),
        }
    return {"label": "unblinded", "test": None, "note": REPORT_NOTE, "systems": systems}


def _judged_block(
    scored_by_system: Mapping[str, Sequence[Mapping[str, Any]]],
    grades_by_group: Mapping[str, Mapping[str, int]],
    *,
    gate_k: int,
    split: str,
    dry_run: bool,
) -> dict[str, Any]:
    """``judged@k`` per system (group means) and the unjudged (group, chunk) pairs of the gate depth (D-14, D-19)."""
    from wsi_ai.evaluation import retrieval as ir

    depths = list(dict.fromkeys((gate_k, JUDGED_EXTRA_K)))
    doc: dict[str, Any] = {
        "schema": JUDGED_SCHEMA,
        "split": split,
        "gate": f"judged@{gate_k} = 1.0 for every scored system before a held-out score (D-14)",
        "gate_k": gate_k,
        "dry_run": dry_run,
        **{f"judged_at_{k}": {} for k in depths},
        "unjudged": {},
        "unjudged_pairs": {},
    }
    for system, scored in scored_by_system.items():
        pairs: set[tuple[str, str]] = set()
        for k in depths:
            pseudo = []
            for item in scored:
                judged = set(grades_by_group.get(item["group_id"], {}))
                ranked = [entry["chunk_id"] for entry in item["row"]["post_provenance"]]
                value, _reason = ir.judged_at_k(ranked, judged, k)
                pseudo.append({"group_id": item["group_id"], "lang": item["lang"], "v": value})
                if k == gate_k:
                    pairs.update((item["group_id"], chunk_id) for chunk_id in ranked[:k] if chunk_id not in judged)
            from wsi_ai.evaluation.rag_stats import group_mean_scores

            means, _excluded = group_mean_scores(pseudo, value_key="v")
            doc[f"judged_at_{k}"][system] = _mean(list(means.values()))
        doc["unjudged"][system] = len(pairs)
        doc["unjudged_pairs"][system] = [[group_id, chunk_id] for group_id, chunk_id in sorted(pairs)]
    return doc


def _comparisons_doc(
    scored_by_system: Mapping[str, Sequence[Mapping[str, Any]]],
    rows_by_system: Mapping[str, Sequence[Mapping[str, Any]]],
    cfg: Any,
    *,
    split: str,
    honesty: str,
    note: str | None,
    test_access_count: int,
    dry_run: bool,
) -> dict[str, Any]:
    """The content of ``comparisons.json`` (D-21): Holm families, EN/VI gap, descriptive tables and the report-group table.

    The two families are worded ``confirmatory`` on the test split only; a dev run is used for decisions, so its sentences are
    ``descriptive`` and never read "better" or "worse" (09 D-33).
    """
    from wsi_ai.evaluation.rag_stats import phase5_kwargs

    some = next((scored for scored in scored_by_system.values() if scored), None)
    missing = [metric for metric in RETRIEVAL_HOLM_FAMILIES if some is None or metric not in some[0]["scores"]]
    if missing:
        raise _fail("internal", f"the configured cut-offs do not score {', '.join(missing)}")
    kwargs = phase5_kwargs(cfg.model_dump())
    family = "confirmatory" if split == "test" else "descriptive"
    return {
        "schema": COMPARISONS_SCHEMA,
        "split": split,
        "label": DEV_LABEL if split == "dev" else None,
        "family": family,
        "alpha": ALPHA,
        "unit": "group_id",
        "statistics": {
            "bootstrap_B": kwargs["n_boot"],
            "bootstrap_seed": kwargs["seed"],
            "permutation_seed": kwargs["permutation_seed"],
            "permutation_exact_max_groups": kwargs["exact_max_n"],
            "permutation_mc_flips": kwargs["n_permutations"],
            "multiplicity": "holm within each metric",
        },
        "systems": sorted(scored_by_system),
        "holm_families": {metric: list(contrasts) for metric, contrasts in RETRIEVAL_HOLM_FAMILIES.items()},
        "comparisons": _holm_comparisons(scored_by_system, kwargs, family),
        "en_vi_gap": _en_vi_gap(scored_by_system, kwargs),
        "descriptive": _descriptive_tables(scored_by_system),
        "report_groups": _report_groups(rows_by_system),
        "test_access_count": test_access_count,
        "dry_run": dry_run,
        "honesty_level": honesty,
        "honesty_note": note,
    }


def _qrels_provenance(ctx: EvalContext, labels_dir: str | None) -> dict[str, Any]:
    """What the qrels judgments rest on (ADR-64): the committed declaration of the reference annotator's relevance labels.

    The qrels expand the reference annotator's relevance rows of both rounds (``annotate``), so those are the label sets whose
    provenance counts here. A declared count is checked against the run's own label file when it exists; without the file the
    count is recorded as unverified. No declaration means ``human``, and the record says so.
    """
    from wsi_ai.evaluation import label_provenance

    from eval_rag_cmds import evaluators

    assert ctx.run is not None
    reference = evaluators.PRIMARY_ANNOTATOR
    provenance = load_label_provenance(ctx, labels_dir)
    found: dict[tuple[str, int], int | None] = {}
    for round_number in (1, 2):
        path = ctx.run.run_dir / "human" / f"labels_relevance_round{round_number}.jsonl"
        count = None
        if path.is_file():
            count = len({str(row.get("item_ref")) for row in _read_jsonl(path) if row.get("annotator") == reference})
        if count is not None or (provenance is not None and provenance.find("relevance", round_number, reference) is not None):
            found[(reference, round_number)] = count
    summary = label_provenance.resolve(provenance, "relevance", found)
    summary["n_labels_by_source"] = label_provenance.n_labels_by_source(summary)
    return summary


def cmd_score_retrieval(args: argparse.Namespace) -> int:
    """Score retrieval/<system>/results.jsonl of a split; write metrics.json, judged_at_k.json and comparisons.json.

    Metrics per system x {all, en, vi} x {all, each gold intent}: Recall@3/5/10, MRR@10, nDCG@5/10, nugget_coverage@6 and
    judged@10 (D-19); item scores are averaged to group means first (unit group_id) and a group without a judged grade-2
    chunk is excluded and counted. metrics.json blocks: exclusions, empty_rankings, drop_counts, timings_ms, authorship_label.
    comparisons.json: the Holm families {R3-R1, R3-R2, R1-R2} x {nDCG@10, nugget_coverage@6}, the EN/VI gap, B0 and per-intent
    tables, and the unblinded report-group table (D-21). A dev run is labelled "dev (used for decisions)". --split test applies
    the same gates as retrieve, shares its access and exits 2 unjudged_pool unless judged@10 is 1.0 for every scored system (D-14).
    """
    from wsi_ai.evaluation.records import validate_metric_record, write_metrics_file

    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    cfg = ctx.loaded.cfg
    split = args.split
    check_new_test_access_args(args)
    _qrels_path(ctx, args.qrels)  # settle where the qrels live first: a dry run in the checkout must name them

    frozen, prereg_sha = (None, "")
    if split == "test":
        frozen, prereg_sha = _require_test_freeze(ctx)
    gold_set = _load_gold(ctx)
    run_dir = ctx.run.run_dir
    meta_path = run_dir / RETRIEVAL_DIR / META_FILENAME
    meta = (json.loads(meta_path.read_text(encoding="utf-8")).get("splits") or {}).get(split) if meta_path.is_file() else None
    rows_by_system = _load_rows(run_dir, split, (meta or {}).get("fingerprints"))
    if meta is None or not rows_by_system:
        raise _fail("upstream_missing", f"no retrieval rows of the {split} split in the run; run retrieve first")
    items, grades_by_group, relevant_by_item = _load_judgments(ctx, args.qrels, gold_set, split, meta["index_id"])
    qrels_provenance = _qrels_provenance(ctx, args.labels_dir)  # a malformed declaration refuses before anything is written

    if frozen is not None:  # the held-out gates, cheapest first; the access is taken after the judged gate (same order as retrieve)
        _check_drift(frozen, _manifest_of(ctx, meta["index_id"]))
    scored_by_system = {system: _score_system(rows, items, grades_by_group, relevant_by_item, cfg) for system, rows in rows_by_system.items()}

    judged = _judged_block(scored_by_system, grades_by_group, gate_k=cfg.k.pool_depth, split=split, dry_run=ctx.dry_run)
    judged_path = run_dir / RETRIEVAL_DIR / JUDGED_FILENAME
    _write_json(judged_path, judged)
    unjudged = {system: n for system, n in judged["unjudged"].items() if n}
    if split == "test" and unjudged:
        raise _fail(
            "unjudged_pool",
            f"judged@{cfg.k.pool_depth} is below 1.0 for {', '.join(sorted(unjudged))} "
            f"({sum(unjudged.values())} unjudged group-chunk pairs, listed in {RETRIEVAL_DIR}/{JUDGED_FILENAME}); pool and annotate them first",
        )

    if frozen is not None:
        grant = _acquire_test_access(ctx, gold_set, frozen, prereg_sha, args)
        test_access_count = grant.test_access_count
    else:
        test_access_count = _lock_count(ctx, gold_set)

    honesty = "SYNTHETIC-TESTED" if ctx.dry_run else "REAL-VERIFIED"
    from wsi_ai.evaluation import label_provenance

    notes = [DEV_LABEL] if split == "dev" else []
    if ctx.dry_run:
        notes.append(DRY_NOTE)
    qrels_name = label_provenance.label_name(qrels_provenance)  # None: the judgments are read as human
    limitations: list[str] = []
    if qrels_name:
        counts = ", ".join(f"{n} {source}" for source, n in qrels_provenance["n_labels_by_source"].items())
        notes.append(f"qrels judgments are {qrels_name}")
        verdict = "none is a human annotation" if qrels_provenance["source"] == label_provenance.AI_OR_SCRIPT else "only part is a human annotation"
        limitations.append(
            f"the {split} qrels judgments ({counts}) are {qrels_name}; {verdict}, so the "
            "retrieval numbers that rest on them are not human-validated; the numbers themselves are unchanged"
        )
    note = "; ".join(notes) or None
    m1_provenance = meta.get("m1_provenance")

    records: list[dict[str, Any]] = []
    drop_counts: dict[str, Any] = {}
    timings: dict[str, Any] = {}
    empty_rankings: dict[str, Any] = {}
    for system, scored in scored_by_system.items():
        records += _records(
            system, scored, split=split, honesty=honesty, note=note, m1_provenance=m1_provenance, test_access_count=test_access_count
        )
        qa_rows = [s["row"] for s in scored]
        drop_counts[system] = _drop_block(qa_rows)
        timings[system] = _timing_block(qa_rows)
        empty_rankings[system] = {
            "rows": len(qa_rows),
            "empty": sum(1 for row in qa_rows if not row["post_provenance"]),
            "short_circuited": sum(1 for row in qa_rows if row.get("status_reason") == "no_question_match"),
            "with_ties": sum(1 for row in qa_rows if row.get("r2_ties")),
        }
    for record in records:
        validate_metric_record(record)

    excluded_groups = sorted({g for g in {item.group_id for item in items.values()} if not any(v == 2 for v in grades_by_group.get(g, {}).values())})
    manifest = gold_set.manifest or {}
    path = write_metrics_file(
        run_dir / RETRIEVAL_DIR / METRICS_FILENAME,
        records,
        split=split,
        label=DEV_LABEL if split == "dev" else None,
        systems=sorted(rows_by_system),
        index_id=meta["index_id"],
        fingerprints=meta.get("fingerprints"),
        authorship_label=manifest.get("authorship_label"),
        qrels_provenance=qrels_provenance,
        limitations=limitations,
        exclusions={
            "no_relevant_judged": {
                "groups": len(excluded_groups),
                "group_ids": excluded_groups,
                "items": sum(1 for item in items.values() if item.group_id in set(excluded_groups)),
            }
        },
        empty_rankings=empty_rankings,
        drop_counts=drop_counts,
        timings_ms=timings,
        test_access_count=test_access_count,
        dry_run=ctx.dry_run,
    )
    comparisons = _comparisons_doc(
        scored_by_system,
        rows_by_system,
        cfg,
        split=split,
        honesty=honesty,
        note=note,
        test_access_count=test_access_count,
        dry_run=ctx.dry_run,
    )
    comparisons_path = run_dir / RETRIEVAL_DIR / COMPARISONS_FILENAME
    _write_json(comparisons_path, comparisons)
    emit_json(
        {
            "metrics": str(path),
            "comparisons": str(comparisons_path),
            "judged_at_k": str(judged_path),
            "split": split,
            "systems": sorted(rows_by_system),
            "n_records": len(records),
            "excluded_groups": len(excluded_groups),
            "test_access_count": test_access_count,
        }
    )
    return 0


# --------------------------------------------------------------------------- tune: the pure decision rules (D-20)
def decide_grid(values: Mapping[str, float | None], default_id: str, min_gain: float) -> dict[str, Any]:
    """The grid rule of D-20: a combination replaces the default only if its dev nDCG@10 beats the default by at least *min_gain*.

    *values* maps a combination id to its group-averaged dev nDCG@10 (EN and VI pooled; ``None`` when undefined), in grid order.
    The best combination is the highest value; a tie keeps the default (and, between two other combinations, the earlier one),
    and a gain below *min_gain* keeps the default as well. ``decision`` is ``adopt`` or ``keep_default``.
    """
    default = values.get(default_id)
    out: dict[str, Any] = {
        "default_id": default_id,
        "default_value": default,
        "best_id": None,
        "best_value": None,
        "winner_id": None,
        "gain": None,
        "min_gain": min_gain,
        "decision": "keep_default",
        "reason": "",
    }
    if default is None:
        out["reason"] = "default_undefined"
        return out
    best_id, best = default_id, default
    for combo_id, value in values.items():
        if value is not None and round(value - best, 9) > 0:  # strictly better: a tie stays with the earlier one, the default first
            best_id, best = combo_id, value
    gain = best - default
    out.update({"best_id": best_id, "best_value": best, "gain": gain})
    if best_id == default_id:
        out["reason"] = "default_is_best_or_tied"
    elif round(gain, 9) >= round(min_gain, 9) and round(gain, 9) > 0:
        out.update({"decision": "adopt", "winner_id": best_id, "reason": "gain_at_least_min"})
    else:
        out["reason"] = f"gain {gain:.4f} is below tuning_min_gain {min_gain}"
    return out


def decide_challenger(
    *,
    baseline: float | None,
    challenger: float | None,
    baseline_vi: float | None,
    challenger_vi: float | None,
    events: Sequence[Mapping[str, Any]],
    adopt_min_gain: float,
    vi_max_drop: float,
) -> dict[str, Any]:
    """The embedder A/B rule of D-20: adopt only if dev nDCG@10 gains at least *adopt_min_gain*, VI dev nDCG@10 drops by at most
    *vi_max_drop* and no OOM or unavailable event occurred; otherwise the default embedder stays.

    ``vi_drop`` is ``baseline_vi - challenger_vi`` (negative when VI improves). Each failed rule adds a code to ``reasons``
    (``events_recorded``, ``undefined_ndcg``, ``gain_below_min``, ``vi_drop_above_max``); ``decision`` is ``adopt`` or ``reject``.
    """
    reasons: list[str] = []
    gain = vi_drop = None
    if events:
        reasons.append("events_recorded")
    if baseline is None or challenger is None or baseline_vi is None or challenger_vi is None:
        reasons.append("undefined_ndcg")
    else:
        gain = challenger - baseline
        vi_drop = baseline_vi - challenger_vi
        if round(gain, 9) < round(adopt_min_gain, 9):
            reasons.append("gain_below_min")
        if round(vi_drop, 9) > round(vi_max_drop, 9):
            reasons.append("vi_drop_above_max")
    return {
        "decision": "reject" if reasons else "adopt",
        "reasons": reasons,
        "gain": gain,
        "vi_drop": vi_drop,
        "rules": {"adopt_min_gain": adopt_min_gain, "vi_max_drop": vi_max_drop},
    }


def _event_kind(exc: BaseException) -> str | None:
    """``oom`` or ``unavailable`` for a failure the challenger rule counts as an event (D-20); ``None`` for anything else."""
    if isinstance(exc, MemoryError):
        return "oom"
    if getattr(exc, "error_code", None) == "llm_unavailable":
        text = f"{getattr(exc, 'reason', '') or ''} {exc}"
        return "oom" if _OOM_TEXT.search(text) else "unavailable"
    return None


# --------------------------------------------------------------------------- tune: arms and rows
def _combo_id(config: Any) -> str:
    """The directory name of one grid arm, e.g. ``tau0.4_wkg0.7_kvec20``."""
    return f"tau{config.similarity_floor:g}_wkg{config.w_kg:g}_kvec{config.k_vec}"


def _tuning_arms(cfg: Any) -> tuple[dict[str, Any], str]:
    """``({combo_id: RetrieverConfig}, default_id)``: the grid of the config on R3 and the shipped default (an extra arm if off-grid).

    Only ``similarity_floor`` (tau), ``w_kg`` and ``k_vec`` differ between arms: ``max_items`` and ``max_tokens_est`` are never tuned.
    """
    from wsi_ai.retrieval.config import RetrieverConfig

    default = RetrieverConfig()
    grid = cfg.tuning_grid
    arms: dict[str, Any] = {}
    for tau in grid.tau:
        for w_kg in grid.w_kg:
            config = dataclasses.replace(default, mode="hybrid", similarity_floor=float(tau), w_kg=float(w_kg), k_vec=int(grid.k_vec))
            arms.setdefault(_combo_id(config), config)
    default_id = _combo_id(default)
    arms.setdefault(default_id, default)
    return arms, default_id


def _read_arms(ctx: EvalContext) -> dict[str, Any] | None:
    path = _retrieval_dir(ctx) / TUNING_DIR / ARMS_FILENAME
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise _fail("internal", f"{ARMS_FILENAME} is not valid JSON") from None
    if not isinstance(doc, dict) or doc.get("schema") != ARMS_SCHEMA:
        raise _fail("internal", f"{ARMS_FILENAME} is not {ARMS_SCHEMA}")
    return doc


def _tune_retrieve(ctx: EvalContext, args: argparse.Namespace) -> int:
    """``tune`` without ``--apply``: retrieve the grid arms (and the challenger) over this run's dev Q&A items."""
    from wsi_ai.evaluation.rag_run import JsonlTable, eval_pass
    from wsi_ai.retrieval.retriever import GraphRAGRetriever
    from wsi_ai.runtime.gpu_lease import resolve_ollama_host

    assert ctx.run is not None
    cfg = ctx.loaded.cfg
    run_dir = ctx.run.run_dir
    challenger_id = args.challenger_index
    if challenger_id is not None and _INDEX_ID.fullmatch(challenger_id) is None:
        raise _fail("path_outside_repo", "--challenger-index must be an index id of the form idx_<16 hex digits>")
    if TUNING_METRIC not in {f"nDCG@{k}" for k in cfg.k.ndcg}:
        raise _fail("internal", f"the configured cut-offs do not score {TUNING_METRIC}")

    gold_set = _load_gold(ctx)
    m1, m1_sha = _read_m1(run_dir)
    entries = [entry for entry in _entries(gold_set, "dev", cfg, m1) if entry.kind == "qa"]
    if not entries:
        raise _fail("internal", "the gold set has no dev Q&A item to tune on")
    arms, default_id = _tuning_arms(cfg)
    challenger_status = None
    if challenger_id is not None and not cfg.embedder_ab.enabled:
        challenger_id, challenger_status = None, "embedder_ab_disabled"

    previous = _read_arms(ctx)
    old_events = list(((previous or {}).get("challenger") or {}).get("events") or []) if challenger_id else []
    with ExitStack() as stack:
        index, settings = _open_index(ctx, cfg.index_id)
        stack.callback(index.close)
        manifest = index.manifest
        fingerprints = {combo: _rcfg(manifest, config) for combo, config in arms.items()}
        challenger: dict[str, Any] | None = None
        if challenger_id is not None:
            cindex, csettings = _open_index(ctx, challenger_id)
            stack.callback(cindex.close)
            cmanifest = cindex.manifest
            same_embedder = dict(cmanifest.embedder).get("digest") == dict(manifest.embedder).get("digest") and dict(
                cmanifest.embedder
            ).get("model") == dict(manifest.embedder).get("model")
            if same_embedder and not ctx.dry_run:
                raise _fail("upstream_missing", "the challenger index was built with the default embedder; build it with the challenger EmbedderSpec")
            if (cmanifest.corpus_version, cmanifest.chunker_config_fingerprint) != (manifest.corpus_version, manifest.chunker_config_fingerprint):
                raise _fail("upstream_missing", "the challenger index was built from another corpus or chunker; chunk ids would not match the qrels")
            challenger = {
                "index_id": cmanifest.index_id,
                "embedder": {"model": cmanifest.embedder["model"], "digest": cmanifest.embedder["digest"]},
                "config_id": default_id,
                "fingerprint": _rcfg(cmanifest, arms[default_id]),
                "events": old_events,
                "complete": False,
                "index": cindex,
                "settings": csettings,
            }

        depth = _depth(cfg)
        tuning_dir = _retrieval_dir(ctx) / TUNING_DIR
        tables = {combo: JsonlTable(tuning_dir / combo / "results.jsonl", key_fields=KEY_FIELDS) for combo in arms}
        ctable = JsonlTable(tuning_dir / CHALLENGER_ARM / "results.jsonl", key_fields=KEY_FIELDS) if challenger else None
        embedder = _query_embedder(index, settings)
        counts = {combo: {"rows": len(entries), "written": 0, "resumed": 0} for combo in arms}
        total = (len(arms) + (1 if challenger else 0)) * len(entries)
        done = 0
        host = resolve_ollama_host(ctx.environ.get("WSI_OLLAMA_HOST"))
        with _mapped_errors(), eval_pass(
            "eval_retrieval",
            run_id=ctx.run.run_id,
            host=host,
            min_free_gib=cfg.min_free_gib.embed,
            wait_s=cfg.lease_wait_s,
            dry_run=ctx.dry_run,
            jobs_db=ctx.resolved.jobs_dir / "jobs.sqlite3",
        ) as ongoing:
            for combo, config in arms.items():
                retriever = GraphRAGRetriever(index, embedder, config=config)
                for entry in entries:
                    key = (entry.item_id, entry.intent, "R3", fingerprints[combo])
                    if tables[combo].has(key):
                        counts[combo]["resumed"] += 1
                    else:
                        pack, trace = retriever.retrieve_with_trace(entry.request)
                        tables[combo].append(_retriever_row(entry, "R3", fingerprints[combo], pack, trace, depth))
                        counts[combo]["written"] += 1
                    done += 1
                    ongoing.boundary(done, total)
            if challenger is not None and ctable is not None:
                cretriever = GraphRAGRetriever(challenger["index"], _query_embedder(challenger["index"], challenger["settings"]), config=arms[default_id])
                stopped = False
                for entry in entries:
                    key = (entry.item_id, entry.intent, "R3", challenger["fingerprint"])
                    if not ctable.has(key):
                        try:
                            pack, trace = cretriever.retrieve_with_trace(entry.request)
                        except Exception as exc:  # only an OOM or unavailable event is recorded; anything else re-raises
                            kind = _event_kind(exc)
                            if kind is None:
                                raise
                            challenger["events"].append({"kind": kind, "item_id": entry.item_id, "detail": f"{type(exc).__name__}: {str(exc)[:160]}"})
                            stopped = True
                            break
                        ctable.append(_retriever_row(entry, "R3", challenger["fingerprint"], pack, trace, depth))
                    done += 1
                    ongoing.boundary(done, total)
                challenger["complete"] = not stopped

        challenger_rows = sum(1 for e in entries if ctable is not None and ctable.has((e.item_id, e.intent, "R3", challenger["fingerprint"]))) if challenger else 0
        document = {
            "schema": ARMS_SCHEMA,
            "split": "dev",
            "metric": TUNING_METRIC,
            "index_id": index.index_id,
            "vectors_id": index.vectors_id,
            "corpus_version": index.corpus_version,
            "embedder": {"model": manifest.embedder["model"], "digest": manifest.embedder["digest"]},
            "default_id": default_id,
            "n_items": len(entries),
            "m1_sources_sha256": m1_sha,
            "m1_provenance": m1.get("m1_provenance"),
            "arms": {
                combo: {
                    "tau": config.similarity_floor,
                    "w_kg": config.w_kg,
                    "k_vec": config.k_vec,
                    "fingerprint": fingerprints[combo],
                    "config": dataclasses.asdict(config),
                }
                for combo, config in arms.items()
            },
            "challenger": None
            if challenger is None
            else {key: value for key, value in challenger.items() if key not in ("index", "settings")} | {"rows": challenger_rows},
            "challenger_status": challenger_status,
            "dry_run": ctx.dry_run,
        }
        arms_path = tuning_dir / ARMS_FILENAME
        _write_json(arms_path, document)
    emit_json(
        {
            "run_dir": str(run_dir),
            "split": "dev",
            "arms": counts,
            "challenger": None
            if challenger is None
            else {"index_id": challenger["index_id"], "rows": challenger_rows, "events": len(challenger["events"])},
            "arms_file": str(arms_path),
        }
    )
    return 0


# --------------------------------------------------------------------------- tune --apply: score the arms, decide, write
def _arm_scores(
    table_path: Path,
    fingerprint: str,
    items: Mapping[str, Any],
    grades_by_group: Mapping[str, Mapping[str, int]],
    relevant_by_item: Mapping[str, Mapping[str, frozenset[str]]],
    cfg: Any,
) -> tuple[list[dict[str, Any]] | None, int]:
    """``(scored rows, n rows found)`` of one arm; ``None`` when the arm does not cover every dev Q&A item."""
    rows = []
    if table_path.is_file():
        rows = [
            row
            for row in _read_jsonl(table_path)
            if row.get("fingerprint") == fingerprint and row.get("split") == "dev" and row.get("system") == "R3" and row.get("kind") == "qa"
        ]
    if {row["item_id"] for row in rows} != set(items):
        return None, len(rows)
    return _score_system(rows, items, grades_by_group, relevant_by_item, cfg), len(rows)


def _ndcg_pair(scored: Sequence[Mapping[str, Any]]) -> tuple[float | None, float | None, int]:
    """``(pooled EN+VI value, VI value, n_groups)`` of the tuning metric over the scored dev rows."""
    value, _reason, _items, n_groups = _cell(scored, TUNING_METRIC)
    vi_value = _cell([s for s in scored if s["lang"] == "vi"], TUNING_METRIC)[0]
    return value, vi_value, n_groups


def _adr_text(doc: Mapping[str, Any]) -> str:
    grid = doc["grid"]
    lines = [
        "# ADR draft: retrieval tuning and embedder A/B on the dev split",
        "",
        "Status: draft, written by `eval_rag.py tune --apply`; the ADR number is assigned when it is entered in docs/DECISIONS.md.",
        f"Label: {DEV_LABEL}. These numbers are dev numbers used for a decision, not a held-out estimate"
        + ("; synthetic world, never publishable." if doc.get("dry_run") else "."),
        "",
        "## Context",
        "",
        (
            f"Index `{doc['index_id']}`, embedder `{doc['embedder']['model']}`. The grid ran on R3 (hybrid) over this run's dev Q&A items "
            f"only; the metric is group-averaged dev {doc['metric']} (EN and VI pooled). Phase 12 smoke runs were not read. "
            f"`{', '.join(doc['never_tuned'])}` are never tuned."
        ),
        "",
        "## Grid",
        "",
        "| combination | tau | w_kg | k_vec | dev nDCG@10 | gain vs default | judged@10 |",
        "|---|---|---|---|---|---|---|",
    ]
    for arm in grid:
        mark = " (default)" if arm["is_default"] else ""
        value = "undefined" if arm["ndcg10"] is None else f"{arm['ndcg10']:.4f}"
        gain = "-" if arm["gain_vs_default"] is None else f"{arm['gain_vs_default']:+.4f}"
        judged = "-" if arm["judged_at_10"] is None else f"{arm['judged_at_10']:.3f}"
        lines.append(f"| `{arm['combo_id']}`{mark} | {arm['tau']:g} | {arm['w_kg']:g} | {arm['k_vec']} | {value} | {gain} | {judged} |")
    adopted = doc["adopted"]
    lines += [
        "",
        f"Rule: a combination replaces the default only if it beats the default by at least tuning_min_gain = {doc['min_gain']}.",
        (
            f"Decision: **{doc['decision']}** ({doc['reason']}). Retriever defaults after this decision: "
            f"tau = {adopted['tau']:g}, w_kg = {adopted['w_kg']:g}, k_vec = {adopted['k_vec']}."
        ),
        "",
        "## Embedder A/B",
        "",
    ]
    challenger = doc["challenger"]
    if challenger["decision"] == "not_run":
        lines.append(f"Not run ({challenger['reason']}); the default embedder stays.")
    else:
        rules = challenger["rules"]
        lines += [
            f"Challenger index `{challenger['index_id']}` ({challenger['embedder']['model']}) against the default embedder at the shipped defaults.",
            (
                f"Rule: adopt only if dev nDCG@10 gains at least {rules['adopt_min_gain']}, VI dev nDCG@10 drops by at most "
                f"{rules['vi_max_drop']} and no OOM or unavailable event occurred."
            ),
            (
                f"Result: gain {challenger['gain']}, VI drop {challenger['vi_drop']}, events {len(challenger['events'])}. "
                f"Decision: **{challenger['decision']}**" + (f" ({', '.join(challenger['reasons'])})." if challenger["reasons"] else ".")
            ),
        ]
    lines += [
        "",
        "## Promotion",
        "",
        "An adopted combination becomes the Phase 12 `RetrieverConfig` default with a `RETRIEVER_VERSION` bump; an adopted challenger "
        "is activated through Phase 11 `index activate` as a new `index_id`, so the `ins_` and `ans_` ids change, which is expected. "
        "No adoption changes nothing. Then `freeze --stage retrieval`. All dev ranked chunks must be judged first: "
        + ("they are." if doc["all_judged"] else "**some are not (see judged_at_10_dev); the freeze will refuse until they are.**"),
        "",
    ]
    return "\n".join(lines)


def _tune_apply(ctx: EvalContext, args: argparse.Namespace) -> int:
    """``tune --apply``: score the retrieved arms against the dev qrels, apply the D-20 rules, write tuning.json and ADR_draft.md."""
    from wsi_ai.evaluation.rag_config import atomic_write_text

    assert ctx.run is not None
    cfg = ctx.loaded.cfg
    _qrels_path(ctx, args.qrels)  # settle where the qrels live first: a dry run in the checkout must name them
    arms_doc = _read_arms(ctx)
    if arms_doc is None:
        raise _fail("upstream_missing", f"{TUNING_DIR}/{ARMS_FILENAME} is missing from the run; run tune without --apply first")
    recorded = arms_doc.get("challenger")
    if args.challenger_index is not None and (recorded is None or recorded["index_id"] != args.challenger_index):
        raise _fail("upstream_missing", "that challenger index was not retrieved in this run; run tune --challenger-index first")

    gold_set = _load_gold(ctx)
    items, grades_by_group, relevant_by_item = _load_judgments(ctx, args.qrels, gold_set, "dev", arms_doc["index_id"])
    tuning_dir = _retrieval_dir(ctx) / TUNING_DIR
    scored_by_arm: dict[str, list[dict[str, Any]]] = {}
    for combo, arm in arms_doc["arms"].items():
        scored, found = _arm_scores(tuning_dir / combo / "results.jsonl", arm["fingerprint"], items, grades_by_group, relevant_by_item, cfg)
        if scored is None:
            raise _fail("upstream_missing", f"the arm {combo} has {found} of {len(items)} dev rows; run tune without --apply first")
        scored_by_arm[combo] = scored
    challenger_scored: list[dict[str, Any]] | None = None
    if recorded is not None:
        challenger_scored, found = _arm_scores(
            tuning_dir / CHALLENGER_ARM / "results.jsonl", recorded["fingerprint"], items, grades_by_group, relevant_by_item, cfg
        )
        if challenger_scored is None and not recorded["events"]:
            raise _fail("upstream_missing", f"the challenger run has {found} of {len(items)} dev rows; run tune --challenger-index again")

    default_id = arms_doc["default_id"]
    pairs = {combo: _ndcg_pair(scored) for combo, scored in scored_by_arm.items()}
    judged = _judged_block(scored_by_arm, grades_by_group, gate_k=cfg.k.pool_depth, split="dev", dry_run=ctx.dry_run)
    rule = decide_grid({combo: pair[0] for combo, pair in pairs.items()}, default_id, cfg.tuning_min_gain)
    default_value = pairs[default_id][0]
    grid = []
    for combo, arm in arms_doc["arms"].items():
        value, vi_value, n_groups = pairs[combo]
        grid.append(
            {
                "combo_id": combo,
                "tau": arm["tau"],
                "w_kg": arm["w_kg"],
                "k_vec": arm["k_vec"],
                "is_default": combo == default_id,
                "ndcg10": value,
                "ndcg10_vi": vi_value,
                "n_groups": n_groups,
                "gain_vs_default": None if value is None or default_value is None else value - default_value,
                "judged_at_10": judged[f"judged_at_{cfg.k.pool_depth}"][combo],
                "unjudged": judged["unjudged"][combo],
                "fingerprint": arm["fingerprint"],
            }
        )
    by_id = {entry["combo_id"]: entry for entry in grid}
    adopted_arm = by_id[rule["winner_id"]] if rule["decision"] == "adopt" else by_id[default_id]

    ab = cfg.embedder_ab
    judged_dev = {combo: judged[f"judged_at_{cfg.k.pool_depth}"][combo] for combo in by_id}
    all_judged = all(n == 0 for n in judged["unjudged"].values())
    if recorded is None:
        reason = "embedder_ab_disabled" if arms_doc.get("challenger_status") == "embedder_ab_disabled" else "no_challenger_index"
        challenger_doc: dict[str, Any] = {"decision": "not_run", "reason": reason}
    else:
        events = list(recorded["events"])
        value = vi_value = None
        if challenger_scored is not None:
            value, vi_value, _n = _ndcg_pair(challenger_scored)
            cjudged = _judged_block({CHALLENGER_ARM: challenger_scored}, grades_by_group, gate_k=cfg.k.pool_depth, split="dev", dry_run=ctx.dry_run)
            judged_dev[CHALLENGER_ARM] = cjudged[f"judged_at_{cfg.k.pool_depth}"][CHALLENGER_ARM]
            all_judged = all_judged and cjudged["unjudged"][CHALLENGER_ARM] == 0
        verdict = decide_challenger(
            baseline=default_value,
            challenger=value,
            baseline_vi=pairs[default_id][1],
            challenger_vi=vi_value,
            events=events,
            adopt_min_gain=ab.adopt_min_gain,
            vi_max_drop=ab.vi_max_drop,
        )
        challenger_doc = {
            **verdict,
            "index_id": recorded["index_id"],
            "embedder": recorded["embedder"],
            "config_id": recorded["config_id"],
            "ndcg10": value,
            "ndcg10_vi": vi_value,
            "baseline_ndcg10": default_value,
            "baseline_ndcg10_vi": pairs[default_id][1],
            "events": events,
            "complete": bool(recorded["complete"]),
            "reason": None,
        }

    honesty = "SYNTHETIC-TESTED" if ctx.dry_run else "REAL-VERIFIED"
    doc = {
        "schema": TUNING_SCHEMA,
        "split": "dev",
        "label": DEV_LABEL,
        "metric": TUNING_METRIC,
        "min_gain": cfg.tuning_min_gain,
        "inputs": "this run's dev Q&A rows and the dev qrels only; Phase 12 smoke runs and the test split are never read",
        "index_id": arms_doc["index_id"],
        "embedder": arms_doc["embedder"],
        "grid": grid,
        "default": {k: by_id[default_id][k] for k in ("combo_id", "tau", "w_kg", "k_vec", "ndcg10")},
        "winner": by_id[rule["best_id"]] if rule["best_id"] is not None else None,
        "decision": rule["decision"],
        "reason": rule["reason"],
        "adopted": {"tau": adopted_arm["tau"], "w_kg": adopted_arm["w_kg"], "k_vec": adopted_arm["k_vec"]},
        "challenger": challenger_doc,
        "judged_at_10_dev": judged_dev,
        "all_judged": all_judged,
        "never_tuned": list(NEVER_TUNED),
        "m1_provenance": arms_doc.get("m1_provenance"),
        "dry_run": ctx.dry_run,
        "honesty_level": honesty,
        "honesty_note": DRY_NOTE if ctx.dry_run else None,
    }
    tuning_path = _retrieval_dir(ctx) / TUNING_FILENAME
    _write_json(tuning_path, doc)
    atomic_write_text(_retrieval_dir(ctx) / ADR_FILENAME, _adr_text(doc))
    emit_json(
        {
            "tuning": str(tuning_path),
            "adr_draft": str(_retrieval_dir(ctx) / ADR_FILENAME),
            "decision": doc["decision"],
            "adopted": doc["adopted"],
            "challenger": challenger_doc["decision"],
            "all_judged": all_judged,
        }
    )
    return 0


def cmd_tune(args: argparse.Namespace) -> int:
    """Dev-only retrieval tuning (D-20): the 9-combination grid on R3 (k_vec 20) and the embedder A/B, with the adoption rules.

    Without --apply: retrieve the arms over this run's dev Q&A items into retrieval/tuning/<combo_id>/results.jsonl (and
    retrieval/tuning/challenger/ for --challenger-index, an index built with the challenger embedder and never activated, run at
    the shipped defaults); pool then collects them for the judgments. With --apply, after the judgments: score the arms, adopt a
    combination only if its group-averaged dev nDCG@10 (EN and VI pooled) beats the default (0.40, 0.7) by at least
    tuning_min_gain, adopt the challenger only if dev nDCG@10 gains at least 0.03, VI dev nDCG@10 drops by at most 0.01 and no OOM
    or unavailable event occurred, and write retrieval/tuning.json and retrieval/ADR_draft.md. max_items and max_tokens_est
    are never tuned. --split test is refused (exit 2, test_access_refused) before anything is read.
    """
    if args.split != "dev":
        raise _fail("test_access_refused", "tune runs on the dev split only: no retrieval parameter or embedder is chosen from test results (D-20)")
    ctx = load_context(args, need_run=True)
    return _tune_apply(ctx, args) if args.apply else _tune_retrieve(ctx, args)
