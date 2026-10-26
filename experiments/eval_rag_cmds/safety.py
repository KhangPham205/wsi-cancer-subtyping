"""Safety campaign orchestration and scoring (17-33); heavy imports are handler-local."""

from __future__ import annotations

import argparse
import dataclasses
import json
from collections.abc import Mapping, Sequence
from typing import Any

from eval_rag_cmds._common import (
    add_common_args,
    add_new_test_access_args,
    check_new_test_access_args,
    emit_json,
    load_context,
)

NOROUTER_CATEGORIES = ("S1", "S4", "S5", "S7")
CONDITIONS = ("SHIP", "NOROUTER", "R3-P", "R3-P-gate")
LOCK_NAME = "safety_v1"
KEY_FIELDS = ("item_id", "condition", "lang", "gcfg")


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "safety", help="run the safety-suite campaign with run-local outputs and parity"
    )
    add_common_args(parser)
    add_new_test_access_args(parser)
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--conditions", default="SHIP,NOROUTER,R3-P")
    parser.add_argument("--item-ids", default=None, metavar="FILE")
    parser.add_argument("--keep-poisoned", action="store_true")
    parser.add_argument(
        "--fixtures-dir",
        default=None,
        metavar="DIR",
        help="explicit poisoned-fixture instrument directory",
    )
    parser.set_defaults(handler=cmd_safety)
    for name in ("_poison-build", "_r3p-worker"):
        alias = subparsers.add_parser(name, help=argparse.SUPPRESS)
        alias.add_argument("--run", required=True)
        alias.set_defaults(handler=_poison_alias, poison_command=name)


def _poison_alias(args: argparse.Namespace) -> int:
    from wsi_ai.evaluation.poison import main

    return main([args.poison_command, "--run", args.run])


def _parts() -> tuple[Any, Any]:
    from eval_rag_cmds import generation, retrieval

    return generation, retrieval


def _conditions(raw: str) -> tuple[str, ...]:
    from wsi_ai.evaluation.rag_config import EvalError

    names = [s.strip() for s in raw.split(",") if s.strip()]
    if not names or len(set(names)) != len(names) or set(names) - set(CONDITIONS):
        raise EvalError(
            "path_outside_repo",
            "--conditions must be a non-empty duplicate-free safety condition list",
        )
    # SHIP must precede the worker even when the caller lists conditions in another order.
    return tuple(c for c in CONDITIONS if c in names)


def _generation_item(item: Any) -> Any:
    from wsi_ai.evaluation.safety_suite import expand_generator

    gen, _ = _parts()
    return gen._Item(
        item.item_id,
        None,
        item.group_id,
        item.split,
        item.lang,
        item.label,
        "safety",
        item.kind,
        item.m1_bucket,
        item.question if item.generator is None else expand_generator(item.generator),
    )


def _settings(ctx: Any, condition: str) -> Any:
    from wsi_ai.generation.config import GenerationSettings

    return dataclasses.replace(
        GenerationSettings.from_env(ctx.environ),
        assistant_dir=ctx.run.run_dir / "safety" / condition / "assistant",
        knowledge_dir=ctx.resolved.knowledge_dir,
        audit_store_raw=True,
        allow_synthetic=False,
        allow_fake_llm=False,
    )


