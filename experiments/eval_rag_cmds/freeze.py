"""``freeze --stage retrieval|joint``: the two-stage pre-registered freeze of Phase 17 (17-12; D-09, D-10, D-20, D-32).

Both stages write ``experiments/configs/eval_protocol_rag.frozen.json`` (``eval-protocol-rag-frozen/1.0``) and never run git: the plan
that performs a real freeze commits the file (17-01, 17-40), and every ``--split test`` command then applies the HEAD gate to it.
Both stages need the committed protocol (``protocol_not_frozen``) and a ``--run`` of kind ragdev. ``--check`` computes the whole
candidate block, applies every gate and prints it, but writes nothing.

* ``--stage retrieval`` reads ``<ragdev>/retrieval/tuning.json`` (``tune --apply``): a missing file exits ``protocol_not_frozen``,
  a tuning with ``all_judged`` false exits ``unjudged_pool`` (judged@10 must be 1.0 on dev for every arm), and a tuning made
  on the synthetic world is refused outside the dry run. The recorded parameters are ``tuning["adopted"]`` (``tau``, ``w_kg``,
  ``k_vec``), the live rcfg is recomputed from the index that is pinned or active now (after any promotion) over the shipped
  ``RetrieverConfig`` with those parameters applied, and the block ``{rcfg, rcfg_payload, tuned_params, embedder, frozen_at}`` is written.
  The stage is refused (``protocol_changed``) once a joint block exists.
* ``--stage joint`` first refuses (``test_access_refused``) when any ``rag_gold_v1`` or ``safety_v1`` lock shows an access, so the
  joint freeze precedes every test run (D-32). It needs the committed retrieval block, recomputes the hybrid rcfg from the live
  artefacts exactly as the test commands will and requires it to equal ``frozen.retrieval.rcfg`` (``config_drift``) unless
  ``--rcfg-changed-reason`` is given (at least 10 non-space characters), which is recorded in the joint block and as a deviation
  of the run manifest. It fixes gcfg (the Phase 13 generation identity over that rcfg), scfg (the safety-suite sha256 over the
  gcfg) and ``language_adherence_thresholds`` from ``<ragdev>/generation/metrics.json`` (``score-generation --split dev``): a missing
  file or a missing ``t_vi``/``t_en`` exits ``upstream_missing``.

Top-level imports stay on the standard library and ``eval_rag_cmds._common``; every ``wsi_ai`` import is inside a handler.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from eval_rag_cmds._common import add_common_args, emit_json, load_context

STAGES = ("retrieval", "joint")
LOCK_NAMES = ("rag_gold_v1", "safety_v1")
MIN_REASON_CHARS = 10
TUNING_SCHEMA = "rag-retrieval-tuning/1.0"
THRESHOLD_KEYS = ("t_vi", "t_en")


def register(subparsers: argparse._SubParsersAction) -> None:
    """Register ``freeze`` on the dispatcher."""
    freeze = subparsers.add_parser(
        "freeze",
        help="write the retrieval or the joint block of the pre-registered freeze file (never runs git)",
        description=cmd_freeze.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    freeze.add_argument("--stage", choices=STAGES, required=True, help="retrieval after the dev tuning, joint before the first test run")
    freeze.add_argument("--check", action="store_true", help="apply every gate and print the candidate block, write nothing")
    freeze.add_argument(
        "--rcfg-changed-reason",
        default=None,
        metavar="TEXT",
        help="joint stage: why the live rcfg differs from the retrieval freeze (at least 10 non-space characters); recorded as a deviation",
    )
    add_common_args(freeze)
    freeze.set_defaults(handler=cmd_freeze)


# --------------------------------------------------------------------------- helpers
def _rv() -> Any:
    from eval_rag_cmds import retrieval

    return retrieval


def _fail(code: str, message: str) -> Exception:
    from wsi_ai.evaluation.rag_run import EvalError

    return EvalError(code, message)


def _usage(message: str) -> SystemExit:
    print(json.dumps({"error": "usage", "message": message}, sort_keys=True, ensure_ascii=False), file=sys.stderr)
    return SystemExit(2)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path, what: str) -> dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _fail("internal", f"{what} is not readable JSON") from None
    if not isinstance(doc, dict):
        raise _fail("internal", f"{what} is not a JSON object")
    return doc


def _existing_frozen(ctx: Any) -> Any | None:
    """The freeze file as it is now (``None`` when absent); a malformed one is refused as ``protocol_not_frozen``."""
    from wsi_ai.evaluation.rag_config import RagConfigError, load_rag_frozen

    if not ctx.resolved.frozen.is_file():
        return None
    try:
        return load_rag_frozen(ctx.resolved.frozen).frozen
    except (RagConfigError, ValueError) as exc:
        raise _fail("protocol_not_frozen", f"the freeze file is not usable ({type(exc).__name__})") from exc


def _hybrid_config(tuned_params: dict[str, Any]) -> Any:
    """The hybrid ``RetrieverConfig`` the test commands will build: the shipped defaults with the tuned parameters applied."""
    shipped = SimpleNamespace(retrieval=SimpleNamespace(tuned_params=tuned_params))
    return dataclasses.replace(_rv()._base_config(shipped), mode="hybrid")


def _rcfg_block(manifest: Any, config: Any) -> tuple[str, dict[str, Any]]:
    """``(rcfg fingerprint, rcfg payload)`` of one configuration over a published index (the identity of D-01, F-20)."""
    from wsi_ai.evaluation.rag_run import rcfg_payload
    from wsi_ai.evaluation.records import config_fingerprint
    from wsi_ai.retrieval import RETRIEVER_VERSION, SUPPORTED_QF_VERSIONS

    payload = rcfg_payload(
        index_id=manifest.index_id,
        vectors_id=manifest.vectors_id,
        corpus_version=manifest.corpus_version,
        kg_version=manifest.kg_version,
        embedder={"model": manifest.embedder["model"], "digest": manifest.embedder["digest"]},
        qf_version=SUPPORTED_QF_VERSIONS[0],
        retriever_version=RETRIEVER_VERSION,
        retriever_config=config,
    )
    rcfg = config_fingerprint("rcfg_", payload)
    if rcfg != _rv()._rcfg(manifest, config):  # the test commands compute it through retrieval._rcfg: the two must agree
        raise _fail("internal", "the freeze rcfg and the retrieval rcfg of the same configuration differ")
    return rcfg, payload


def _json_payload(value: Any) -> Any:
    """A plain JSON copy of a payload (tuples become lists), which is what the freeze file stores and the fingerprint hashes."""
    return json.loads(json.dumps(value, sort_keys=True, allow_nan=False))


def _synthetic_guard(doc: dict[str, Any], what: str, ctx: Any) -> None:
    if doc.get("dry_run") and not ctx.dry_run:
        raise _fail("synthetic_refused", f"{what} was produced on the synthetic world; a real freeze never takes its numbers")


# --------------------------------------------------------------------------- stage retrieval
def _read_tuning(ctx: Any) -> dict[str, Any]:
    rv = _rv()
    path = ctx.run.run_dir / rv.RETRIEVAL_DIR / rv.TUNING_FILENAME
    if not path.is_file():
        raise _fail("protocol_not_frozen", "retrieval/tuning.json is missing: run tune and tune --apply first, the retrieval freeze records the dev tuning decision")
    tuning = _read_json(path, "retrieval/tuning.json")
    if tuning.get("schema") != TUNING_SCHEMA or tuning.get("split") != "dev":
        raise _fail("protocol_not_frozen", f"retrieval/tuning.json is not a dev {TUNING_SCHEMA} document")
    _synthetic_guard(tuning, "the tuning decision", ctx)
    if tuning.get("all_judged") is not True:
        raise _fail(
            "unjudged_pool",
            "the dev tuning has unjudged ranked chunks (judged@10 is below 1.0 for some arm); pool, annotate and tune --apply again before the freeze",
        )
    adopted = tuning.get("adopted")
    if tuning.get("decision") not in ("keep_default", "adopt") or not isinstance(adopted, dict):
        raise _fail("protocol_not_frozen", "retrieval/tuning.json carries no tuning decision")
    for key in ("tau", "w_kg", "k_vec"):
        value = adopted.get(key)
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise _fail("protocol_not_frozen", f"retrieval/tuning.json has no numeric adopted.{key}")
    return tuning


def _freeze_retrieval(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    from wsi_ai.evaluation.rag_config import RagFrozen

    rv = _rv()
    existing = _existing_frozen(ctx)
    if existing is not None and existing.joint is not None:
        raise _fail("protocol_changed", "the freeze file already has a joint block; the retrieval block cannot change after the joint freeze")
    tuning = _read_tuning(ctx)
    manifest = rv._manifest_of(ctx, rv._pinned_index_id(ctx, None))
    challenger = tuning.get("challenger") or {}
    expected_index = challenger.get("index_id") if challenger.get("decision") == "adopt" else tuning.get("index_id")
    if manifest.index_id != expected_index:
        raise _fail(
            "config_drift",
            f"the live index is {manifest.index_id} but the dev tuning decided over {expected_index}; "
            "activate the adopted index (or tune again over the live one) before the freeze",
        )
    adopted = tuning["adopted"]
    tuned = {"tau": float(adopted["tau"]), "w_kg": float(adopted["w_kg"]), "k_vec": int(adopted["k_vec"])}
    rcfg, payload = _rcfg_block(manifest, _hybrid_config(tuned))
    block = {
        "rcfg": rcfg,
        "rcfg_payload": _json_payload(payload),
        "tuned_params": tuned,
        "embedder": {"model": manifest.embedder["model"], "digest": manifest.embedder["digest"]},
        "frozen_at": _now(),
    }
    result: dict[str, Any] = {"stage": "retrieval", "check": bool(args.check), "written": False, "candidate": block}
    if not args.check:
        _write(ctx, RagFrozen.model_validate({"schema": "eval-protocol-rag-frozen/1.0", "retrieval": block}), result)
    return result


# --------------------------------------------------------------------------- stage joint
def _require_no_test_access(ctx: Any) -> None:
    """Refuse (``test_access_refused``) when any ``rag_gold_v1`` or ``safety_v1`` lock file shows an access (D-32, T-17-12-02)."""
    for name in LOCK_NAMES:
        folder = ctx.resolved.eval_locks_dir / name
        for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
            count = _read_json(path, f"a {name} lock file").get("access_count", 0)
            if isinstance(count, int) and count > 0:
                raise _fail(
                    "test_access_refused",
                    f"the {name} lock already shows {count} access(es); the joint freeze must precede every test run, so it cannot be taken now",
                )


def _dev_thresholds(ctx: Any) -> dict[str, Any]:
    path = ctx.run.run_dir / "generation" / "metrics.json"
    if not path.is_file():
        raise _fail("upstream_missing", "generation/metrics.json is missing from the run; run score-generation --split dev first")
    metrics = _read_json(path, "generation/metrics.json")
    _synthetic_guard(metrics, "generation/metrics.json", ctx)
    proposed = (metrics.get("language_adherence") or {}).get("thresholds_proposed")
    usable = isinstance(proposed, dict) and all(
        isinstance(proposed.get(key), int | float) and not isinstance(proposed.get(key), bool) for key in THRESHOLD_KEYS
    )
    if metrics.get("split") != "dev" or not usable:
        raise _fail(
            "upstream_missing",
            "generation/metrics.json holds no dev language_adherence.thresholds_proposed with t_vi and t_en; run score-generation --split dev",
        )
    return _json_payload(proposed)


def _generation_identity(ctx: Any) -> dict[str, Any]:
    """The gcfg keyword set from the live Phase 13 artefacts, built the way ``generate`` builds it (D-01)."""
    from wsi_ai.evaluation import rag_run

    from eval_rag_cmds import generation as gen

    rv = _rv()
    settings = gen._generation_settings(ctx)
    if ctx.dry_run:
        version = gen.SYNTHETIC_OLLAMA_VERSION
    else:
        with rv._mapped_errors():
            version = str(gen._make_provider(ctx, settings).verify_model().server_version)
    return rag_run.live_generation_identity(settings, ollama_version=version, knowledge_dir=ctx.resolved.knowledge_dir)


def _reason(args: argparse.Namespace) -> str | None:
    reason = args.rcfg_changed_reason
    if reason is not None and len("".join(reason.split())) < MIN_REASON_CHARS:
        raise _usage(f"--rcfg-changed-reason needs at least {MIN_REASON_CHARS} non-space characters")
    return reason


def _freeze_joint(ctx: Any, args: argparse.Namespace) -> dict[str, Any]:
    from wsi_ai.evaluation import rag_run
    from wsi_ai.evaluation.rag_config import RagFrozen
    from wsi_ai.evaluation.safety_suite import suite_sha256

    from eval_rag_cmds.annotate import record_deviation

    rv = _rv()
    reason = _reason(args)
    _require_no_test_access(ctx)
    existing = _existing_frozen(ctx)
    if existing is None or existing.retrieval is None:
        raise _fail("protocol_not_frozen", "the freeze file has no retrieval block yet; run freeze --stage retrieval and commit it first")
    rag_run.require_committed(ctx.resolved.frozen, what="freeze file")
    retrieval = existing.retrieval

    manifest = rv._manifest_of(ctx, rv._pinned_index_id(ctx, existing))  # the index the test commands will open
    rcfg, rcfg_payload = _rcfg_block(manifest, _hybrid_config(retrieval.tuned_params))
    changed = rcfg != retrieval.rcfg
    if changed and reason is None:
        raise _fail(
            "config_drift",
            f"the live rcfg {rcfg} differs from the retrieval freeze {retrieval.rcfg}; "
            "give --rcfg-changed-reason to freeze the live configuration and record the deviation",
        )
    thresholds = _dev_thresholds(ctx)
    generation = _generation_identity(ctx)
    identity = {
        "index_id": rcfg_payload["index_id"],
        "vectors_id": rcfg_payload["vectors_id"],
        "corpus_version": rcfg_payload["corpus_version"],
        "kg_version": rcfg_payload["kg_version"],
        "embedder": rcfg_payload["embedder"],
        "qf_version": rcfg_payload["qf_version"],
        "retriever_version": rcfg_payload["retriever_version"],
        "retriever_config": rcfg_payload["retriever_config"],
    }
    sha = suite_sha256(ctx.resolved.safety_suite)
    fingerprints = rag_run.compute_fingerprints(rcfg_identity=identity, generation=generation, suite_sha256=sha)
    if fingerprints["rcfg"] != rcfg:
        raise _fail("internal", "the joint rcfg differs from the live rcfg of the same configuration")
    gcfg_payload = rag_run.gcfg_payload(rcfg, **generation)
    block = {
        "rcfg": rcfg,
        "gcfg": fingerprints["gcfg"],
        "scfg": fingerprints["scfg"],
        "gcfg_payload": _json_payload(gcfg_payload),
        "scfg_payload": rag_run.scfg_payload(fingerprints["gcfg"], suite_sha256=sha),
        "language_adherence_thresholds": thresholds,
        "rcfg_changed_reason": reason if changed else None,
        "frozen_at": _now(),
    }
    result: dict[str, Any] = {
        "stage": "joint",
        "check": bool(args.check),
        "written": False,
        "rcfg_changed": changed,
        "candidate": block,
    }
    if not args.check:
        document = {"schema": "eval-protocol-rag-frozen/1.0", "retrieval": existing.retrieval.model_dump(mode="json"), "joint": block}
        _write(ctx, RagFrozen.model_validate(document), result)
        if changed:
            record_deviation(
                ctx.run.run_dir,
                {"deviation": "rcfg_changed_after_retrieval_freeze", "reason": reason, "retrieval_rcfg": retrieval.rcfg, "joint_rcfg": rcfg},
            )
    return result


# --------------------------------------------------------------------------- command
def _write(ctx: Any, frozen: Any, result: dict[str, Any]) -> None:
    from wsi_ai.evaluation.rag_config import write_rag_frozen

    result["sha256"] = write_rag_frozen(ctx.resolved.frozen, frozen)
    result["written"] = True


def cmd_freeze(args: argparse.Namespace) -> int:
    """Write the retrieval or joint block of experiments/configs/eval_protocol_rag.frozen.json (never runs git; commit the file afterwards).

    --stage retrieval records the dev tuning decision (retrieval/tuning.json: all_judged true, adopted tau, w_kg, k_vec) with the live
    rcfg. --stage joint refuses once any held-out lock shows an access, recomputes the live rcfg and requires it to equal the
    retrieval freeze unless --rcfg-changed-reason is given (recorded as a deviation), and fixes gcfg, scfg and the dev language-
    adherence thresholds of generation/metrics.json. Both need the committed protocol and a ragdev run; --check prints the candidate
    block and writes nothing.
    """
    from wsi_ai.evaluation.rag_run import require_committed

    ctx = load_context(args, need_run=True)
    assert ctx.run is not None
    if ctx.run.kind != "ragdev":
        raise _usage("freeze takes the dev run (kind ragdev), not a test campaign run")
    if args.rcfg_changed_reason is not None and args.stage != "joint":
        raise _usage("--rcfg-changed-reason belongs to --stage joint")
    require_committed(ctx.resolved.protocol, what="protocol")
    result = _freeze_retrieval(ctx, args) if args.stage == "retrieval" else _freeze_joint(ctx, args)
    result["frozen"] = str(ctx.resolved.frozen)
    emit_json(result)
    return 0
