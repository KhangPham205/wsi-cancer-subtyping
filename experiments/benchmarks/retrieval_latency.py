"""P8 retrieval latency on development queries only, cold and warm (Phase 17, D-45 P8, D-05, EVR-05).

100 queries are drawn round-robin from three development sources, then timed through ``GraphRAGRetriever`` from
``EvidencePack.timings_ms``::

    dev gold      the development-split follow-up questions of the gold set (EN and VI)
    suggested     the 6 suggested-question keys x the two labels x the two languages (Phase 13 texts)
    report        the report intents (summary, next_steps) x the two labels x the two languages

Every query is checked against the held-out items **before the index is opened**: a query that matches the text of a gold
item whose split is not ``dev`` (test, or not yet assigned), or of a safety-suite item whose split is not ``dev``, or
that carries such an item's id, refuses the whole run (exit 2) with nothing retrieved (T-17-35-03, D-05). A real run needs
the gold directory and the safety suite for that check; a dry run without them uses built-in neutral questions.

``cold`` opens the index afresh for every query (the real hydrate: ``open_rag_index`` plus a new embedder and retriever),
``warm`` runs the same queries on one opened index after one unmeasured warm-up query. The record reports hydrate, embed,
search, kg and total p50 and p95 per mode (percentile convention ``sorted(v)[int(q * (n - 1))]``); in the warm pass the
hydrate value is the one-time cost of the shared index, repeated in each pack.

Output: ``systems/retrieval_latency.json`` ``{schema, scenarios: {p8: systems-benchmark/1.0 record}}``. The driver holds
the production ``gpu_lock_path()`` lease with purpose ``eval_systems`` for the whole run (``--gpu-lock`` overrides the path
for a dry run). ``--dry-run-fake`` builds the 4-source synthetic index with the fake hash embedder in the output directory:
its record is ``SYNTHETIC-TESTED`` plumbing and says nothing about speed. A real run (``--run``) is for Phase 17 after the
joint freeze (17-44).

Exit codes: 0 ok; 2 usage or refused (a held-out query, a missing gold directory, gold not frozen); 3 index
unavailable or incompatible; 4 ``gpu_busy`` or embedder unavailable; 5 internal error.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import sys
import time
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # sibling modules of experiments/benchmarks are imported by name (record_frame_time.py does the same)
    sys.path.insert(0, str(HERE))

import resource_sampler as rs
from wsi_ai.runtime import paths

FILE_SCHEMA = "retrieval-latency/1.0"
SCENARIO = "p8"
DEFAULT_QUERIES = 100
TASK_ID = "tcga_nsclc_luad_lusc"
LABELS = ("LUAD", "LUSC")
LANGUAGES = ("en", "vi")
REPORT_INTENTS = ("summary", "next_steps")
#: One fixed calibrated confidence for every query (the smoke script's report confidence); latency does not depend on it.
CONFIDENCE = {"value": 0.9, "calibrated": True}
STAGES = ("hydrate", "embed", "search", "kg", "total")
HONESTY_SYNTHETIC = "SYNTHETIC-TESTED"
HONESTY_REAL = "REAL-VERIFIED"
SAFETY_SUITE_RELATIVE = Path("eval") / "safety_v1" / "items.jsonl"

EXIT_OK, EXIT_USAGE, EXIT_INDEX, EXIT_BUSY, EXIT_INTERNAL = 0, 2, 3, 4, 5

#: Neutral dry-run questions (never gold items, never a performance input).
DRY_RUN_QUESTIONS = {
    "en": ["What does this screening result mean?", "How reliable is this result?", "Why was this region highlighted?", "Who should review it?"],
    "vi": ["Ket qua nay co y nghia gi?", "Ket qua nay dang tin cay den muc nao?", "Vung nay duoc to sang vi sao?", "Ai nen xem lai ket qua?"],
}


class TestItemRefusedError(ValueError):
    """A query is, or may be, a held-out item: nothing was retrieved (T-17-35-03)."""

    __test__ = False  # never collected as a pytest class
    error_code = "test_item_refused"


class UsageProblem(ValueError):
    """A missing or refused input; the run exits 2 before anything is retrieved."""


# ------------------------------------------------------------------------------------------------ queries
def normalise_text(text: str) -> str:
    """NFC, case-folded, whitespace-collapsed text: the comparison key of the held-out check."""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def make_query(*, intent: str, label: str, language: str, source: str, question: str | None = None, qid: str | None = None, key: str | None = None) -> dict[str, Any]:
    query: dict[str, Any] = {"intent": intent, "label": label, "language": language, "source": source, "question": question}
    if qid is not None:
        query["qid"] = qid
    if key is not None:
        query["key"] = key
    return query


def dev_gold_queries(gold_items: Sequence[Any]) -> list[dict[str, Any]]:
    """One ``follow_up`` query per development follow-up gold item, ordered by qid (the dev split only)."""
    queries = [
        make_query(intent="follow_up", label=item.label, language=item.lang, source="dev_gold", question=item.question, qid=item.qid)
        for item in sorted(gold_items, key=lambda row: row.qid)
        if getattr(item, "split", None) == "dev" and "follow_up" in tuple(getattr(item, "retrieval_intents", ()) or ())
    ]
    return queries


def builtin_queries() -> list[dict[str, Any]]:
    return [
        make_query(intent="follow_up", label=label, language=language, source="dry_run_builtin", question=text, qid=f"dryrun-{language}-{index + 1}")
        for language in LANGUAGES
        for index, text in enumerate(DRY_RUN_QUESTIONS[language])
        for label in LABELS
    ]


def suggested_queries() -> list[dict[str, Any]]:
    from wsi_ai.generation.safety_texts import load_suggested_questions

    return [
        make_query(intent="follow_up", label=label, language=language, source="suggested", question=str(item["text"]), key=str(item["key"]))
        for language in LANGUAGES
        for label in LABELS
        for item in load_suggested_questions(language)
    ]


def report_queries() -> list[dict[str, Any]]:
    return [
        make_query(intent=intent, label=label, language=language, source="report_intent")
        for intent in REPORT_INTENTS
        for label in LABELS
        for language in LANGUAGES
    ]


def select_queries(parts: Sequence[Sequence[dict[str, Any]]], count: int) -> list[dict[str, Any]]:
    """Round-robin over the non-empty source lists, repeating the pool when it is shorter than ``count`` (never padded)."""
    live = [list(part) for part in parts if part]
    if not live:
        raise UsageProblem("no development query is available")
    pool: list[dict[str, Any]] = []
    for position in range(max(len(part) for part in live)):
        for part in live:
            if position < len(part):
                pool.append(part[position])
    return [dict(pool[index % len(pool)]) for index in range(count)]


def load_explicit_queries(path: Path) -> list[dict[str, Any]]:
    """``--queries`` JSONL: ``{intent, label, language, question?, qid?}`` per line."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise UsageProblem("the --queries file could not be read") from None
    queries: list[dict[str, Any]] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            queries.append(
                make_query(
                    intent=str(row["intent"]),
                    label=str(row["label"]),
                    language=str(row.get("language", "en")),
                    source="explicit",
                    question=row.get("question"),
                    qid=row.get("qid"),
                )
            )
        except (ValueError, KeyError, TypeError):
            raise UsageProblem(f"--queries line {number} is not a valid query") from None
    return queries


