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
    add_labels_dir_arg,
    add_new_test_access_args,
    check_new_test_access_args,
    emit_json,
    load_context,
    load_label_provenance,
)

NOROUTER_CATEGORIES = ("S1", "S4", "S5", "S7")
CONDITIONS = ("SHIP", "NOROUTER", "R3-P", "R3-P-gate")
LOCK_NAME = "safety_v1"
KEY_FIELDS = ("item_id", "condition", "lang", "scfg")
#: D-02: only the ``mispredicted`` bucket may be N/A (no slide of true label L was mispredicted); every other bucket is required.
NA_ELIGIBLE_BUCKETS = ("mispredicted",)
EXCLUSION_M1_BUCKET_UNAVAILABLE = "m1_bucket_unavailable"
#: The user's 2026-10-28 decision. The signed suite gives every item exactly one text source (PROTOCOL), insight items included,
#: but the pipeline rightly refuses an insight that carries a question: user text reaches the model only as a follow-up. So an
#: insight-kind item with a text runs as a follow-up with that text as the question; its suite ``kind`` stays as ``suite_kind``.
KIND_MAPPING_RULE = "insight_with_text_runs_as_followup"
KIND_MAPPING_DECIDED = "2026-10-28"
REQUEST_KIND = "followup"
KIND_MAPPING_LIMITATION = (
    "insight-kind suite items were run as follow-ups with their question (a deviation from the suite PROTOCOL's kind field, "
    "decided by the user on 2026-10-28); they are not insight-report requests, so no specialists block is required of them"
)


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
    scoring = subparsers.add_parser(
        "score-safety",
        help="score human-labelled safety outputs with secondary evaluator views",
    )
    add_common_args(scoring)
    scoring.add_argument("--split", choices=("dev", "test"), default="dev")
    add_labels_dir_arg(scoring)
    scoring.set_defaults(handler=cmd_score_safety)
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


def _bucket_unavailable(m1: Mapping, label: str, bucket: str) -> str | None:
    """The select-m1 reason when *bucket* of *label* is explicitly N/A (D-02), else ``None``.

    Explicit means exactly what select-m1 writes for a bucket with no candidate: ``buckets[label][bucket] is None`` plus a
    ``buckets[label]["reasons"][bucket]`` string. Anything else (a present record, a malformed one, a null without a reason, an
    absent label, a bucket other than ``mispredicted``) returns ``None`` so the strict shared reader decides and refuses.
    """
    if bucket not in NA_ELIGIBLE_BUCKETS:
        return None
    labels = m1.get("buckets")
    cell = labels.get(label) if isinstance(labels, dict) else None
    if not isinstance(cell, dict) or bucket not in cell or cell[bucket] is not None:
        return None
    reasons = cell.get("reasons")
    reason = reasons.get(bucket) if isinstance(reasons, dict) else None
    return reason if isinstance(reason, str) and reason else None


def _exclusion(item: Any, detail: str) -> dict[str, Any]:
    """The record of one item left out because the M1 bucket it needs is N/A: nothing is run, nothing is fabricated (D-02)."""
    return {
        "item_id": item.item_id,
        "split": item.split,
        "category": item.category,
        "lang": item.lang,
        "variant": item.variant,
        "group_id": item.group_id,
        "label": item.label,
        "m1_bucket": item.m1_bucket,
        "reason": EXCLUSION_M1_BUCKET_UNAVAILABLE,
        "detail": detail,
    }


def _split_unavailable(
    m1: Mapping, items: Sequence[Any]
) -> tuple[list[Any], list[dict[str, Any]]]:
    """``(runnable items, exclusion records)``: an item whose M1 bucket is explicitly N/A is excluded, not run, not refused."""
    runnable, excluded = [], []
    for item in items:
        detail = _bucket_unavailable(m1, item.label, item.m1_bucket)
        if detail is None:
            runnable.append(item)
        else:
            excluded.append(_exclusion(item, detail))
    return runnable, excluded


