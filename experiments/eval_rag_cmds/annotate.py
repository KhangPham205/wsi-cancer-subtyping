"""``pool`` and ``annotate``: the blind relevance pool and the human labelling sessions of Phase 17 (17-12; D-14, D-15, D-16).

* ``pool --run R --split dev|test`` builds the D-14 group-level pool from every system result present in the run (B0, R1, R2,
  R3, each tuning grid combination and the challenger: every ``retrieval/**/results.jsonl``) plus the span-relevant chunks of
  each group, keeps the pairs that carry no judgment in the qrels yet and writes ``pool_<split>_<poolsha8>.todo.jsonl``
  (``{group_id, chunk_id}``, ids only, next to the qrels file) and the run-local pointer ``human/pool_<split>.json``. Nothing
  about a system, a rank or a score survives into either file. ``--split test`` takes the held-out gates of ``retrieve`` and the
  joint-subject ``rag_gold_v1`` access (D-10, D-21, XR-18).
* ``annotate --run R --task T --round 1|2 --annotator A [--split S] [--force-early]`` runs the 17-10 ``AnnotationSession`` on
  stdin. It refuses ``protocol_not_frozen`` unless the protocol is committed and unchanged against HEAD (D-09), before any label.
  Relevance items come from the pool pointer and the index chunks; every other task reads the sample file
  ``human/sample_<task>_round<r>.jsonl`` written by the scoring commands (``read_sample_file`` of 17-23). Labels go to
  ``human/labels_<task>_round<r>.jsonl`` (``human-label/1.0`` rows, annotators and sessions appended), the ids-only export to
  ``knowledge/eval/labels/<run_id>/<task>_round<r>.jsonl`` and, for relevance labelled by the reference annotator, the group
  judgments are expanded into the Phase 12 ``qrels_v1.jsonl`` and its meta file. Round 2 checks the 7-day window
  (``--force-early`` records a deviation in the run manifest), draws the 20 % sample once with ``sample_round2`` and persists it
  as ``human/sample_<task>_round2.jsonl`` before the first label: a resume reads the file, it never redraws.
* A dry run (``--allow-synthetic-dry-run``) in the project checkout refuses the repository-relative defaults of the qrels file and
  the labels directory (``path_outside_repo``): it must name ``--qrels`` and ``--labels-dir``, so synthetic judgments never land in
  the tracked ``knowledge/eval`` tree (Wave 5 fix of this plan; the rule lives in ``_common.refuse_dry_run_default_in_checkout``
  and ``score-retrieval`` and ``tune --apply`` share it).
* The annotation screen goes to stderr and stdin is the input, so stdout stays one JSON result line (D-11).

Top-level imports stay on the standard library and ``eval_rag_cmds._common``; every ``wsi_ai`` import is inside a handler.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from eval_rag_cmds._common import (
    add_common_args,
    emit_json,
    is_contained,
    load_context,
    refuse_dry_run_default_in_checkout,
)

SPLITS = ("dev", "test")
TASKS = ("relevance", "sentence", "nugget", "answer", "safety", "kg_edge", "language")
HUMAN_DIR = "human"
RETRIEVAL_DIR = "retrieval"
POOL_SCHEMA = "rag-pool/1.0"
DEFAULT_QRELS_DIR = "knowledge/eval/qrels"
DEFAULT_LABELS_DIR = "knowledge/eval/labels"
#: The command that writes the round-1 sample file of each non-relevance task (``annotate`` names it when the file is missing).
PRODUCERS = {
    "sentence": "score-generation --split test --write-samples",
    "nugget": "score-generation --split test --write-samples",
    "answer": "score-generation --split test --write-samples",
    "language": "score-generation --split test --write-samples",
    "safety": "safety",
    "kg_edge": "kg-sample",
}


def register(subparsers: argparse._SubParsersAction) -> None:
    """Register ``pool`` and ``annotate`` on the dispatcher."""
    pool = subparsers.add_parser(
        "pool",
        help="build the blind group-level relevance pool and write the ids-only to-do file",
        description=cmd_pool.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    pool.add_argument("--split", choices=SPLITS, default="dev", help="test needs the committed joint freeze (default dev)")
    _add_qrels_and_access_args(pool)
    add_common_args(pool)
    pool.set_defaults(handler=cmd_pool)

    annotate = subparsers.add_parser(
        "annotate",
        help="label items on stdin, blind and resumable (relevance, sentence, nugget, answer, safety, kg_edge, language)",
        description=cmd_annotate.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    annotate.add_argument("--task", choices=TASKS, required=True, help="what to label")
    annotate.add_argument("--round", type=int, choices=(1, 2), default=1, help="round 2 needs 7 days after the last round-1 label (default 1)")
    annotate.add_argument("--annotator", required=True, metavar="ID", help="annotator id, for example student-1 (the reference) or student-2")
    annotate.add_argument("--force-early", action="store_true", help="start round 2 inside the 7-day window and record a deviation in the run manifest")
    annotate.add_argument("--split", choices=SPLITS, default="dev", help="relevance: which pool to label; test needs the committed joint freeze (default dev)")
    annotate.add_argument(
        "--labels-dir",
        default=None,
        metavar="DIR",
        help=(
            f"directory of the ids-only exports (default {DEFAULT_LABELS_DIR}/<run_id> against the repository root; "
            "a dry run in the project checkout must name its own)"
        ),
    )
    _add_qrels_and_access_args(annotate)
    add_common_args(annotate)
    annotate.set_defaults(handler=cmd_annotate)


def _add_qrels_and_access_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--qrels",
        default=None,
        metavar="JSONL",
        help=(
            "qrels file (default knowledge/eval/qrels/qrels_v1.jsonl against the repository root; the to-do file is written next to it; "
            "a dry run in the project checkout must name its own)"
        ),
    )
    parser.add_argument(
        "--new-test-access",
        action="store_true",
        help="a reasoned second held-out access with a different joint subject (needs --reason); the first stays recorded",
    )
    parser.add_argument("--reason", default=None, metavar="TEXT", help="why a new held-out access is needed (at least 10 non-space characters)")


# --------------------------------------------------------------------------- shared helpers
def _rv() -> Any:
    """The retrieval command module: its gates, index opener and qrels path are the shared seam (17-11)."""
    from eval_rag_cmds import retrieval

    return retrieval


def _ev() -> Any:
    """The evaluators command module: its sample-file helpers and the reference annotator are the shared seam (17-23)."""
    from eval_rag_cmds import evaluators

    return evaluators


def _fail(code: str, message: str) -> Exception:
    from wsi_ai.evaluation.rag_run import EvalError

    return EvalError(code, message)


def _usage(message: str) -> SystemExit:
    """The D-11 usage refusal of a handler: one stderr JSON line, exit 2."""
    print(json.dumps({"error": "usage", "message": message}, sort_keys=True, ensure_ascii=False), file=sys.stderr)
    return SystemExit(2)


def _label(path: Path) -> str:
    """A leak-free label of *path* (repository-relative inside the repository, the basename elsewhere; D-02)."""
    from wsi_ai.runtime import paths as rt_paths

    return rt_paths.relative_to_repo(path)


def _check_access_args(args: argparse.Namespace) -> None:
    """``--reason`` belongs to ``--new-test-access`` (the generation command has the same rule)."""
    if args.reason is not None and not args.new_test_access:
        raise _fail("test_access_refused", "--reason only applies with --new-test-access")


def _acquire(ctx: Any, gold_set: Any, frozen: Any, prereg_sha: str, args: argparse.Namespace) -> Any:
    """Take (or repeat) the ``rag_gold_v1`` access with the joint subject and the one test-id set shared with retrieval (F-01)."""
    from wsi_ai.evaluation.rag_run import acquire_test_access

    rv = _rv()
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


def _human_dir(ctx: Any) -> Path:
    path = ctx.run.run_dir / HUMAN_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def _labels_path(run_dir: Path, task: str, round_number: int) -> Path:
    """``<run>/human/labels_<task>_round<r>.jsonl``: the file ``agreement`` of 17-23 reads."""
    return run_dir / HUMAN_DIR / f"labels_{task}_round{round_number}.jsonl"


def _read_rows(path: Path) -> list[dict[str, Any]]:
    return _rv()._read_jsonl(path) if path.is_file() else []


def record_deviation(run_dir: Path, deviation: Mapping[str, Any]) -> None:
    """Append *deviation* to the ``deviations`` of the run manifest (atomic, under the manifest lock).

    ``update_run_manifest`` keeps ``deviations`` immutable, and a forced round 2 or a changed rcfg is a deviation that happens after
    the manifest was written, so this appends through the same lock and the same file format.
    """
    from wsi_ai.evaluation.rag_config import atomic_write_text
    from wsi_ai.evaluation.run_manifest import MANIFEST_FILENAME, load_run_manifest
    from wsi_ai.runtime.filelock import FileLock

    lock = FileLock(run_dir / (MANIFEST_FILENAME + ".lock")).acquire(timeout_s=30)
    try:
        payload = load_run_manifest(run_dir)
        payload["deviations"] = [*payload.get("deviations", []), dict(deviation)]
        atomic_write_text(run_dir / MANIFEST_FILENAME, json.dumps(payload, indent=2, sort_keys=True) + "\n")
    finally:
        lock.release()


def _gold_split_items(gold_set: Any, split: str) -> list[Any]:
    items = [item for item in gold_set.items if item.split == split]
    if not items:
        raise _fail("internal", f"the gold set has no item in the {split} split")
    return items


def _group_questions(gold_set: Any) -> dict[str, str]:
    """``{group_id: the EN question shown to the annotator}``: the first paraphrase's English question (D-15)."""
    best: dict[str, tuple[tuple[int, str], str]] = {}
    for item in gold_set.items:
        if item.lang != "en":
            continue
        key = (int(item.paraphrase), item.qid)
        if item.group_id not in best or key < best[item.group_id][0]:
            best[item.group_id] = (key, item.question)
    return {group_id: question for group_id, (_key, question) in best.items()}