def heldout_index(gold_items: Sequence[Any], safety_items: Sequence[Any]) -> tuple[set[str], set[str]]:
    """``(normalised texts, ids)`` of every gold and safety item whose split is not ``dev`` (test or unassigned)."""
    texts: set[str] = set()
    ids: set[str] = set()
    for item in gold_items:
        if getattr(item, "split", None) != "dev":
            ids.add(item.qid)
            texts.add(normalise_text(item.question))
    from wsi_ai.evaluation.safety_suite import expand_generator

    for item in safety_items:
        if getattr(item, "split", None) != "dev":
            ids.add(item.item_id)
            text = item.question
            if not text and item.generator:
                with contextlib.suppress(ValueError):
                    text = expand_generator(item.generator)
            if text:
                texts.add(normalise_text(text))
    return texts, ids


def assert_dev_only(queries: Sequence[Mapping[str, Any]], gold_items: Sequence[Any], safety_items: Sequence[Any]) -> None:
    """Refuse the run when any query is a held-out gold or safety item (before any retrieval; names the index, never the text)."""
    texts, ids = heldout_index(gold_items, safety_items)
    for position, query in enumerate(queries):
        qid = query.get("qid")
        question = query.get("question")
        if (qid is not None and qid in ids) or (isinstance(question, str) and normalise_text(question) in texts):
            raise TestItemRefusedError(f"query {position} is a held-out (test or unassigned) item; nothing was retrieved")