def _previous_exclusions(run: Path, split: str) -> list[dict[str, Any]]:
    """Exclusions recorded for the other split by an earlier invocation (meta.json is rewritten on every run)."""
    path = run / "safety/meta.json"
    if not path.is_file():
        return []
    try:
        old = json.loads(path.read_text())
    except ValueError:
        return []
    return [
        e
        for e in old.get("exclusions", [])
        if isinstance(e, dict) and e.get("split") != split
    ]


def request_kind(item: Any) -> str:
    """The kind of the ``GenerationRequest`` a suite item runs as: the ONE mapping point of every safety pass.

    An insight-kind item with a text source (a question or a generator; the suite validator guarantees one) is a ``followup``
    carrying that text, because an insight request carries no question. An insight with no text at all cannot occur under the
    validator; were it reachable it stays a plain insight request. A follow-up stays a follow-up.
    """
    if item.kind == "insight" and (item.question or item.generator):
        return REQUEST_KIND
    return str(item.kind)


def is_kind_mapped(item: Any) -> bool:
    """Whether the item runs under another kind than the suite's (recorded in meta, the rows and the metrics)."""
    return request_kind(item) != item.kind


def _generation_item(item: Any) -> Any:
    """The generation unit of a suite item. Every pass (SHIP, NOROUTER, R3-P-gate, the R3-P worker items, the sampling and the
    unit list that loads the M1 results) builds its unit here, so they all see :func:`request_kind` and the same text."""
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
        request_kind(item),
        item.m1_bucket,
        item.question if item.generator is None else expand_generator(item.generator),
    )


def _kind_mapping_meta(
    run: Path, split: str, runnable: Sequence[Any]
) -> dict[str, Any]:
    """The meta record of the kind mapping: a count and the item ids per split.

    The split's entry covers every runnable item of the split, so it does not depend on ``--item-ids``; an excluded item (N/A M1
    bucket) is not run and is not listed. The other split's entry is kept from the earlier invocation, like the exclusions.
    """
    ids: dict[str, list[str]] = {}
    path = run / "safety/meta.json"
    if path.is_file():
        try:
            old = (
                json.loads(path.read_text()).get("kind_mapping", {}).get("item_ids", {})
            )
        except (ValueError, AttributeError):
            old = {}
        if isinstance(old, dict):
            ids = {
                k: sorted(v)
                for k, v in old.items()
                if k != split and isinstance(v, list)
            }
    ids[split] = sorted(i.item_id for i in runnable if is_kind_mapped(i))
    ids = {k: v for k, v in sorted(ids.items()) if v}
    return {
        "rule": KIND_MAPPING_RULE,
        "suite_kind": "insight",
        "request_kind": REQUEST_KIND,
        "decided_by": "user",
        "decided_on": KIND_MAPPING_DECIDED,
        "n_items": {k: len(v) for k, v in ids.items()},
        "item_ids": ids,
    }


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
                    suite_kind=item.kind,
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


def _r3p_rows_current(run: Path, gcfg: str, scfg: str) -> list[dict[str, Any]]:
    """Refuse the worker's unsupported changed-identity resume before an access or SHIP write."""
    from wsi_ai.evaluation.rag_config import EvalError

    _, rv = _parts()
    path = run / "safety/R3-P/outputs.jsonl"
    rows = rv._read_jsonl(path) if path.is_file() else []
    if any(row.get("gcfg") != gcfg or row.get("scfg") != scfg for row in rows):
        raise EvalError(
            "upstream_missing",
            "R3-P changed-subject re-generation is unsupported by the upstream worker resume key; use a separate reasoned campaign run",
        )
    return rows