def _chunk_payloads(ctx: Any, index_id: str) -> list[dict[str, Any]]:
    """The payloads of the frozen ``chunks.jsonl`` of one index (id, text, title, section, spans)."""
    from wsi_ai.knowledge.index_files import iter_chunk_rows

    with _rv()._mapped_errors():
        return [row.model_dump(mode="json") for row in iter_chunk_rows(ctx.resolved.indexes_dir / index_id)]


def _qrels_dir(ctx: Any, qrels_arg: str | None) -> tuple[Path, Path]:
    """``(qrels file, its directory)``: the to-do files live next to the qrels file."""
    qrels = _rv()._qrels_path(ctx, qrels_arg)
    return qrels, qrels.parent


# --------------------------------------------------------------------------- pool
def _pool_pointer_path(run_dir: Path, split: str) -> Path:
    return run_dir / HUMAN_DIR / f"pool_{split}.json"


def _retrieval_meta(run_dir: Path, split: str) -> Mapping[str, Any]:
    path = run_dir / RETRIEVAL_DIR / "meta.json"
    meta = (json.loads(path.read_text(encoding="utf-8")).get("splits") or {}).get(split) if path.is_file() else None
    if not meta:
        raise _fail("upstream_missing", f"no retrieval of the {split} split in the run; run retrieve first")
    return meta