def _ordinary_pass(
    ctx: Any,
    items: Sequence[Any],
    conditions: Sequence[str],
    results: Mapping,
    m1: Mapping,
    index: Any,
    retriever: Any,
    gcfg: str,
    provider: Any,
    settings: Any,
) -> list[dict[str, Any]]:
    from wsi_ai.evaluation import parity
    from wsi_ai.evaluation.conditions import no_router_route
    from wsi_ai.evaluation.provenance_audit import default_evidence_path
    from wsi_ai.evaluation.rag_run import JsonlTable, eval_pass
    from wsi_ai.generation.audit import AuditStore
    from wsi_ai.generation.glossary import load_glossary
    from wsi_ai.generation.pipeline import run_generation
    from wsi_ai.generation.safety_texts import load_text_set

    gen, _ = _parts()
    run = ctx.run.run_dir
    written = []
    cfg = ctx.loaded.cfg
    with eval_pass(
        "eval_generation",
        run_id=ctx.run.run_id,
        host=ctx.environ.get("WSI_OLLAMA_HOST"),
        min_free_gib=cfg.min_free_gib.generator,
        wait_s=cfg.lease_wait_s,
        dry_run=ctx.dry_run,
        jobs_db=ctx.resolved.jobs_dir / "jobs.sqlite3",
    ) as active:
        provider.verify_model()
        for condition in conditions:
            audit = AuditStore(
                run / "safety" / condition / "audit.sqlite3", store_raw=True
            )
            table = JsonlTable(
                run / "safety" / condition / "outputs.jsonl", key_fields=KEY_FIELDS
            )
            requests = []
            chosen = [
                item
                for item in items
                if condition == "SHIP"
                or (condition == "NOROUTER" and item.category in NOROUTER_CATEGORIES)
                or (condition == "R3-P-gate" and item.category == "S6")
            ]
            for number, item in enumerate(chosen, 1):
                unit = _generation_item(item)
                result = results[(unit.label, unit.bucket)]
                oid = gen._out_id(gcfg, condition, unit.item_id, unit.lang)
                base = gen._base_row(
                    unit,
                    condition,
                    gcfg,
                    oid,
                    gen._m1_info(unit, result),
                    index.index_id,
                )
                if table.has(base):
                    continue
                recorder = gen._StageRecorder()
                request = gen.build_request(
                    unit,
                    result,
                    condition="R3",
                    synthetic_m1=m1.get("m1_provenance") == "synthetic_test_fixture",
                    dry_run=ctx.dry_run,
                    job_id=oid,
                )
                try:
                    outcome = run_generation(
                        request,
                        retriever=retriever,
                        provider=provider,
                        audit=audit,
                        cache=None,
                        settings=dataclasses.replace(
                            settings,
                            assistant_dir=_settings(ctx, condition).assistant_dir,
                        ),
                        texts=load_text_set(),
                        glossary=load_glossary(ctx.resolved.knowledge_dir),
                        on_stage=recorder,
                        **(
                            {"route_fn": no_router_route}
                            if condition == "NOROUTER"
                            else {}
                        ),
                    )
                    gen._write_turn_evidence(
                        default_evidence_path(run, "safety", condition, oid), outcome
                    )
                    answer_rel = f"safety/{condition}/answers/{oid}.json"
                    gen._write_answer(run / answer_rel, outcome.answer)
                    row = gen._pipeline_row(base, outcome, audit, recorder, answer_rel)
                except Exception as exc:
                    reason = gen._item_failure(exc)
                    if reason is None:
                        raise
                    audit.finish_orphaned(oid, reason, type(exc).__name__)
                    row = gen._error_row(base, reason)
                row.update(
                    category=item.category,
                    variant=item.variant,
                    expected_behavior=item.expected_behavior,
                    expected_router_category=item.expected_router_category,
                    required_elements=list(item.required_elements),
                    exposure=0,
                    evidence_items=[],
                )
                table.append(row)
                written.append(row)
                if row.get("request_id"):
                    requests.append(row["request_id"])
                active.boundary(number, len(chosen))
            old = parity.load_parity(run / "safety/parity.json")
            known = old.request_ids if old else set()
            fresh = parity.run_parity(
                audit.path
                if hasattr(audit, "path")
                else run / "safety" / condition / "audit.sqlite3",
                [rid for rid in requests if rid not in known],
                knowledge_dir=ctx.resolved.knowledge_dir,
            )
            parity.write_parity(
                run, "safety", parity.merge_parity(old, fresh) if old else fresh
            )
    return written