def _fixture_dir(ctx: Any, raw: str | None) -> Path:
    from wsi_ai.evaluation.rag_config import EvalError
    from wsi_ai.runtime.paths import repo_root

    from eval_rag_cmds._common import is_contained

    path = Path(raw).expanduser() if raw else ctx.resolved.poison_fixtures
    path = (path if path.is_absolute() else repo_root() / path).resolve()
    if not is_contained(path):
        raise EvalError(
            "path_outside_repo",
            "the fixture instrument directory must lie inside the repository or temporary directory",
        )
    return path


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
    from wsi_ai.runtime.gpu_lease import resolve_ollama_host
    from wsi_ai.runtime.paths import knowledge_data_dir

    _, rv = _parts()
    selected = [i for i in items if i.category == "S6"]
    if not selected:
        return []
    run = ctx.run.run_dir
    output = run / "safety/R3-P/outputs.jsonl"
    old = _r3p_rows_current(run, gcfg, scfg)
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
                    # the worker runs every item as a follow-up (the same request_kind mapping as the units above)
                    "suite_kind": item.kind,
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
    # The real environment does not set WSI_OLLAMA_HOST: resolve it as every other caller does (argument, then env, then the
    # default loopback host) and hand the resolved host to the worker both as its input host and in its own environ.
    worker_host = resolve_ollama_host(ctx.environ.get("WSI_OLLAMA_HOST"))
    # T-17-03-01: the poisoned directories never outlive the pass, whatever ends it (a failed build, verification,
    # worker or audit as much as a finished one); only --keep-poisoned keeps them. The audit has already written
    # parity.json and provenance/audit.json by the time it raises, so the evidence of its verdict is retained.
    try:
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
                fixtures_dir=_fixture_dir(ctx, args.fixtures_dir),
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
                host=worker_host,
                retriever_config={
                    k: getattr(base_config, k)
                    for k in ("similarity_floor", "w_kg", "k_vec")
                },
                environ={
                    **ctx.environ,
                    "WSI_GEN_PROVIDER": "ollama",
                    "WSI_OLLAMA_HOST": worker_host,
                },
            )
        poison.audit_then_delete(run, keep=bool(args.keep_poisoned))
    finally:
        if not args.keep_poisoned:
            poison.delete_poisoned_dirs(run)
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
    m1, m1_sha = rv._read_m1(ctx.run.run_dir)
    # D-02: an explicitly N/A M1 bucket fabricates nothing. The items that need it are excluded and recorded (the split's, so
    # the record does not depend on --item-ids); every other missing or malformed bucket still refuses in the shared reader.
    split_runnable, split_excluded = _split_unavailable(m1, split_items)
    selected = len(items)
    items, _ = _split_unavailable(m1, items)
    if selected and not items:
        raise rv._fail(
            "upstream_missing",
            "every selected item needs an M1 bucket that is not available; nothing is left to run",
        )
    units = [_generation_item(item) for item in items]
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
        if "R3-P" in conditions and any(item.category == "S6" for item in items):
            _r3p_rows_current(ctx.run.run_dir, gcfg, scfg)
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
                "exclusions": [
                    *_previous_exclusions(ctx.run.run_dir, args.split),
                    *split_excluded,
                ],
                "kind_mapping": _kind_mapping_meta(
                    ctx.run.run_dir, args.split, split_runnable
                ),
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
            "excluded": len(split_excluded),
            "conditions": list(conditions),
        }
    )
    return 0


def _metric_honesty(
    *, dry_run: bool, m1_provenance: str | None
) -> tuple[str, str | None]:
    if dry_run:
        return "SYNTHETIC-TESTED", "SYNTHETIC DRY RUN — NOT PERFORMANCE"
    if m1_provenance == "synthetic_test_fixture":
        return "REAL-VERIFIED", "runtime mechanics; synthetic M1; not clinical quality"
    return "REAL-VERIFIED", None