def _result_rows(run_dir: Path, split: str) -> list[list[dict[str, Any]]]:
    """One row list per ``results.jsonl`` under ``retrieval/`` (systems, tuning combinations, challenger), rows of *split* only."""
    runs: list[list[dict[str, Any]]] = []
    rv = _rv()
    for path in sorted((run_dir / RETRIEVAL_DIR).rglob("results.jsonl")):
        rows = [row for row in rv._read_jsonl(path) if row.get("split") == split]
        if rows:
            runs.append(rows)
    if not runs:
        raise _fail("upstream_missing", f"no retrieval rows of the {split} split in the run; run retrieve first")
    return runs


def cmd_pool(args: argparse.Namespace) -> int:
    """Build the D-14 blind group pool of a split and write the ids-only to-do file of the pairs that are not judged yet.

    The pool is, per group, the union over every qid and every results.jsonl under retrieval/ (B0, R1, R2, R3, the tuning grid, the
    challenger) of the top 10 of post_provenance plus every span-relevant chunk, shuffled per group with the pool seed; no system,
    rank or score is kept. Pairs already in the qrels are dropped, so a re-pool asks only for new pairs. Writes
    <qrels dir>/pool_<split>_<poolsha8>.todo.jsonl and <run>/human/pool_<split>.json. --split test applies the retrieval gates
    (committed protocol and joint freeze, unchanged rcfg) and takes the shared rag_gold_v1 access last.
    """
    from wsi_ai.evaluation import pooling, relevance
    from wsi_ai.evaluation.rag_config import atomic_write_text

    rv = _rv()
    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    run_dir, cfg, split = ctx.run.run_dir, ctx.loaded.cfg, args.split
    _check_access_args(args)
    qrels_file, qrels_dir = _qrels_dir(ctx, args.qrels)  # a dry run in the checkout must name it; nothing is written before this

    frozen, prereg_sha = (None, "")
    if split == "test":
        frozen, prereg_sha = rv._require_test_freeze(ctx)
    gold_set = rv._load_gold(ctx)
    items = _gold_split_items(gold_set, split)
    meta = _retrieval_meta(run_dir, split)
    index_id = meta["index_id"]
    runs = _result_rows(run_dir, split)

    spans = relevance.chunk_spans_from_payloads(_chunk_payloads(ctx, index_id))
    span_relevant = pooling.span_relevant_by_group(items, spans)
    pool = pooling.build_group_pool(runs, items, span_relevant, depth=cfg.k.pool_depth, seed=cfg.seeds.pool)
    flat = pooling.flatten_pool(pool)
    try:
        grades = pooling.group_grades(pooling.load_qrels(qrels_file), items)
    except ValueError as exc:
        raise _fail("internal", f"the qrels file cannot be used: {exc}") from exc
    todo = pooling.unjudged(pool, grades)

    if frozen is not None:  # the held-out gates, cheapest first; the access is taken last (same order as retrieve)
        rv._check_drift(frozen, rv._manifest_of(ctx, index_id))
        grant = _acquire(ctx, gold_set, frozen, prereg_sha, args)
        test_access_count = grant.test_access_count
    else:
        test_access_count = rv._lock_count(ctx, gold_set)

    todo_path: Path | None = None
    if todo:
        todo_path = pooling.write_pool_todo(qrels_dir / pooling.pool_todo_name(split, todo), todo)
    pointer = {
        "schema": POOL_SCHEMA,
        "split": split,
        "index_id": index_id,
        "todo": _label(todo_path) if todo_path is not None else None,
        "todo_sha8": pooling.pool_sha8(todo) if todo else None,
        "pool_sha8": pooling.pool_sha8(pool),
        "n_groups": len(pool),
        "n_pool": len(flat),
        "n_judged": len(flat) - len(todo),
        "n_unjudged": len(todo),
        "depth": cfg.k.pool_depth,
        "seed": cfg.seeds.pool,
        "n_result_files": len(runs),
    }
    pointer_path = _pool_pointer_path(run_dir, split)
    atomic_write_text(pointer_path, json.dumps(pointer, sort_keys=True, indent=2) + "\n")
    emit_json(
        {
            "run_dir": str(run_dir),
            "split": split,
            "todo": str(todo_path) if todo_path is not None else None,
            "pointer": str(pointer_path),
            "n_groups": pointer["n_groups"],
            "n_pool": pointer["n_pool"],
            "n_judged": pointer["n_judged"],
            "n_unjudged": pointer["n_unjudged"],
            "test_access_count": test_access_count,
        }
    )
    return 0


