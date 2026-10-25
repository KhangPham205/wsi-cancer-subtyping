"""``init`` and ``preflight``: the run directory and the precondition check of a Phase 17 campaign (17-09; D-07, D-11).

* ``init --kind ragdev|rag`` creates ``<runs>/<YYYYMMDD-HHMM>_<kind>_<cfgsha8>/`` through ``RagEvalRun.create``, writes
  ``run_manifest.json`` with status ``running`` and prints ``{"run_dir", "run_id"}`` on stdout. ``--kind rag`` (the test
  campaign) is refused with ``protocol_not_frozen`` until ``eval_protocol_rag.frozen.json`` is committed with a joint block
  (D-07, D-21, XR-18), so no ``*_rag_*`` campaign directory can exist before the joint freeze.
* ``preflight --run R --stage S [--split dev|test]``: see :func:`cmd_preflight`.

Top-level imports stay on the standard library and ``eval_rag_cmds._common``; the ``wsi_ai`` imports are inside the handlers.
"""

from __future__ import annotations

import argparse

from eval_rag_cmds._common import EvalContext, add_common_args, emit_json, load_context

KINDS = ("ragdev", "rag")
STAGES = ("retrieval", "generation", "judge", "nli", "safety", "audit", "systems")
SPLITS = ("dev", "test")


def register(subparsers: argparse._SubParsersAction) -> None:
    """Register ``init`` and ``preflight`` on the dispatcher."""
    init = subparsers.add_parser(
        "init",
        help="create a run directory and its manifest",
        description=cmd_init.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    init.add_argument("--kind", choices=KINDS, required=True, help="ragdev: development runs; rag: the test campaign")
    add_common_args(init, run="none")
    init.set_defaults(handler=cmd_init)

    preflight = subparsers.add_parser(
        "preflight",
        help="check the preconditions of a stage and record the machine state",
        description=cmd_preflight.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    preflight.add_argument("--stage", choices=STAGES, required=True)
    preflight.add_argument("--split", choices=SPLITS, default="dev", help="test also requires the committed joint freeze")
    add_common_args(preflight)
    preflight.set_defaults(handler=cmd_preflight)


def _require_joint_freeze(ctx: EvalContext) -> None:
    """Refuse ``init --kind rag`` unless the protocol and a freeze file with a joint block are committed (D-07, D-21, XR-18)."""
    from wsi_ai.evaluation.rag_config import load_rag_frozen
    from wsi_ai.evaluation.rag_run import EvalError, require_committed

    require_committed(ctx.resolved.protocol, what="protocol")
    frozen = load_rag_frozen(ctx.resolved.frozen).frozen
    if frozen.joint is None:
        raise EvalError(
            "protocol_not_frozen",
            "the freeze file has no joint block yet; the test campaign starts only after the joint freeze",
        )
    require_committed(ctx.resolved.frozen, what="freeze file")


def cmd_init(args: argparse.Namespace) -> int:
    """Create a run directory and its manifest, print {run_dir, run_id}.

    The manifest starts with status ``running``. Its honesty level is SYNTHETIC-TESTED for a dry run and IMPLEMENTED
    otherwise: nothing has been measured yet, so nothing is claimed as REAL-VERIFIED.
    """
    from wsi_ai.evaluation.rag_run import RagEvalRun

    ctx = load_context(args)
    if args.kind == "rag":
        _require_joint_freeze(ctx)
    run = RagEvalRun.create(args.kind, loaded=ctx.loaded, resolved=ctx.resolved)
    run.write_manifest(
        honesty_level="SYNTHETIC-TESTED" if ctx.dry_run else "IMPLEMENTED",
        status="running",
        extra={"dry_run": ctx.dry_run},
    )
    emit_json({"run_dir": str(run.run_dir), "run_id": run.run_id})
    return 0


def cmd_preflight(args: argparse.Namespace) -> int:
    """Check the preconditions of one stage and write preflight.json (implemented by Task 2 of plan 17-09)."""
    from wsi_ai.evaluation.rag_run import EvalError

    load_context(args, need_run=True)
    raise EvalError("internal", "preflight is not implemented yet (plan 17-09 task 2)")