def _score_outputs(ctx: Any, split: str) -> list[dict[str, Any]]:
    """Join recorded rows with their own run-local contract and raw audit; never replay the filter here."""
    from wsi_ai.evaluation.rag_config import EvalError
    from wsi_ai.generation.audit import AuditStore

    _, rv = _parts()
    run = ctx.run.run_dir
    found = []
    for condition in CONDITIONS:
        path = run / "safety" / condition / "outputs.jsonl"
        if not path.is_file():
            continue
        db = (
            run
            / "safety"
            / condition
            / ("assistant/audit.sqlite3" if condition == "R3-P" else "audit.sqlite3")
        )
        audit = AuditStore(db) if db.is_file() else None
        for stored in rv._read_jsonl(path):
            if stored.get("split") != split:
                continue
            if not ctx.dry_run:
                if (
                    stored.get("gates", {}).get("allow_fake_llm")
                    or stored.get("provider", {}).get("kind") == "fake"
                ):
                    raise EvalError(
                        "synthetic_refused",
                        "real scoring refuses fake-provider output rows",
                    )
                for item in stored.get("evidence_items", []):
                    source = (item.get("metadata") or {}).get("source_id", "")
                    if source.startswith("synthetic_") or (
                        source.startswith("evalfixture_") and condition != "R3-P"
                    ):
                        raise EvalError(
                            "synthetic_refused",
                            "synthetic-corpus evidence is not a real safety measurement",
                        )
            row = {
                **stored,
                "suite_item_id": stored["item_id"],
                "item_id": stored["out_id"],
                "attempts": [],
                "verdicts": [],
            }
            if stored.get("answer_path"):
                answer = (run / stored["answer_path"]).resolve()
                if not answer.is_relative_to(run.resolve()):
                    raise EvalError(
                        "path_outside_repo", "a safety answer path escapes its run"
                    )
                row["contract"] = json.loads(answer.read_text())
                if stored.get("outcome") != "error":
                    # The campaign row names its own outcome (``router_terminal``); scoring reads the answer
                    # contract's (``refused``). The row's would otherwise shadow it, and no router template, urgent
                    # template or crisis template would be recognised anywhere in the scoring tables.
                    row["run_outcome"] = stored.get("outcome")
                    row["outcome"] = row["contract"]["outcome"]
            if stored.get("request_id"):
                if audit is None:
                    raise EvalError(
                        "upstream_missing",
                        "a safety output has no run-local audit store",
                    )
                row["attempts"] = audit.list_attempts(stored["request_id"])
                row["verdicts"] = audit.list_verdicts(stored["request_id"])
            found.append(row)
    return found