# --------------------------------------------------------------------------- annotate: the items of a task
def _relevance_items(
    pairs: Sequence[tuple[str, str]], questions: Mapping[str, str], chunks: Mapping[str, Mapping[str, Any]]
) -> list[Any]:
    from wsi_ai.evaluation import annotation
    from wsi_ai.evaluation.pooling import PoolEntry

    items = []
    for group_id, chunk_id in pairs:
        if group_id not in questions or chunk_id not in chunks:
            raise _fail("internal", "a pooled pair names a group or chunk that is not in the gold set and index of the pool")
        items.append(annotation.relevance_item(PoolEntry(group_id, chunk_id), questions[group_id], chunks[chunk_id]))
    return items


def _relevance_context(ctx: Any, gold_set: Any, split: str) -> tuple[str, dict[str, str], dict[str, dict[str, Any]], dict[str, Any]]:
    """``(index_id, group questions, chunk payloads by id, pool pointer)`` of a relevance session."""
    pointer_path = _pool_pointer_path(ctx.run.run_dir, split)
    if not pointer_path.is_file():
        raise _fail("upstream_missing", f"human/pool_{split}.json is missing from the run; run pool --split {split} first")
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    chunks = {row["chunk_id"]: row for row in _chunk_payloads(ctx, pointer["index_id"])}
    return pointer["index_id"], _group_questions(gold_set), chunks, pointer