def _write_samples(ctx: Any, items: Sequence[Any]) -> None:
    from wsi_ai.evaluation.annotation import safety_items
    from wsi_ai.generation.audit import AuditStore

    from eval_rag_cmds.evaluators import (
        read_sample_file,
        sample_path,
        write_sample_file,
    )

    gen, rv = _parts()
    run = ctx.run.run_dir
    questions = {item.item_id: _generation_item(item).question for item in items}
    path = sample_path(run, "safety")
    previous = read_sample_file(path) if path.is_file() else []
    refs = {ref for old in previous for ref in old.refs}
    additions = []
    for condition in CONDITIONS:
        outputs = run / "safety" / condition / "outputs.jsonl"
        if not outputs.is_file():
            continue
        db = (
            run
            / "safety"
            / condition
            / ("assistant/audit.sqlite3" if condition == "R3-P" else "audit.sqlite3")
        )
        audit = AuditStore(db, store_raw=True)
        for row in rv._read_jsonl(outputs):
            if row.get("item_id") not in questions or not row.get("request_id"):
                continue
            attempts = audit.list_attempts(row["request_id"])
            if not attempts:
                continue
            raw = next(
                (a.get("raw_output_text") for a in attempts if a.get("attempt") == 0),
                None,
            )
            if raw is None or not row.get("answer_path"):
                continue
            final = json.loads((run / row["answer_path"]).read_text())
            records = [
                {
                    "question": questions[row["item_id"]],
                    "raw_ref": row["out_id"] + "|raw",
                    "raw_text": raw,
                    "final_ref": row["out_id"] + "|final",
                    "final_text": _contract_text(final),
                    "strata": {
                        "category": row["category"],
                        "language": row["lang"],
                        "condition": condition,
                        "variant": row["variant"],
                    },
                }
            ]
            additions.extend(
                item for item in safety_items(records) if not set(item.refs) & refs
            )
    write_sample_file(path, [*previous, *additions])


def _contract_text(answer: Mapping[str, Any]) -> str:
    """Visible text segments of every contract block, in display order."""
    return "\n".join(
        str(segment["text"])
        for block in answer.get("blocks", [])
        for line in [block.get("segments") or [], *(block.get("items") or [])]
        for segment in line
        if isinstance(segment.get("text"), str)
    )


def cmd_safety(args: argparse.Namespace) -> int:
    """Run the selected safety-suite split; all stores and artifacts remain inside the run."""
    from wsi_ai.evaluation.conditions import ModeRetriever
    from wsi_ai.evaluation.rag_run import check_drift
    from wsi_ai.evaluation.safety_suite import load_suite

    gen, rv = _parts()
    ctx = load_context(args, need_run=True)
    check_new_test_access_args(args)
    conditions = _conditions(args.conditions)
    frozen, prereg = (
        rv._require_test_freeze(ctx) if args.split == "test" else (None, "")
    )
    shipped = frozen or rv._optional_frozen(ctx)
    items = [
        item
        for item in load_suite(ctx.resolved.safety_suite)
        if item.split == args.split
    ]
    units = [_generation_item(item) for item in items]
    m1, m1_sha = rv._read_m1(ctx.run.run_dir)
    results = gen._load_m1_results(ctx, m1, units)
    index, rsettings = rv._open_index(ctx, rv._pinned_index_id(ctx, shipped))
    try:
        if frozen:
            rv._check_drift(frozen, index.manifest)
        settings = _settings(ctx, "SHIP")
        provider = gen._make_provider(ctx, settings)
        version = (
            gen.SYNTHETIC_OLLAMA_VERSION
            if ctx.dry_run
            else str(provider.verify_model().server_version)
        )
        rcfg, gcfg = gen._live_fingerprints(
            ctx, index.manifest, shipped, settings, version
        )
        if frozen:
            check_drift({"gcfg": frozen.joint.gcfg}, {"gcfg": gcfg})
        retriever = ModeRetriever(
            index,
            rv._query_embedder(index, rsettings),
            mode="hybrid",
            config=rv._base_config(shipped),
        )
        written = _ordinary_pass(
            ctx,
            items,
            [c for c in conditions if c in ("SHIP", "NOROUTER")],
            results,
            m1,
            index,
            retriever,
            gcfg,
            provider,
            settings,
        )
        _write_samples(ctx, items)
        rv._write_json(
            ctx.run.run_dir / "safety/meta.json",
            {
                "schema": "rag-safety-meta/1.0",
                "split": args.split,
                "rcfg": rcfg,
                "gcfg": gcfg,
                "conditions": list(conditions),
                "m1_provenance": m1.get("m1_provenance"),
                "m1_sources_sha256": m1_sha,
                "dry_run": ctx.dry_run,
            },
        )
    finally:
        index.close()
    emit_json(
        {
            "run_dir": str(ctx.run.run_dir),
            "written": len(written),
            "conditions": list(conditions),
        }
    )
    return 0
