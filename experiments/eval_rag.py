"""Phase 17 RAG / safety evaluation CLI: a thin dispatcher over the command modules of ``eval_rag_cmds`` (17-09; D-11).

::

    python experiments/eval_rag.py init --kind ragdev|rag
    python experiments/eval_rag.py preflight --run DIR --stage retrieval|generation|judge|nli|safety|audit|systems [--split dev|test]

Every command except ``init`` (which creates its run directory) takes ``--run DIR``: a run id, an absolute path or a
CWD-relative path that is resolved at once and refused outside ``experiments/runs/``. Every command also takes
``--config`` (default ``experiments/configs/eval_rag_v1.yaml`` against the repository root) and ``--allow-synthetic-dry-run``
(the synthetic tests; SYNTHETIC-TESTED, never publishable). A command refuses to start with ``synthetic_refused`` when
``WSI_ALLOW_SYNTHETIC_CORPUS`` is set and the dry-run flag is absent.

Registry (D-11): every module of ``eval_rag_cmds`` whose name does not start with ``_`` is imported by
:func:`build_parser` and asked to ``register(subparsers)``. A new command is a new module; this file is never edited.
Command modules import only the standard library and ``eval_rag_cmds._common`` at the top and do heavy imports (torch,
qdrant_client, ``wsi_ai.generation``, ``wsi_ai.retrieval``) inside their handlers.

Errors go to stderr as one JSON line ``{"error", "message"}``; results go to stdout as JSON. Exit codes:

====  =====================================================================================================
0     ok
2     guard refusal: protocol_not_frozen, protocol_changed, config_drift, test_access_refused, test_slide_refused,
      synthetic_refused, gold_span_stale, unjudged_pool, too_early_for_round2, path_outside_repo, no_trained_model (and usage errors)
3     release-blocking audit: provenance_errors, index_registry_errors, kg_structural_errors,
      filter_parity_mismatch, fixture_leak
4     runtime missing: nli_runtime_missing, evaluator_missing, evaluator_digest_mismatch, llm_unavailable,
      llm_model_missing, index_unavailable, upstream_missing
5     insufficient_memory, gpu_busy
6     internal
====  =====================================================================================================
"""

from __future__ import annotations

import argparse
import importlib
import pkgutil
import sys
import warnings
from collections.abc import Sequence
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:  # run as a script, sys.path[0] already is this directory; imported, it may not be
    sys.path.insert(0, str(_HERE))

# Phase 11-13 pydantic models name a field ``schema``; pydantic warns about it on import. The stderr of this CLI is one JSON
# line per refusal (D-11), so that one known import-time warning is silenced here; every other warning still shows.
warnings.filterwarnings("ignore", message=r'Field name "schema" in ".*" shadows an attribute in parent', category=UserWarning)

import eval_rag_cmds
from eval_rag_cmds._common import JsonArgumentParser, run_command


def command_module_names() -> list[str]:
    """The discovered command modules: every non-underscore module of ``eval_rag_cmds``, sorted by name."""
    return sorted(info.name for info in pkgutil.iter_modules(eval_rag_cmds.__path__) if not info.name.startswith("_"))


def build_parser() -> argparse.ArgumentParser:
    """The dispatcher parser: one subparser per command registered by a discovered module."""
    parser = JsonArgumentParser(
        prog="eval_rag.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    for name in command_module_names():
        module = importlib.import_module(f"{eval_rag_cmds.__name__}.{name}")
        module.register(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: parse, run the command handler through :func:`run_command`, return its D-11 exit code."""
    args = build_parser().parse_args(argv)
    return run_command(args.handler, args)


if __name__ == "__main__":
    raise SystemExit(main())