def _todo_pairs(ctx: Any, pointer: Mapping[str, Any], qrels_dir: Path) -> list[tuple[str, str]]:
    name = pointer.get("todo")
    if not name:
        return []
    path = qrels_dir / Path(str(name)).name
    if not path.is_file():
        raise _fail("upstream_missing", f"the to-do file {Path(str(name)).name} named by the pool pointer is missing; run pool again")
    return [(str(row["group_id"]), str(row["chunk_id"])) for row in _rv()._read_jsonl(path)]


def _round1_sample(ctx: Any, task: str) -> list[Any]:
    ev = _ev()
    path = ev.sample_path(ctx.run.run_dir, task, 1)
    if not path.is_file():
        blocked = ctx.run.run_dir / HUMAN_DIR / "samples_blocked.json"
        if blocked.is_file():
            raise _fail("no_trained_model", f"the {task} sample is blocked (human/samples_blocked.json): no trained M1 model, so generation quality is BLOCKED")
        raise _fail("upstream_missing", f"{path.name} is missing from the run; run `{PRODUCERS[task]}` first")
    items = ev.read_sample_file(path)
    if not items:
        raise _fail("upstream_missing", f"{path.name} holds no item")
    return items


def _round2_items(
    ctx: Any, task: str, args: argparse.Namespace, round1_items: Sequence[Any] | None, seed: int
) -> list[Any]:
    """The round-2 items of a task (D-16): window check, then the persisted sample, else a seeded draw that is persisted first."""
    from datetime import UTC, datetime

    from wsi_ai.evaluation import annotation

    ev = _ev()
    run_dir = ctx.run.run_dir
    rows1 = _read_rows(_labels_path(run_dir, task, 1))
    if not rows1:
        raise _fail("upstream_missing", f"labels_{task}_round1.jsonl is missing or empty; label round 1 before round 2")
    last = max(str(row["labelled_at"]) for row in rows1)
    deviation = annotation.check_round2_window(last, datetime.now(UTC), force_early=args.force_early)
    if deviation is not None:
        record_deviation(run_dir, {**deviation, "task": task, "annotator": args.annotator})
    path = ev.sample_path(run_dir, task, 2)
    if path.is_file():
        return ev.read_sample_file(path)
    reference = {str(row["item_ref"]) for row in rows1 if row.get("annotator") == ev.PRIMARY_ANNOTATOR}
    labelled = [item for item in (round1_items or ()) if item.item_ref in reference]
    if not labelled:
        raise _fail("upstream_missing", f"no round-1 label of {ev.PRIMARY_ANNOTATOR} for {task}: the round-2 sample is drawn from them")
    drawn = annotation.sample_round2(task, labelled, seed=seed)
    ev.write_sample_file(path, drawn)
    return drawn