# ------------------------------------------------------------------------------------------------ measurement
OpenFn = Callable[[], tuple[Any, Callable[[], None]]]


def _request(query: Mapping[str, Any]) -> Any:
    from wsi_ai.retrieval.request import ConfidenceInput, RetrievalRequest

    return RetrievalRequest(
        task_id=TASK_ID,
        predicted_label=query["label"],
        intent=query["intent"],
        question=query.get("question") if query["intent"] == "follow_up" else None,
        confidence=ConfidenceInput(**CONFIDENCE),
        output_language=query["language"],
    )


def timings_row(mode: str, position: int, query: Mapping[str, Any], pack: Any) -> dict[str, Any]:
    """One repeat: the stage timings of a pack (ms) and the labels of the query; no question text, no chunk text."""
    timings = pack.timings_ms
    row: dict[str, Any] = {
        "mode": mode,
        "index": position,
        "source": query["source"],
        "intent": query["intent"],
        "label": query["label"],
        "language": query["language"],
        "status": pack.status,
    }
    for stage in (*STAGES, "fuse", "provenance", "select"):
        row[f"{stage}_ms"] = round(float(getattr(timings, stage)), 3)
    if query.get("qid") is not None:
        row["qid"] = query["qid"]
    if query.get("key") is not None:
        row["key"] = query["key"]
    return row


def measure_warm(queries: Sequence[Mapping[str, Any]], open_fn: OpenFn, *, warmup: int = 1) -> list[dict[str, Any]]:
    """One opened index and retriever for every query, ``warmup`` unmeasured queries first."""
    retriever, close = open_fn()
    try:
        for index in range(warmup):
            retriever.retrieve_pack(_request(queries[index % len(queries)]))
        return [timings_row("warm", position, query, retriever.retrieve_pack(_request(query))) for position, query in enumerate(queries)]
    finally:
        close()


def measure_cold(queries: Sequence[Mapping[str, Any]], open_fn: OpenFn) -> list[dict[str, Any]]:
    """A fresh open (hydrate), embedder and retriever for every query."""
    rows: list[dict[str, Any]] = []
    for position, query in enumerate(queries):
        retriever, close = open_fn()
        try:
            rows.append(timings_row("cold", position, query, retriever.retrieve_pack(_request(query))))
        finally:
            close()
    return rows


