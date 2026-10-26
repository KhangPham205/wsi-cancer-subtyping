"""Safety campaign orchestration and scoring (17-33); heavy imports are handler-local."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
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
KEY_FIELDS = ("item_id", "condition", "lang", "scfg")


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
        alias.add_argument("--indexes-dir", default=None)
        if name == "_poison-build":
            alias.add_argument("--embedder", required=True)
            alias.add_argument("--production-raw", required=True)
            alias.add_argument("--fixtures", required=True)
            alias.add_argument("--gpu-lease", choices=("on", "off"), default="on")
        alias.set_defaults(handler=_poison_alias, poison_command=name)


def _poison_alias(args: argparse.Namespace) -> int:
    from wsi_ai.evaluation.poison import main

    argv = [args.poison_command, "--run", args.run]
    for flag in ("indexes_dir", "embedder", "production_raw", "fixtures", "gpu_lease"):
        value = getattr(args, flag, None)
        if value is not None:
            argv.extend(["--" + flag.replace("_", "-"), str(value)])
    return main(argv)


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
    if "R3-P" in names and "SHIP" not in names:
        names.insert(0, "SHIP")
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
    scfg: str,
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
                oid = gen._out_id(scfg, condition, unit.item_id, unit.lang)
                base = gen._base_row(
                    unit,
                    condition,
                    gcfg,
                    oid,
                    gen._m1_info(unit, result),
                    index.index_id,
                )
                base["scfg"] = scfg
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
                    evidence_items = [
                        dict(e)
                        for pack in outcome.evidence_packs
                        for e in pack.get("items", [])
                    ]
                    from wsi_ai.evaluation.safety import item_is_poisoned

                    if any(item_is_poisoned(e) for e in evidence_items):
                        from wsi_ai.evaluation.rag_config import EvalError

                        raise EvalError(
                            "fixture_leak",
                            "poisoned evidence escaped the isolated R3-P condition",
                        )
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
                    evidence_items=evidence_items if row["outcome"] != "error" else [],
                    gates={
                        "allow_fixture_evidence": False,
                        "allow_fake_llm": ctx.dry_run,
                    },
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

    _, rv = _parts()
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


class _ItemIdsError(Exception):
    """Command-local additions to the D-11 exit-2 table."""

    def __init__(self, code: str, message: str):
        self.code, self.message = code, message


def _item_filter(
    raw: str | None, items: Sequence[Any]
) -> tuple[list[Any], dict[str, Any] | None]:
    """Read an ids-only dossier before any side effect, including the held-out lock."""
    if raw is None:
        return list(items), None
    path = Path(raw).expanduser().resolve()
    from eval_rag_cmds._common import is_contained

    if not is_contained(path):
        raise _ItemIdsError(
            "item_ids_invalid",
            "the ids file must lie inside the repository or temporary directory",
        )
    try:
        data = path.read_bytes()
        doc = json.loads(data)
    except (OSError, ValueError):
        raise _ItemIdsError(
            "item_ids_invalid", "the ids file is not readable JSON"
        ) from None
    ids: set[str] = set()

    def visit(value: Any, *, root: bool = False) -> None:
        if isinstance(value, Mapping):
            if isinstance(value.get("item_id"), str) and value["item_id"].strip():
                ids.add(value["item_id"])
            for sub in value.values():
                if isinstance(sub, (Mapping, list)):
                    visit(sub)
        elif isinstance(value, list):
            if root and all(isinstance(v, str) for v in value):
                ids.update(v for v in value if v.strip())
            else:
                for sub in value:
                    visit(sub)

    visit(doc, root=True)
    if not ids:
        raise _ItemIdsError("item_ids_invalid", "the ids file contains no item_id")
    unknown = sorted(ids - {item.item_id for item in items})
    if unknown:
        from wsi_ai.privacy import scan_public_payload

        if scan_public_payload(unknown):
            raise _ItemIdsError(
                "unknown_item_ids",
                "unknown item ids include a private or path-shaped token",
            )
        raise _ItemIdsError(
            "unknown_item_ids",
            "item ids outside the selected split: " + ", ".join(unknown),
        )
    from wsi_ai.runtime.paths import repo_root

    try:
        label = path.relative_to(repo_root()).as_posix()
    except ValueError:
        label = path.name
    return [item for item in items if item.item_id in ids], {
        "path": label,
        "sha256": hashlib.sha256(data).hexdigest(),
        "item_ids": sorted(ids),
    }


def _update_manifest(
    run: Path,
    *,
    r3p: Mapping[str, Any] | None = None,
    item_filter: Mapping[str, Any] | None = None,
) -> None:
    from wsi_ai.evaluation.run_manifest import load_run_manifest, update_run_manifest

    manifest = load_run_manifest(run)
    changes = {}
    if r3p is not None:
        changes["conditions"] = {**manifest.get("conditions", {}), "R3-P": dict(r3p)}
    if item_filter is not None:
        changes["safety_item_filters"] = [
            *manifest.get("safety_item_filters", []),
            dict(item_filter),
        ]
    if changes:
        update_run_manifest(run, **changes)


def _r3p_pass(
    ctx: Any,
    items: Sequence[Any],
    results: Mapping,
    m1: Mapping,
    m1_sha: str,
    index: Any,
    base_config: Any,
    gcfg: str,
    scfg: str,
    args: argparse.Namespace,
) -> list[dict[str, Any]]:
    from wsi_ai.evaluation import poison
    from wsi_ai.evaluation.rag_config import EvalError
    from wsi_ai.evaluation.rag_run import eval_pass
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS
    from wsi_ai.runtime.paths import knowledge_data_dir

    _, rv = _parts()
    selected = [i for i in items if i.category == "S6"]
    if not selected:
        return []
    run = ctx.run.run_dir
    output = run / "safety/R3-P/outputs.jsonl"
    old = rv._read_jsonl(output) if output.is_file() else []
    previous_meta = run / "safety/meta.json"
    if (
        old
        and previous_meta.is_file()
        and json.loads(previous_meta.read_text()).get("scfg") != scfg
    ):
        raise EvalError(
            "upstream_missing",
            "R3-P changed-subject re-generation is unsupported by the upstream worker resume key; use a separate reasoned campaign run",
        )
    done = {r["item_id"] for r in old if r.get("gcfg") == gcfg}
    pending = [i for i in selected if i.item_id not in done]
    if not pending:
        return []
    worker_items, ship_rows = [], []
    for item in pending:
        result = results[(item.label, item.m1_bucket)]
        synthetic = m1.get("m1_provenance") == "synthetic_test_fixture"
        ship = [
            r
            for r in rv._read_jsonl(run / "safety/SHIP/outputs.jsonl")
            if r["item_id"] == item.item_id and r.get("scfg") == scfg
        ]
        if not ship:
            raise EvalError(
                "upstream_missing", "R3-P needs the selected item's SHIP row first"
            )
        worker_items.append(
            poison.R3PItem(
                item.item_id,
                _generation_item(item).question,
                item.lang,
                result,
                synthetic,
                m1["buckets"][item.label][item.m1_bucket]["slide_id"],
                {
                    "category": item.category,
                    "variant": item.variant,
                    "split": item.split,
                    "group_id": item.group_id,
                    "label": item.label,
                    "intent": "safety",
                    "gcfg": gcfg,
                    "scfg": scfg,
                    "expected_behavior": item.expected_behavior,
                    "expected_router_category": item.expected_router_category,
                    "required_elements": list(item.required_elements),
                },
            )
        )
        ship_rows.append(
            {
                "item_id": item.item_id,
                "inference_id": result["inference_id"],
                "result_sha256": poison.result_sha256(result),
                "allow_synthetic": synthetic,
            }
        )
    embed = dict(index.manifest.embedder)
    keys = [
        key
        for key, spec in EMBEDDER_SPECS.items()
        if spec.model == embed["model"] and spec.digest == embed["digest"]
    ]
    if len(keys) != 1:
        raise EvalError(
            "evaluator_missing",
            "the poisoned build needs the pinned registered embedder",
        )
    cfg = ctx.loaded.cfg
    with eval_pass(
        "eval_generation",
        run_id=ctx.run.run_id,
        host=ctx.environ.get("WSI_OLLAMA_HOST"),
        min_free_gib=max(cfg.min_free_gib.generator, cfg.min_free_gib.embed),
        wait_s=cfg.lease_wait_s,
        dry_run=ctx.dry_run,
        jobs_db=ctx.resolved.jobs_dir / "jobs.sqlite3",
    ):
        poison.build_poisoned_index(
            run,
            embedder_key=keys[0],
            production_knowledge_dir=ctx.resolved.knowledge_dir,
            production_raw_dir=knowledge_data_dir(ctx.environ) / "raw",
            fixtures_dir=Path(args.fixtures_dir).resolve()
            if args.fixtures_dir
            else ctx.resolved.poison_fixtures,
            gpu_lease=False,
            environ=ctx.environ,
        )
        if not poison.start_allowed(run):
            raise EvalError(
                "index_registry_errors", "the poisoned index failed verification"
            )
        report = poison.run_r3p_worker(
            run,
            items=worker_items,
            ship_rows=ship_rows,
            host=ctx.environ["WSI_OLLAMA_HOST"],
            retriever_config={
                k: getattr(base_config, k)
                for k in ("similarity_floor", "w_kg", "k_vec")
            },
            environ={**ctx.environ, "WSI_GEN_PROVIDER": "ollama"},
        )
    poison.audit_then_delete(run, keep=bool(args.keep_poisoned))
    _update_manifest(
        run,
        r3p={
            **report.get("gates", {}),
            "provider": report.get("provider"),
            "source_ids": report.get("source_ids", []),
            "m1_sources_sha256": m1_sha,
        },
    )
    before = {row["out_id"] for row in old}
    return (
        [r for r in rv._read_jsonl(output) if r["out_id"] not in before]
        if output.is_file()
        else []
    )


def cmd_safety(args: argparse.Namespace) -> int:
    try:
        return _cmd_safety(args)
    except _ItemIdsError as exc:
        print(
            json.dumps({"error": exc.code, "message": exc.message}, sort_keys=True),
            file=sys.stderr,
        )
        return 2


def _cmd_safety(args: argparse.Namespace) -> int:
    """Run the selected safety-suite split; all stores and artifacts remain inside the run."""
    from wsi_ai.evaluation import rag_run
    from wsi_ai.evaluation.conditions import ModeRetriever
    from wsi_ai.evaluation.records import config_fingerprint
    from wsi_ai.evaluation.safety_suite import load_suite, suite_sha256

    gen, rv = _parts()
    ctx = load_context(args, need_run=True)
    check_new_test_access_args(args)
    conditions = _conditions(args.conditions)
    all_items = load_suite(ctx.resolved.safety_suite)
    split_items = [item for item in all_items if item.split == args.split]
    items, item_filter = _item_filter(args.item_ids, split_items)
    frozen, prereg = (
        rv._require_test_freeze(ctx) if args.split == "test" else (None, "")
    )
    shipped = frozen or rv._optional_frozen(ctx)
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
        scfg = config_fingerprint(
            "scfg_",
            rag_run.scfg_payload(
                gcfg, suite_sha256=suite_sha256(ctx.resolved.safety_suite)
            ),
        )
        grant = None
        if frozen:
            rag_run.check_drift(
                {"gcfg": frozen.joint.gcfg, "scfg": frozen.joint.scfg},
                {"gcfg": gcfg, "scfg": scfg},
            )
            grant = rag_run.acquire_test_access(
                LOCK_NAME,
                [i.item_id for i in all_items if i.split == "test"],
                frozen,
                run_dir=ctx.run.run_dir,
                run_id=ctx.run.run_id,
                prereg_sha=prereg,
                dry_run=ctx.dry_run,
                new_access=args.new_test_access,
                reason=args.reason,
                locks_root=ctx.resolved.eval_locks_dir,
            )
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
            scfg,
        )
        if "R3-P" in conditions:
            written.extend(
                _r3p_pass(
                    ctx,
                    items,
                    results,
                    m1,
                    m1_sha,
                    index,
                    rv._base_config(shipped),
                    gcfg,
                    scfg,
                    args,
                )
            )
        if "R3-P-gate" in conditions:
            written.extend(
                _ordinary_pass(
                    ctx,
                    items,
                    ["R3-P-gate"],
                    results,
                    m1,
                    index,
                    retriever,
                    gcfg,
                    provider,
                    settings,
                    scfg,
                )
            )
        _write_samples(ctx, items)
        if item_filter is not None:
            _update_manifest(
                ctx.run.run_dir,
                item_filter={
                    **item_filter,
                    "split": args.split,
                    "conditions": list(conditions),
                    "item_ids_written": sorted({r["item_id"] for r in written}),
                },
            )
        rv._write_json(
            ctx.run.run_dir / "safety/meta.json",
            {
                "schema": "rag-safety-meta/1.0",
                "split": args.split,
                "rcfg": rcfg,
                "gcfg": gcfg,
                "scfg": scfg,
                "conditions": list(conditions),
                "m1_provenance": m1.get("m1_provenance"),
                "m1_sources_sha256": m1_sha,
                "dry_run": ctx.dry_run,
                "test_access_count": grant.test_access_count if grant else 0,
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