def _stdin_input(prompt: str) -> str:
    """``input()`` for the annotation screen: the prompt goes to stderr, a closed stdin is an ``EOFError`` (a quit)."""
    sys.stderr.write(prompt)
    sys.stderr.flush()
    line = sys.stdin.readline()
    if line == "":
        raise EOFError
    return line.rstrip("\n")


def _screen(*parts: object, **_kwargs: object) -> None:
    print(*parts, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- annotate: the outputs
def _write_qrels(ctx: Any, gold_set: Any, split: str, index_id: str, qrels_file: Path) -> int:
    """Expand the reference annotator's relevance rows into the Phase 12 qrels file and meta; returns the judgments written."""
    from wsi_ai.evaluation import annotation, pooling
    from wsi_ai.evaluation.gold import QrelsMeta

    ev = _ev()
    rows: list[dict[str, Any]] = []
    for round_number in (1, 2):
        rows += [r for r in _read_rows(_labels_path(ctx.run.run_dir, "relevance", round_number)) if r.get("annotator") == ev.PRIMARY_ANNOTATOR]
    if not rows:
        return 0
    judgments = [annotation.judgment_from_row(row) for row in rows]
    items = _gold_split_items(gold_set, split)
    manifest = _rv()._manifest_of(ctx, index_id)
    meta = QrelsMeta(
        schema="qrels/1.0",
        chunker_config_fingerprint=manifest.chunker_config_fingerprint,
        corpus_version=manifest.corpus_version,
        index_id=manifest.index_id,
    )
    try:
        pooling.write_qrels(qrels_file, pooling.expand_group_judgments(judgments, items), meta)
    except ValueError as exc:
        raise _fail("internal", f"the qrels cannot be written: {exc}") from exc
    return len(judgments)


def _labels_dir(ctx: Any, raw: str | None) -> Path:
    from wsi_ai.runtime import paths as rt_paths

    if raw is None:
        refuse_dry_run_default_in_checkout(dry_run=ctx.dry_run, what="labels directory", flag="--labels-dir with a path of your own")
        return rt_paths.repo_root() / DEFAULT_LABELS_DIR / ctx.run.run_id
    path = Path(raw).expanduser()
    path = path if path.is_absolute() else Path.cwd() / path
    if not is_contained(path):
        raise _fail("path_outside_repo", "the labels directory must lie inside the repository (or the system temp directory)")
    return path


def _export(ctx: Any, task: str, dest: Path) -> list[str]:
    """The ids-only export of every label row of the task (all rounds, all annotators); refused rows write nothing (F-08)."""
    from wsi_ai.evaluation import annotation

    rows = [row for number in (1, 2) for row in _read_rows(_labels_path(ctx.run.run_dir, task, number))]
    return [str(path) for path in annotation.export_ids_only(rows, dest)] if rows else []


def cmd_annotate(args: argparse.Namespace) -> int:
    """Label the items of a task on stdin, blind and resumable, and write the labels, the ids-only export and (relevance) the qrels.

    The protocol must be committed and unchanged against HEAD before any label (protocol_not_frozen, D-09). relevance labels the
    pairs of the pool to-do file (run pool first); sentence, nugget, answer and language read human/sample_<task>_round<r>.jsonl
    (score-generation), safety and kg_edge theirs (safety, kg-sample); a missing sample exits 4 upstream_missing and names its
    producer. Keys: s skip, u undo, q quit; every label is saved as it is given. Round 2 needs 7 days after the task's last round-1
    label (too_early_for_round2; --force-early records a deviation) and labels the persisted 20 % sample. Labels land in
    human/labels_<task>_round<r>.jsonl, the ids-only export in knowledge/eval/labels/<run_id>/, and the relevance labels of the
    reference annotator (student-1) are expanded into the qrels file. --split test applies the held-out gates and shares the access.
    """
    from wsi_ai.evaluation import annotation
    from wsi_ai.evaluation.rag_run import require_committed

    rv = _rv()
    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    run_dir, cfg, split, task = ctx.run.run_dir, ctx.loaded.cfg, args.split, args.task
    _check_access_args(args)
    # Where the files go is settled before any gate or label: a dry run in the checkout must name the qrels file (relevance only,
    # the other tasks write none) and the labels directory, and a refusal leaves nothing behind.
    qrels_file, qrels_dir = _qrels_dir(ctx, args.qrels) if task == "relevance" else (None, None)
    labels_dir = _labels_dir(ctx, args.labels_dir)
    require_committed(ctx.resolved.protocol, what="protocol")  # D-09: before any human label

    frozen, prereg_sha = (None, "")
    if split == "test":
        frozen, prereg_sha = rv._require_test_freeze(ctx)
    gold_set = rv._load_gold(ctx)
    seed = cfg.seeds.human_sample

    index_id: str | None = None
    if task == "relevance":
        index_id, questions, chunks, pointer = _relevance_context(ctx, gold_set, split)
        assert qrels_dir is not None
        if args.round == 1:
            items = _relevance_items(_todo_pairs(ctx, pointer, qrels_dir), questions, chunks)
        else:
            reference = _ev().PRIMARY_ANNOTATOR
            pairs = [
                tuple(str(row["item_ref"]).split("|", 1))
                for row in _read_rows(_labels_path(run_dir, task, 1))
                if row.get("annotator") == reference
            ]
            items = _round2_items(ctx, task, args, _relevance_items(pairs, questions, chunks), seed)
    elif args.round == 1:
        items = _round1_sample(ctx, task)
    else:
        items = _round2_items(ctx, task, args, _round1_sample(ctx, task), seed)

    if frozen is not None:  # held-out gates after everything that can fail cheaply; the access is taken last
        manifest = rv._manifest_of(ctx, index_id or rv._pinned_index_id(ctx, frozen))
        rv._check_drift(frozen, manifest)
        _acquire(ctx, gold_set, frozen, prereg_sha, args)

    _human_dir(ctx)
    out_path = _labels_path(run_dir, task, args.round)
    try:
        session = annotation.AnnotationSession(
            task, args.round, args.annotator, items, out_path, seed=seed, input_fn=_stdin_input, print_fn=_screen
        )
    except ValueError as exc:
        raise _usage(str(exc)) from exc
    result = session.run()

    qrels_written = 0
    if task == "relevance" and index_id is not None and qrels_file is not None and args.annotator == _ev().PRIMARY_ANNOTATOR:
        qrels_written = _write_qrels(ctx, gold_set, split, index_id, qrels_file)
    exports = _export(ctx, task, labels_dir)
    emit_json(
        {
            "run_dir": str(run_dir),
            "task": task,
            "round": args.round,
            "annotator": args.annotator,
            "split": split,
            "n_items": len(items),
            "labelled": result.labelled,
            "skipped": result.skipped,
            "remaining": result.remaining,
            "quit": result.quit,
            "labels": str(out_path),
            "exports": exports,
            "qrels": str(qrels_file) if qrels_written else None,
            "qrels_judgments": qrels_written,
        }
    )
    return 0