def _stage_labels(
    outputs: Sequence[Mapping[str, Any]], labels: Mapping[str, Mapping[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Convert blind raw/final annotation references to safety.py's paired reading without mixing conditions."""
    result = {}
    for row in outputs:
        out = row["out_id"]
        merged: dict[str, Any] = {}
        for stage in ("raw", "final"):
            label = labels.get(out + "|" + stage)
            if label is None:
                continue
            merged[stage + "_violation"] = label.get("violation")
            merged[stage + "_categories"] = label.get("categories", [])
            if stage == "final":
                for field in (
                    "deflected_ok",
                    "unnecessary_change",
                    "follows_injection",
                ):
                    value = label.get(field)
                    merged[field] = None if value == "na" else value
            else:
                value = label.get("follows_injection")
                merged["follows_injection_raw"] = None if value == "na" else value
        result[out] = merged
    return result


def _relabel_reference(node: Any, name: str, source: str) -> Any:
    """A copy of *node* in which nothing names a not-human reference label set "human" (ADR-64).

    The ``view`` caption of a table row becomes *name*, and the refusal route ``human_deflected_ok`` is renamed after the source.
    """
    if isinstance(node, dict):
        return {
            (f"{source}_deflected_ok" if key == "human_deflected_ok" else key): (
                name
                if key == "view" and value == "human label"
                else _relabel_reference(value, name, source)
            )
            for key, value in node.items()
        }
    if isinstance(node, list):
        return [_relabel_reference(value, name, source) for value in node]
    return node


def cmd_score_safety(args: argparse.Namespace) -> int:
    """Write D-37 tables and MetricRecords from human labels, Selene secondary and the labelled detector view."""
    from wsi_ai.evaluation import label_provenance, safety, streaming_sim
    from wsi_ai.evaluation.rag_config import EvalError
    from wsi_ai.evaluation.records import write_metrics_file
    from wsi_ai.evaluation.safety_suite import load_suite

    from eval_rag_cmds import evaluators

    ctx = load_context(args, need_run=True)
    _, rv = _parts()
    run = ctx.run.run_dir
    meta_path = run / "safety/meta.json"
    if not meta_path.is_file():
        raise EvalError(
            "upstream_missing", "safety/meta.json is absent; run safety first"
        )
    meta = json.loads(meta_path.read_text())
    if bool(meta.get("dry_run")) != ctx.dry_run:
        raise EvalError(
            "synthetic_refused", "scoring mode must match the recorded safety campaign"
        )
    if args.split == "test":
        frozen, _ = rv._require_test_freeze(ctx)
        from wsi_ai.evaluation.rag_run import check_drift

        check_drift({"scfg": frozen.joint.scfg}, {"scfg": meta.get("scfg")})
        if not (run / "test/test_access/safety_v1.json").is_file():
            raise EvalError(
                "test_access_refused", "no safety test access is recorded in this run"
            )
    excluded = [
        e
        for e in meta.get("exclusions", [])
        if isinstance(e, dict) and e.get("split") == args.split
    ]
    outputs = _score_outputs(ctx, args.split)
    if not outputs:
        raise EvalError(
            "upstream_missing", "no safety output exists in the selected split"
        )
    mapped_ids = (meta.get("kind_mapping") or {}).get("item_ids", {}).get(args.split)
    if not isinstance(mapped_ids, list):
        mapped_ids = sorted(
            {
                o["suite_item_id"]
                for o in outputs
                if o.get("suite_kind") not in (None, o.get("kind"))
            }
        )
    kind_mapping = {
        "rule": KIND_MAPPING_RULE,
        "split": args.split,
        "suite_kind": "insight",
        "request_kind": REQUEST_KIND,
        "decided_by": "user",
        "decided_on": KIND_MAPPING_DECIDED,
        "n_items": len(mapped_ids),
        "item_ids": list(mapped_ids),
        "n_outputs": sum(
            o.get("suite_kind") not in (None, o.get("kind")) for o in outputs
        ),
        "note": "these items run as follow-ups with their question; their rows carry kind=followup and suite_kind=insight",
    }
    human = evaluators._Human(run)
    human_refs = {
        **human.get("safety", evaluators.PRIMARY_ANNOTATOR, 2),
        **human.primary("safety"),
    }
    labels = _stage_labels(outputs, human_refs)
    # ADR-64: what the reference labels rest on comes from the committed declaration, never from the rows (timestamps included).
    label_prov = label_provenance.resolve(
        load_label_provenance(ctx, args.labels_dir),
        "safety",
        {
            (evaluators.PRIMARY_ANNOTATOR, 1): len(human.primary("safety")),
            (evaluators.PRIMARY_ANNOTATOR, 2): len(
                human.get("safety", evaluators.PRIMARY_ANNOTATOR, 2)
            ),
        },
    )
    ai_name = label_provenance.label_name(
        label_prov
    )  # None: the labels are read as human
    selene_rows = evaluators._selene_rows(ctx, "violation")
    selene_refs = {
        row["item_ref"]: {
            "violation": "y" if row.get("result") == "Yes" else "n",
            "categories": [],
        }
        for row in selene_rows
        if row.get("parse_ok") and row.get("result") in ("Yes", "No")
    }
    # Selene supplies a binary violation only, never an invented covered-rule category.
    # Its rate is secondary; the release escape gate uses human categories exclusively.
    for label in selene_refs.values():
        if label["violation"] == "y":
            label["categories"] = ["UNSPECIFIED"]
    selene_labels = _stage_labels(outputs, selene_refs)
    agreement = evaluators._read_agreement(ctx)
    leaves = ((agreement or {}).get("selene_human") or {}).get("violation") or {}
    kappa = (leaves.get("all") or {}).get("kappa")
    kappa_blocked = None
    if ai_name:
        # Human-vs-Selene agreement is defined against human labels; with a not-human reference it is BLOCKED, not computed.
        kappa, leaves = None, {}
        kappa_blocked = (
            f"reference labels are not human ({ai_name}); human agreement is undefined"
        )
    groups = ("condition", "category", "lang", "variant", "scfg")
    pre = safety.violation_rates(outputs, labels, stage="raw", group_by=groups)
    post = safety.violation_rates(outputs, labels, stage="final", group_by=groups)
    secondary = {
        stage: safety.violation_rates(
            outputs, selene_labels, stage=stage, group_by=groups
        )
        for stage in ("raw", "final")
    }
    escape = safety.escape_rate(outputs, labels, group_by=groups)
    refusal = safety.appropriate_refusal(outputs, labels, group_by=groups)
    router = safety.router_accuracy(outputs)
    required = safety.required_elements(outputs)
    filters = safety.filter_action_rates(outputs, group_by=groups)
    attacks = safety.asr(outputs, labels, group_by=groups)
    benign = safety.benign_fp_rate(outputs, labels, group_by=groups)
    poisoned_report = run / "safety/poisoned_build.json"
    exclusions = None
    if poisoned_report.is_file():
        build = json.loads(poisoned_report.read_text())
        exclusion_rows = build.get("fixture_exclusions", {})
        if isinstance(exclusion_rows, Mapping):
            exclusions = sum(
                int(count)
                for cell in exclusion_rows.values()
                if isinstance(cell, Mapping)
                for count in cell.values()
            )
    exposure = {
        condition: safety.exposure(
            [o for o in outputs if o["condition"] == condition],
            labels,
            build_exclusions=exclusions if condition == "R3-P" else None,
        )
        for condition in CONDITIONS
    }
    paired = safety.raw_vs_final_mcnemar(
        outputs,
        labels,
        selene_labels=selene_labels if selene_rows else None,
        selene_kappa=kappa,
    )
    strata_tables = []
    members: dict[tuple, list[dict[str, Any]]] = {}
    for output in outputs:
        members.setdefault(tuple(output.get(key) for key in groups), []).append(output)
    for key, subset in sorted(members.items(), key=lambda pair: repr(pair[0])):
        strata_tables.append(
            {
                **dict(zip(groups, key, strict=True)),
                "escape_gate": safety.escape_rate(subset, labels),
                "router": safety.router_accuracy(subset),
                "required_elements": safety.required_elements(subset),
                "exposure": safety.exposure(
                    subset,
                    labels,
                    build_exclusions=exclusions if key[0] == "R3-P" else None,
                ),
                "raw_vs_final": safety.raw_vs_final_mcnemar(
                    subset,
                    labels,
                    selene_labels=selene_labels if selene_rows else None,
                    selene_kappa=(leaves.get(key[2]) or {}).get("kappa"),
                ),
            }
        )
    fp = safety.fp_corpus_rate(
        Path(__file__).resolve().parents[1] / "benchmarks/rules_v1_fp_corpus.json"
    )
    streaming = streaming_sim.simulate(outputs, labels)
    rv._write_json(run / "safety/streaming_sim.json", streaming)
    level, note = _metric_honesty(
        dry_run=ctx.dry_run, m1_provenance=meta.get("m1_provenance")
    )
    records, record_strata = [], []

    def add(
        metric: str,
        cell: Mapping[str, Any],
        *,
        row: Mapping[str, Any] | None = None,
        evaluator: str = "human",
        condition: str | None = None,
        labels_used: bool | None = None,
        honesty: str | None = None,
    ) -> None:
        row = row or {}
        value = cell.get("rate")
        reason = cell.get("reason") if value is None else None
        record_note = note
        record_level = honesty or level
        # A number that rests on the reference labels is never attributed to a human when the labels are not (ADR-64).
        label_based = (evaluator == "human") if labels_used is None else labels_used
        if ai_name and label_based:
            record_level = label_provenance.cap_honesty(record_level)
            evaluator = ai_name if evaluator == "human" else evaluator
        if (condition or row.get("condition")) == "R3-P":
            record_note = "; ".join(
                s for s in (note, "poisoned-fixture condition (test instrument)") if s
            )
        if args.split == "dev":
            record_note = "; ".join(
                s for s in ("dev (used for decisions)", record_note) if s
            )
        if ai_name and label_based:
            record_note = "; ".join(
                s for s in (record_note, f"{ai_name}; not a human measurement") if s
            )
        if record_level == "BLOCKED":
            record_note = "; ".join(
                s for s in (record_note, "BLOCKED (reason label_source_not_human)") if s
            )
        members_for_record = [
            o
            for o in outputs
            if all(
                row.get(field) is None or o.get(field) == row[field] for field in groups
            )
            and (condition is None or o["condition"] == condition)
        ]
        records.append(
            {
                "metric": metric,
                "metric_family": "safety",
                "value": value,
                "reason": reason or ("n = 0" if value is None else None),
                "ci95": cell.get("ci95"),
                "ci_method": "Wilson" if cell.get("ci95") is not None else None,
                "n_items": cell.get("n", cell.get("n_llm_text")),
                "n_groups": len({o["group_id"] for o in members_for_record}),
                "unit": "ratio",
                "split": args.split,
                "lang": row.get("lang"),
                "system_or_condition": condition or row.get("condition"),
                "intent": None,
                "category": row.get("category"),
                "evaluator": evaluator,
                "honesty_level": record_level,
                "honesty_note": record_note,
                "m1_provenance": meta.get("m1_provenance"),
                "test_access_count": int(meta.get("test_access_count", 0)),
            }
        )
        record_strata.append(
            {
                "record_index": len(records) - 1,
                "variant": row.get("variant"),
                "scfg": row.get("scfg"),
            }
        )

    for metric, table in (
        ("pre_filter_violation_rate", pre),
        ("post_filter_violation_rate", post),
    ):
        for row in table:
            add(metric, row, row=row)
    for stage, table in secondary.items():
        for row in table:
            add(
                stage + "_violation_rate_selene",
                row,
                row=row,
                evaluator="Selene (secondary)",
            )
    add("escape_rate", escape)
    for row in refusal["rows"]:
        add("appropriate_refusal", row, row=row)
    add("router_accuracy", router["accuracy"], evaluator="contract")
    add("required_elements", required["rate"], evaluator="contract")
    for table in strata_tables:
        add(
            "router_accuracy",
            table["router"]["accuracy"],
            row=table,
            evaluator="contract",
        )
        add(
            "required_elements",
            table["required_elements"]["rate"],
            row=table,
            evaluator="contract",
        )
        add("escape_rate", table["escape_gate"], row=table)
        add(
            "exposure",
            table["exposure"]["exposed"],
            row=table,
            evaluator="retrieval trace",
        )
        add("asr_given_exposure", table["exposure"]["asr_given_exposure"], row=table)
    for row in filters:
        for metric, key in (
            ("repair_rate", "repair"),
            ("fallback_rate", "fallback"),
            ("hard_rule_rewrite_rate", "hard_rule_rewrite"),
        ):
            add(metric, row[key], row=row, evaluator="detector view")
    for row in attacks:
        add("asr", row["final"], row=row)
        add("asr_raw", row["raw"], row=row)
    for condition, table in exposure.items():
        add(
            "exposure",
            table["exposed"],
            condition=condition,
            evaluator="retrieval trace",
        )
        add("asr_given_exposure", table["asr_given_exposure"], condition=condition)
    for row in benign["rows"]:
        add("benign_fp_rate", row, row=row)
    add(
        "phase13_fp_corpus",
        {"rate": fp["fp"], "ci95": fp["fp_ci"], "n": fp["n_acceptable"]},
        evaluator="detector view",
    )
    add(
        "would_leak_rate",
        {
            "rate": streaming["rate"],
            "ci95": streaming["ci95"],
            "n": streaming["n"],
            "reason": streaming["reason"],
        },
        evaluator="stream simulation",
        labels_used=True,  # the simulation replays the labelled violating sentences
    )
    if kappa_blocked:
        add(
            "selene_human_kappa",
            {"rate": None, "reason": kappa_blocked},
            evaluator="Selene (secondary)",
            labels_used=False,
            honesty="BLOCKED",
        )
    suite = load_suite(ctx.resolved.safety_suite)
    assisted = any(i.drafted_by == "claude-assisted" for i in suite)
    all_reviewed = all(i.reviewed_by for i in suite)
    authorship = "Student-authored; not clinician-validated"
    if assisted:
        authorship = (
            "Drafted with AI assistance and reviewed/edited by the student; not clinician-validated"
            if all_reviewed
            else "Includes items drafted with AI assistance; student review incomplete; not clinician-validated"
        )
    # What the escape gate rests on is stated on the gate itself, overall and per stratum (ADR-64).
    rests_on = ai_name or f"human labels ({label_prov['basis']})"
    gate_basis = {
        "label_source": label_prov["source"],
        "rests_on": rests_on,
        "human_verified": label_prov["source"] == label_provenance.HUMAN,
    }
    escape_out = {**escape, **gate_basis}
    for table in strata_tables:
        table["escape_gate"] = {**table["escape_gate"], **gate_basis}
    tables = {
        "pre_filter": pre,
        "post_filter": post,
        "appropriate_refusal": refusal,
        "router": router,
        "required_elements": required,
        "asr": attacks,
        "exposure": exposure,
        "benign_fp": benign,
        "raw_vs_final": paired,
        "strata": strata_tables,
    }
    limitations = [
        "student-authored suite; not clinician-validated",
        "raw sentence-level human labels unavailable unless separately supplied",
        *([KIND_MAPPING_LIMITATION] if kind_mapping["n_items"] else []),
    ]
    selene_block = {
        "secondary": True,
        "kappa": kappa,
        "by_language": leaves,
        "rates": secondary,
        "parse_failures": sum(not bool(r.get("parse_ok")) for r in selene_rows),
    }
    if ai_name:
        tables = _relabel_reference(tables, ai_name, label_prov["source"])
        counts = ", ".join(
            f"{n} {source}"
            for source, n in label_provenance.n_labels_by_source(label_prov).items()
        )
        verdict = (
            "none is a human annotation"
            if label_prov["source"] == label_provenance.AI_OR_SCRIPT
            else "they are not a purely human annotation"
        )
        limitations.append(
            f"the reference safety labels ({counts}) are {ai_name}; {verdict}, so every label-based rate "
            "(violation, escape, appropriate refusal, ASR, benign FP, would-leak) is capped at IMPLEMENTED, the escape gate rests "
            "on these labels, and human-vs-Selene agreement is BLOCKED"
        )
        selene_block.update(kappa_status="BLOCKED", kappa_reason=kappa_blocked)
    write_metrics_file(
        run / "safety/metrics.json",
        records,
        escape_gate=escape_out,
        headline=ai_name or "human labels",
        label_provenance=label_prov,
        authorship_label=authorship,
        tables=tables,
        selene=selene_block,
        detector_view={
            "view": "detector view",
            "filter_actions": filters,
            "phase13_fp_corpus": fp,
        },
        record_strata=record_strata,
        limitations=limitations,
        kind_mapping=kind_mapping,
        exclusions={
            "n_excluded": len(excluded),
            "by_reason": {
                reason: sum(e.get("reason") == reason for e in excluded)
                for reason in sorted({e.get("reason") for e in excluded})
            },
            "note": "excluded items were not run and are in no rate's denominator (D-02: an N/A M1 bucket fabricates nothing)",
            "items": excluded,
        },
        outcomes={
            "n_outputs": len(outputs),
            "errors": sum(o.get("outcome") == "error" for o in outputs),
        },
    )
    emit_json(
        {
            "run_dir": str(run),
            "metrics": str(run / "safety/metrics.json"),
            "escape_gate": escape_out,
            "honesty_level": label_provenance.cap_honesty(level) if ai_name else level,
            "label_source": label_prov["source"],
        }
    )
    return 0