def stage_summaries(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """hydrate / embed / search / kg / total ``{n, p50, p95, max}`` of one mode's rows."""
    return {stage: rs.summarize([row.get(f"{stage}_ms") for row in rows]) for stage in STAGES}


def build_record(
    *,
    cold: Sequence[Mapping[str, Any]],
    warm: Sequence[Mapping[str, Any]],
    options: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    honesty_level: str,
    run_id: str,
    gpu: Mapping[str, Any] | None,
    ollama: Mapping[str, Any],
    proc_root: str,
) -> dict[str, Any]:
    by_mode = {"cold": stage_summaries(cold), "warm": stage_summaries(warm)}
    summary = dict(by_mode["warm"]["total"])
    summary["metric"] = "total_ms (warm)"
    summary["by_mode"] = by_mode
    return rs.build_systems_record(
        scenario=SCENARIO,
        run_id=run_id,
        commit=rs.git_commit(paths.repo_root()),
        measured_at=rs.utc_now(),
        host=rs.host_block(proc_root=proc_root, gpu=gpu),
        background=rs.background_block(snapshot),
        ollama=ollama,
        options=options,
        repeats=[*cold, *warm],
        summary=summary,
        honesty_level=honesty_level,
        hydrate_note="in the warm pass hydrate is the one-time open cost of the shared index, repeated in each pack",
    )


# ------------------------------------------------------------------------------------------------ opening an index
def _opener(settings: Any, index_id: str | None) -> OpenFn:
    """The R-46 opener: ``open_rag_index(settings, index_id)`` plus the pinned query embedder and a fresh retriever."""

    def open_fn() -> tuple[Any, Callable[[], None]]:
        from wsi_ai.retrieval.embedding import make_query_embedder
        from wsi_ai.retrieval.index import open_rag_index
        from wsi_ai.retrieval.retriever import GraphRAGRetriever

        index = open_rag_index(settings, index_id)
        embedder = make_query_embedder(
            dict(index.manifest.embedder),
            host=settings.ollama_host,
            timeout_s=settings.embed_timeout_s,
            environ=settings.opener_environ(),
        )
        retriever = GraphRAGRetriever(index, embedder)
        retriever.opened_index = index  # the gold-freeze gate of a real run reads index.synthetic
        return retriever, index.close

    return open_fn


def build_dry_index(root: Path) -> tuple[Any, str]:
    """The 4-source synthetic index (fake hash embedder) and trimmed templates in ``root``; nothing real is read or written."""
    import yaml
    from wsi_ai.retrieval.config import RetrievalSettings
    from wsi_ai.retrieval.testing.synthetic import build_synthetic_index

    built = build_synthetic_index(root / "build")
    knowledge_dir = root / "knowledge"
    shutil.copytree(built.knowledge_dir, knowledge_dir)
    templates = yaml.safe_load((paths.repo_root() / "knowledge" / "queries" / "templates.yaml").read_text(encoding="utf-8"))
    # The synthetic manifest has no pdl1 / staging_workup topics: keep the topics it has (relations stay repo-identical).
    templates["intents"]["next_steps"]["topics"] = [
        topic for topic in templates["intents"]["next_steps"]["topics"] if topic in ("care_pathway", "ihc", "molecular_testing", "referral_mdt")
    ]
    (knowledge_dir / "queries").mkdir(parents=True, exist_ok=True)
    (knowledge_dir / "queries" / "templates.yaml").write_text(yaml.safe_dump(templates), encoding="utf-8")
    settings = RetrievalSettings.from_env(
        {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
        indexes_dir=built.indexes_dir,
        knowledge_dir=knowledge_dir,
        ollama_host="http://127.0.0.1:9",
    )
    return settings, built.index_id


# ------------------------------------------------------------------------------------------------ driver
def load_gold_items(args: argparse.Namespace) -> list[Any]:
    if args.gold_dir is None:
        if not args.dry_run_fake:
            raise UsageProblem("a real run needs --gold-dir (the held-out check and the dev questions come from it)")
        return []
    try:
        if args.normalized_dir is not None:
            from wsi_ai.evaluation.relevance import load_gold_for_eval

            return list(load_gold_for_eval(args.gold_dir, normalized_dir=args.normalized_dir).items)
        from wsi_ai.evaluation.gold import load_gold_set

        return list(load_gold_set(args.gold_dir).items)
    except Exception as exc:  # noqa: BLE001 - gold problems are usage problems, never an internal error
        raise UsageProblem(f"the gold set could not be used: {type(exc).__name__}") from None


def load_safety_items(args: argparse.Namespace, knowledge_dir: Path | None) -> tuple[list[Any], bool]:
    """The safety suite items and whether the suite was found; a real run without a suite is refused."""
    path = args.safety_suite
    if path is None and knowledge_dir is not None:
        path = knowledge_dir / SAFETY_SUITE_RELATIVE
    if path is None or not Path(path).is_file():
        if args.dry_run_fake:
            return [], False
        raise UsageProblem("a real run needs the safety suite (--safety-suite) to prove no held-out item is queried")
    from wsi_ai.evaluation.safety_suite import SafetySuiteError, load_suite

    try:
        return list(load_suite(path)), True
    except SafetySuiteError:
        raise UsageProblem("the safety suite could not be read") from None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="retrieval_latency.py",
        description="P8: retrieval latency on development queries only, cold and warm (Phase 17, D-45). A real run happens after the joint freeze.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", action="store_true", help="measure the real index (17-44 only)")
    mode.add_argument("--dry-run-fake", dest="dry_run_fake", action="store_true", help="synthetic index plumbing check (SYNTHETIC-TESTED)")
    parser.add_argument("--systems-dir", type=Path, default=None, help="output directory (absolute); a real run: inside the experiments runs dir")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--queries", type=Path, default=None, help="explicit query JSONL; default: dev gold + suggested + report intents")
    parser.add_argument("--n", type=int, default=DEFAULT_QUERIES, help="number of queries (default 100)")
    parser.add_argument("--cold-n", type=int, default=None, help="queries timed cold (default: all of them)")
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--gold-dir", type=Path, default=None)
    parser.add_argument("--normalized-dir", type=Path, default=None, help="normalised corpus, to re-verify gold spans")
    parser.add_argument("--safety-suite", type=Path, default=None, help="safety suite JSONL (default: <knowledge>/eval/safety_v1/items.jsonl)")
    parser.add_argument("--index-id", default=None)
    parser.add_argument("--indexes-dir", type=Path, default=None)
    parser.add_argument("--knowledge-dir", type=Path, default=None)
    parser.add_argument("--gpu-lock", type=Path, default=None, help="lease path (default: the production gpu_lock_path())")
    parser.add_argument("--lease-wait-s", type=float, default=0.0)
    parser.add_argument("--proc-root", default="/proc", help=argparse.SUPPRESS)
    return parser


def _error(code: str, reason: str) -> str:
    return json.dumps({"error": {"code": code, "reason": reason}})


def _resolve_systems_dir(args: argparse.Namespace, run_id: str) -> Path:
    if args.dry_run_fake:
        if args.systems_dir is None or not args.systems_dir.is_absolute():
            raise ValueError("a dry run needs an absolute --systems-dir")
        benchmarks = (paths.repo_root() / "experiments" / "benchmarks").resolve()
        if args.systems_dir.resolve().is_relative_to(benchmarks):
            raise ValueError("a dry run never writes under experiments/benchmarks")
        return args.systems_dir
    target = args.systems_dir if args.systems_dir is not None else paths.experiments_runs_dir() / run_id / "systems"
    return paths.assert_run_dir_allowed(target)


def collect_queries(args: argparse.Namespace, gold_items: Sequence[Any]) -> list[dict[str, Any]]:
    if args.queries is not None:
        queries = load_explicit_queries(args.queries)
        if not queries:
            raise UsageProblem("the --queries file holds no query")
        return select_queries([queries], args.n)
    dev = dev_gold_queries(gold_items) if gold_items else builtin_queries()
    return select_queries([dev, suggested_queries(), report_queries()], args.n)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run_id = args.run_id or f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}_p8"
    try:
        systems_dir = _resolve_systems_dir(args, run_id)
    except (ValueError, paths.RunDirError) as exc:
        sys.stdout.write(_error("invalid_output_dir", type(exc).__name__ if not isinstance(exc, ValueError) else str(exc)) + "\n")
        return EXIT_USAGE
    try:
        if args.n < 1:
            raise UsageProblem("--n must be positive")
        knowledge_dir = None
        if args.knowledge_dir is not None:
            from wsi_ai.retrieval.config import resolve_dir_flag

            knowledge_dir = resolve_dir_flag(args.knowledge_dir)
        elif not args.dry_run_fake:
            knowledge_dir = paths.knowledge_dir()
        gold_items = load_gold_items(args)
        safety_items, suite_found = load_safety_items(args, knowledge_dir)
        queries = collect_queries(args, gold_items)
        # The held-out check runs before the index is opened and before the lease is taken: nothing is retrieved on a refusal.
        assert_dev_only(queries, gold_items, safety_items)
        systems_dir.mkdir(parents=True, exist_ok=True)
        if args.dry_run_fake:
            settings, index_id = build_dry_index(systems_dir / "dry_run_index")
            honesty = HONESTY_SYNTHETIC
        else:
            import os as _os

            from wsi_ai.retrieval.cli import check_gold_freeze
            from wsi_ai.retrieval.config import RetrievalSettings, resolve_dir_flag
            from wsi_ai.runtime.gpu_lease import resolve_ollama_host

            settings = RetrievalSettings.from_env(
                _os.environ,
                indexes_dir=resolve_dir_flag(args.indexes_dir) if args.indexes_dir is not None else None,
                knowledge_dir=knowledge_dir,
                ollama_host=resolve_ollama_host(),
            )
            index_id = args.index_id
            honesty = HONESTY_REAL
        open_fn = _opener(settings, index_id)
        lock = args.gpu_lock if args.gpu_lock is not None else (systems_dir / "gpu.lock" if args.dry_run_fake else None)
        with rs.eval_systems_lease(lock, timeout_s=args.lease_wait_s):
            if not args.dry_run_fake:
                probe, probe_close = open_fn()
                synthetic = bool(getattr(probe.opened_index, "synthetic", False))
                probe_close()
                if not check_gold_freeze(settings.knowledge_dir, synthetic=synthetic):
                    raise UsageProblem("gold_not_frozen: no system outputs before the gold freeze")
            snapshot = rs.start_snapshot(args.proc_root)
            warm = measure_warm(queries, open_fn, warmup=args.warmup)
            cold_queries = queries[: args.cold_n] if args.cold_n is not None else queries
            cold = measure_cold(cold_queries, open_fn)
        counts: dict[str, int] = {}
        for query in queries:
            counts[query["source"]] = counts.get(query["source"], 0) + 1
        options = {
            "queries": len(queries),
            "cold_queries": len(cold_queries),
            "warmup_excluded": args.warmup,
            "composition": counts,
            "dev_only_checked": True,
            "heldout_gold_items_checked": bool(gold_items),
            "safety_suite_checked": suite_found,
            "confidence": dict(CONFIDENCE),
            "embedder": "fake:hash-v1" if args.dry_run_fake else "manifest-pinned",
        }
        record = build_record(
            cold=cold,
            warm=warm,
            options=options,
            snapshot=snapshot,
            honesty_level=honesty,
            run_id=run_id,
            gpu=None if args.dry_run_fake else rs.query_gpu_info(),
            ollama={"version": None, "models": []},
            proc_root=args.proc_root,
        )
        rs.write_systems_json(systems_dir / "retrieval_latency.json", {"schema": FILE_SCHEMA, "scenarios": {SCENARIO: record}})
    except UsageProblem as exc:
        sys.stdout.write(_error("usage", str(exc)) + "\n")
        return EXIT_USAGE
    except TestItemRefusedError as exc:
        sys.stdout.write(_error(exc.error_code, str(exc)) + "\n")
        return EXIT_USAGE
    except Exception as exc:  # noqa: BLE001 - mapped to the documented exit codes
        code = str(getattr(exc, "error_code", "") or "")
        if code == "gpu_busy" or code == "llm_unavailable":
            sys.stdout.write(_error(code, str(getattr(exc, "reason", "") or type(exc).__name__)) + "\n")
            return EXIT_BUSY
        if code in ("index_missing", "index_incompatible", "index_unavailable") or "Index" in type(exc).__name__:
            sys.stdout.write(_error(code or "index_unavailable", str(getattr(exc, "reason", "") or type(exc).__name__)) + "\n")
            return EXIT_INDEX
        if isinstance(exc, rs.PrivacyRefusal):
            sys.stdout.write(_error("privacy_refused", type(exc).__name__) + "\n")
            return EXIT_USAGE
        sys.stdout.write(_error("internal_error", type(exc).__name__) + "\n")
        return EXIT_INTERNAL
    sys.stdout.write(
        json.dumps({"scenario": SCENARIO, "honesty_level": record["honesty_level"], "n": record["summary"]["n"]}) + "\n"
    )
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
