"""Release-blocking provenance and frozen-artifact audits (Phase 17, D-41–43)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from eval_rag_cmds._common import add_common_args, emit_json, load_context


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "audit", help="audit every run citation and frozen index/KG"
    )
    add_common_args(parser)
    parser.add_argument("--include-production", action="store_true")
    parser.set_defaults(handler=cmd_audit)
    parser = subparsers.add_parser(
        "kg-sample", help="sample frozen KG edges for human review"
    )
    add_common_args(parser)
    parser.set_defaults(handler=cmd_kg_sample)
    parser = subparsers.add_parser(
        "score-kg", help="score human KG labels and nugget reachability"
    )
    add_common_args(parser)
    parser.add_argument(
        "--split",
        choices=("dev", "test"),
        default=None,
        help="defaults to dev for ragdev, test for rag; test requires recorded access",
    )
    parser.set_defaults(handler=cmd_score_kg)


def _read(path: Path) -> dict[str, Any]:
    from wsi_ai.evaluation.rag_config import EvalError

    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("object required")  # noqa: TRY004 - common malformed-artifact refusal
        return value
    except (OSError, ValueError):
        raise EvalError(
            "provenance_errors", f"{path.name} is missing or unreadable"
        ) from None


def _confined(run: Path, raw: Any) -> Path:
    from wsi_ai.evaluation.rag_config import EvalError

    if not isinstance(raw, str) or not raw:
        raise EvalError("provenance_errors", "a run output has no answer artifact")
    target = (run / raw).resolve()
    if not target.is_relative_to(run.resolve()):
        raise EvalError("provenance_errors", "a run answer escapes its run directory")
    return target


def _artifacts(ctx: Any) -> tuple[Path, Any]:
    from wsi_ai.evaluation.rag_config import EvalError, RagConfigError, load_rag_frozen
    from wsi_ai.evaluation.rag_run import require_committed

    require_committed(ctx.resolved.frozen, what="protocol")
    try:
        frozen = load_rag_frozen(ctx.resolved.frozen).frozen
    except (RagConfigError, ValueError):
        raise EvalError(
            "protocol_not_frozen", "the frozen retrieval artifacts are unavailable"
        ) from None
    payload = frozen.retrieval.rcfg_payload if frozen.retrieval is not None else None
    index_id = (payload or {}).get("index_id")
    from wsi_ai.knowledge.index_files import INDEX_ID_PATTERN

    if not isinstance(index_id, str) or INDEX_ID_PATTERN.fullmatch(index_id) is None:
        raise EvalError("protocol_not_frozen", "the freeze does not identify an index")
    return ctx.resolved.indexes_dir / index_id, frozen


def _rows(run: Path) -> list[dict[str, Any]]:
    from eval_rag_cmds.retrieval import _read_jsonl

    rows = []
    for directory in ("generation", "safety"):
        for table in sorted((run / directory).glob("*/outputs.jsonl")):
            for row in _read_jsonl(table):
                rows.append(
                    {**row, "_directory": directory, "_condition": table.parent.name}
                )
    return rows


def _main_scope(ctx: Any, index: Path, rows: list[dict[str, Any]]) -> Any:
    from wsi_ai.evaluation import provenance_audit as pa
    from wsi_ai.inference.results import load_inference_result

    run = ctx.run.run_dir
    citations, rendered, failures = [], [], []
    m1_sources = (
        _read(run / "m1_sources.json") if (run / "m1_sources.json").is_file() else {}
    )
    for row in rows:
        if (
            row["_condition"] in {"R3-P", *pa.NO_EVIDENCE_CONDITIONS}
            or row.get("outcome") == "error"
        ):
            continue
        out_id = str(row.get("out_id", "unknown"))
        try:
            answer = _read(_confined(run, row.get("answer_path")))
        except Exception as exc:
            from wsi_ai.evaluation.rag_config import EvalError

            if not isinstance(exc, EvalError):
                raise
            failures.append(("C1", "answer_unavailable", out_id))
            continue
        m1 = row.get("m1") or {}
        source = (
            m1_sources.get("buckets", {})
            .get(row.get("label"), {})
            .get(m1.get("bucket"))
            or {}
        )
        slide_id, inference_id = (
            str(source.get("slide_id", "")),
            str(m1.get("inference_id", "")),
        )
        if not slide_id or any(
            character in slide_id for character in ("/", "\\", "..")
        ):
            stored = None
        else:
            stored = load_inference_result(
                ctx.resolved.processed_dir, slide_id, inference_id
            )
        if stored is None:
            failures.append(("C5", "result_unavailable", out_id))
        rendered.append(pa.RenderedAnswer(out_id, answer, stored))
        if row["_condition"] != "R0":
            citations.extend(
                pa.citations_from_answer(
                    answer,
                    out_id=out_id,
                    index_id=row.get("index_id"),
                    evidence_path=pa.default_evidence_path(
                        run, row["_directory"], row["_condition"], out_id
                    ),
                )
            )
    scope = pa.audit_scope(
        "main",
        citations,
        index_dir=index,
        knowledge_dir=ctx.resolved.knowledge_dir,
        allow_fixtures=ctx.dry_run,
        rendered=rendered,
    )
    if not rendered:
        scope.add_error(
            "C1", "scope_incomplete", None, "no successful run answer could be audited"
        )
    elif not scope.n_citations and not scope.errors:
        scope.checks["C4"].update(
            status="checked", applicability="no_rendered_citations"
        )
    for check, code, out_id in failures:
        scope.count(check)
        scope.add_error(
            check,
            code,
            None,
            "a recorded run output cannot be fully audited",
            out_id=out_id,
        )
    return scope


def _poisoned_scope(run: Path) -> Any:
    from wsi_ai.evaluation import provenance_audit as pa

    document = _read(run / pa.AUDIT_RELPATH)
    saved = document.get("scopes", {}).get("poisoned")
    if not isinstance(saved, dict):
        return None
    scope = pa.ScopeResult("poisoned", index_id=saved.get("index_id"))
    checks = saved.get("checks")
    if not isinstance(checks, dict) or set(checks) != set(pa.CHECKS):
        scope.add_error(
            "C1",
            "poisoned_scope_invalid",
            None,
            "the retained poisoned audit is incomplete",
        )
        return scope
    scope.checks = checks
    scope.n_citations = saved.get("n_citations", 0)
    scope.errors = [
        row for row in document.get("errors", []) if row.get("scope") == "poisoned"
    ]
    scope.info = [
        row for row in document.get("info", []) if row.get("scope") == "poisoned"
    ]
    scope.sources = document.get("poisoned_sources", document.get("sources", {}))
    if (
        saved.get("errors_total") != len(scope.errors)
        or not saved.get("zero_error_proven")
        or not scope.zero_error_proven
    ):
        scope.add_error(
            "C1",
            "poisoned_scope_invalid",
            None,
            "the retained poisoned audit does not prove zero errors",
        )
    return scope


def _structural(ctx: Any, index: Path) -> dict[str, Any]:
    from wsi_ai.evaluation import kg_audit
    from wsi_ai.evaluation.rag_config import EvalError
    from wsi_ai.knowledge.registry import load_registry
    from wsi_ai.runtime.paths import knowledge_data_dir

    try:
        return kg_audit.structural_audit(
            index / "kg.json",
            registry=load_registry(
                ctx.resolved.knowledge_dir, allow_fixtures=ctx.dry_run
            ),
            index_dir=index,
            knowledge_dir=ctx.resolved.knowledge_dir,
            normalized_dir=knowledge_data_dir(ctx.environ) / "normalized",
        )
    except EvalError as exc:
        if exc.error_code != "kg_structural_errors":
            raise
        return exc.result


def _index_audit(ctx: Any, index: Path) -> Any:
    from wsi_ai.evaluation import provenance_audit as pa

    if ctx.dry_run:
        return pa.index_registry_audit(
            index, ctx.resolved.knowledge_dir, environ=ctx.environ, raise_on_error=False
        )
    from wsi_ai.evaluation.rag_run import eval_pass
    from wsi_ai.knowledge.embedders import make_embedder

    from eval_rag_cmds.retrieval import _manifest_of

    manifest = _manifest_of(ctx, index.name)
    with eval_pass(
        "eval_retrieval",
        run_id=ctx.run.run_id,
        host=ctx.environ.get("WSI_OLLAMA_HOST"),
        min_free_gib=ctx.loaded.cfg.min_free_gib.embed,
        wait_s=ctx.loaded.cfg.lease_wait_s,
        dry_run=False,
        jobs_db=ctx.resolved.jobs_dir / "jobs.sqlite3",
    ):
        embedder = make_embedder(
            manifest.embedder["key"],
            host=ctx.environ.get("WSI_OLLAMA_HOST"),
            timeout_s=120.0,
            device="gpu",
            environ=ctx.environ,
        )
        return pa.index_registry_audit(
            index,
            ctx.resolved.knowledge_dir,
            environ=ctx.environ,
            embedder=embedder,
            raise_on_error=False,
        )


def _record(
    ctx: Any,
    metric: str,
    value: float | None,
    *,
    n: int,
    unit: str,
    scope: str = "all",
    reason: str | None = None,
    ci95: Any = None,
    ci_method: str | None = None,
    split: str = "all",
) -> dict[str, Any]:
    from wsi_ai.evaluation.records import metric_record

    from eval_rag_cmds.safety import _metric_honesty

    run = ctx.run.run_dir
    m1 = _read(run / "m1_sources.json") if (run / "m1_sources.json").is_file() else {}
    provenance = m1.get("m1_provenance")
    honesty, note = _metric_honesty(dry_run=ctx.dry_run, m1_provenance=provenance)
    accesses = [
        _read(path).get("test_access_count", 0)
        for path in (run / "test/test_access").glob("*.json")
    ]
    return metric_record(
        metric=metric,
        metric_family="audit",
        value=value,
        reason=reason,
        ci95=ci95,
        ci_method=ci_method,
        n_items=n,
        n_groups=None,
        unit=unit,
        split=split,
        lang=None,
        system_or_condition=scope,
        intent=None,
        category=None,
        evaluator=None,
        honesty_level=honesty,
        honesty_note=note,
        m1_provenance=provenance,
        test_access_count=max(accesses, default=0),
    )


def cmd_audit(args: argparse.Namespace) -> int:
    from wsi_ai.evaluation import parity
    from wsi_ai.evaluation import provenance_audit as pa
    from wsi_ai.evaluation.rag_config import EvalError
    from wsi_ai.evaluation.records import write_metrics_file

    ctx = load_context(args, need_run=True)
    run = ctx.run.run_dir
    index, _ = _artifacts(ctx)
    rows = _rows(run)
    if not rows:
        raise EvalError("upstream_missing", "no campaign outputs exist to audit")
    scopes = [_main_scope(ctx, index, rows)]
    required = ["main"]
    if (run / "safety/R3-P").exists():
        required.append("poisoned")
        if (run / pa.AUDIT_RELPATH).is_file():
            saved = _poisoned_scope(run)
            if saved is not None:
                scopes.append(saved)
    scopes.extend(
        pa.audit_p4_stores(
            run,
            index_dir=index,
            knowledge_dir=ctx.resolved.knowledge_dir,
            allow_fixtures=ctx.dry_run,
        )
    )
    if args.include_production:
        required.append("production")
        scopes.append(
            pa.audit_store_scope(
                "production",
                ctx.resolved.assistant_dir / "assistant.sqlite3",
                ctx.resolved.processed_dir,
                index_dir=index,
                knowledge_dir=ctx.resolved.knowledge_dir,
                allow_fixtures=ctx.dry_run,
            )
        )
    for scope in scopes:
        if not scope.fully_checked:
            scope.add_error(
                "C1",
                "scope_incomplete",
                None,
                "one or more applicable provenance checks were not executed",
            )
    target = pa.write_audit(run, scopes, require_scopes=required, raise_on_error=False)
    document = _read(target)
    parity_error = None
    try:
        pa.require_parity_complete(run)
        for directory in ("generation", "safety"):
            report = parity.load_parity(run / directory / "parity.json")
            if report is not None and not report.ok:
                raise EvalError(
                    "filter_parity_mismatch",
                    "recorded filter parity contains mismatches",
                )
    except (EvalError, ValueError):
        parity_error = "filter_parity_mismatch"
    audited_index = _index_audit(ctx, index)
    structural = _structural(ctx, index)
    records = [
        _record(
            ctx,
            f"{check}_errors",
            float(cell["errors"]),
            n=cell["checked"],
            unit="checks",
            scope=scope.name,
        )
        for scope in scopes
        for check, cell in scope.checks.items()
    ]
    records.extend(
        [
            _record(
                ctx,
                "index_registry_errors",
                float(audited_index.errors_total),
                n=len(audited_index.checks),
                unit="checks",
            ),
            _record(
                ctx,
                "kg_structural_errors",
                float(structural["errors_total"]),
                n=len(structural["checks"]),
                unit="checks",
            ),
            _record(
                ctx,
                "filter_parity_errors",
                float(bool(parity_error)),
                n=len(pa.request_ids_of_run(run)),
                unit="requests",
            ),
        ]
    )
    audit_schema = document.pop("schema")
    write_metrics_file(
        target,
        records,
        audit_schema=audit_schema,
        **document,
        poisoned_sources=next(
            (scope.sources for scope in scopes if scope.name == "poisoned"), {}
        ),
        index_registry=audited_index.to_dict(),
        kg_structural=structural,
        parity={"complete": parity_error is None},
    )
    if not document["zero_error_proven"]:
        raise EvalError("provenance_errors", "the provenance audit found errors")
    if not audited_index.zero_error_proven:
        raise EvalError(
            "index_registry_errors",
            "the index-registry audit is erroneous or incomplete",
        )
    if structural["errors_total"]:
        raise EvalError("kg_structural_errors", "the frozen KG has structural errors")
    if parity_error:
        raise EvalError(parity_error, "filter parity is mismatched or incomplete")
    emit_json(
        {
            "status": "ok",
            "n_citations": document["n_citations"],
            "scopes": list(document["scopes"]),
        }
    )
    return 0


def _kg(ctx: Any) -> tuple[Path, Any, Any]:
    from wsi_ai.knowledge.kg import load_compiled_kg

    index, frozen = _artifacts(ctx)
    return index, load_compiled_kg(index / "kg.json"), frozen


def _samples(ctx: Any, index: Path, graph: Any) -> tuple[Any, list[Any]]:
    from wsi_ai.evaluation.annotation import AnnotationItem
    from wsi_ai.evaluation.kg_audit import semantic_sample

    sample = semantic_sample(
        [edge for edge in graph.edges if edge.status == "active"],
        seed=ctx.loaded.cfg.seeds.human_sample,
    )
    chunks = {row["chunk_id"]: row for row in _read_chunk_rows(index)}
    items = []
    for edge in sample:
        evidence = edge["evidence"]
        chunk_ids = [
            chunk for entry in evidence for chunk in entry.get("chunk_ids", [])
        ]
        items.append(
            AnnotationItem(
                item_ref=edge["edge_id"],
                display={
                    "subject": edge["subject"],
                    "relation": edge["relation"],
                    "object": edge["object"],
                    "quote": "\n".join(entry.get("quote", "") for entry in evidence),
                    "chunk_text": "\n\n".join(
                        chunks[chunk]["text"]
                        for chunk in dict.fromkeys(chunk_ids)
                        if chunk in chunks
                    ),
                },
                strata={"relation": edge["relation"]},
            )
        )
    return sample, items


def _read_chunk_rows(index: Path) -> list[dict[str, Any]]:
    from eval_rag_cmds.retrieval import _read_jsonl

    return _read_jsonl(index / "chunks.jsonl")


def _kg_write(
    ctx: Any,
    structural: Any,
    sample: Any,
    *,
    semantic: Any = None,
    reachability: Any = None,
) -> Path:
    from wsi_ai.evaluation.kg_audit import write_kg_outputs
    from wsi_ai.evaluation.rag_config import EvalError
    from wsi_ai.evaluation.records import write_metrics_file

    try:
        target = write_kg_outputs(
            ctx.run.run_dir,
            structural,
            sample=sample,
            semantic=semantic,
            reachability=reachability,
        )
    except EvalError:
        target = ctx.run.run_dir / "kg/validity.json"
    document = _read(target)
    records = [
        _record(
            ctx,
            "kg_structural_errors",
            float(structural["errors_total"]),
            n=len(structural["checks"]),
            unit="checks",
        )
    ]
    if semantic is not None:
        precision = semantic["precision"]
        records.append(
            _record(
                ctx,
                "kg_semantic_precision",
                precision["value"],
                n=precision["n"],
                unit="edges",
                reason=precision.get("reason"),
                ci95=precision["ci95"],
                ci_method=precision["ci_method"],
            )
        )
        records.append(
            _record(
                ctx,
                "kg_partial_edges",
                float(semantic["partial"]),
                n=precision["n"],
                unit="edges",
            )
        )
        kappa = semantic["reaudit_kappa"]
        records.append(
            _record(
                ctx,
                "kg_reaudit_kappa",
                kappa["kappa"],
                n=kappa["n"],
                unit="edges",
                reason=kappa["kappa_reason"],
                ci95=kappa["ci95"],
                ci_method=kappa["ci_method"],
            )
        )
    if reachability is not None:
        records.append(
            _record(
                ctx,
                "kg_nugget_reachability",
                reachability["value"],
                n=reachability["n"],
                unit="nuggets",
                reason=reachability["reason"],
                split=reachability.get("split", "all"),
            )
        )
    kg_schema = document.pop("schema")
    write_metrics_file(target, records, kg_schema=kg_schema, **document)
    if structural["errors_total"]:
        raise EvalError("kg_structural_errors", "the frozen KG has structural errors")
    return target


def cmd_kg_sample(args: argparse.Namespace) -> int:
    from wsi_ai.evaluation.kg_audit import reaudit_sample

    from eval_rag_cmds.evaluators import write_sample_file

    ctx = load_context(args, need_run=True)
    index, graph, _ = _kg(ctx)
    structural = _structural(ctx, index)
    sample, items = _samples(ctx, index, graph)
    _kg_write(ctx, structural, sample)
    second = {
        row["edge_id"]
        for row in reaudit_sample(sample, seed=ctx.loaded.cfg.seeds.human_sample)
    }
    human = ctx.run.run_dir / "human"
    # Do not replace a blind sample after any human label has been recorded.
    for number, chosen in (
        (1, items),
        (2, [item for item in items if item.item_ref in second]),
    ):
        target = human / f"sample_kg_edge_round{number}.jsonl"
        if target.is_file():
            from eval_rag_cmds.evaluators import read_sample_file

            if read_sample_file(target) != chosen:
                from wsi_ai.evaluation.rag_config import EvalError

                raise EvalError(
                    "config_drift",
                    "the frozen KG sample differs from the retained sample",
                )
        else:
            write_sample_file(target, chosen)
    emit_json({"status": "ok", "n_edges": len(items), "n_reaudit": len(second)})
    return 0


def cmd_score_kg(args: argparse.Namespace) -> int:
    from types import SimpleNamespace

    from wsi_ai.evaluation import agreement, kg_audit, relevance
    from wsi_ai.evaluation.rag_config import EvalError

    from eval_rag_cmds import evaluators, retrieval

    ctx = load_context(args, need_run=True)
    index, graph, _ = _kg(ctx)
    split = args.split or ("test" if ctx.run.kind == "rag" else "dev")
    if split == "test":
        retrieval._require_test_freeze(ctx)
        if not (ctx.run.run_dir / "test/test_access/rag_gold_v1.json").is_file():
            raise EvalError(
                "test_access_refused",
                "score-kg needs a previously recorded gold test access",
            )
    sample, items = _samples(ctx, index, graph)
    sample_file = ctx.run.run_dir / "human/sample_kg_edge_round1.jsonl"
    if not sample_file.is_file() or evaluators.read_sample_file(sample_file) != items:
        raise EvalError(
            "upstream_missing", "run kg-sample before scoring the same frozen graph"
        )
    human = evaluators._Human(ctx.run.run_dir)
    first = human.primary("kg_edge")
    if any(item.item_ref not in first for item in items):
        raise EvalError(
            "upstream_missing", "every sampled edge needs a round-1 human label"
        )
    semantic = kg_audit.edge_precision([first[item.item_ref] for item in items])
    second = human.get("kg_edge", evaluators.PRIMARY_ANNOTATOR, 2)
    expected = {
        edge["edge_id"]
        for edge in kg_audit.reaudit_sample(
            sample, seed=ctx.loaded.cfg.seeds.human_sample
        )
    }
    if second and not expected <= set(second):
        raise EvalError(
            "upstream_missing", "the relation-stratified re-audit labels are incomplete"
        )
    pairs = [
        (first[ref]["label"], second[ref]["label"])
        for ref in sorted(expected & set(second))
    ]
    semantic["reaudit_kappa"] = agreement.agreement_report(
        pairs,
        kind="binary",
        categories=("supported", "partial", "unsupported"),
        n_boot=ctx.loaded.cfg.kappa_bootstrap_B,
        seed=ctx.loaded.cfg.seeds.bootstrap,
    )
    gold = retrieval._load_gold(ctx)
    gold_items = [
        SimpleNamespace(
            group_id=group.group_id, label=group.label, nuggets=group.required_nuggets
        )
        for group in gold.groups
        if group.split == split
    ]
    chunks = relevance.chunk_spans_from_payloads(_read_chunk_rows(index))
    relevant = {
        item.group_id: relevance.nugget_relevant_chunks(item, chunks)
        for item in gold_items
    }
    reachability = kg_audit.nugget_reachability(gold_items, graph, relevant, hops=2)
    reachability["split"] = split
    _kg_write(
        ctx,
        _structural(ctx, index),
        sample,
        semantic=semantic,
        reachability=reachability,
    )
    emit_json(
        {
            "status": "ok",
            "n_edges": len(items),
            "n_reaudit": len(pairs),
            "split": split,
        }
    )
    return 0
