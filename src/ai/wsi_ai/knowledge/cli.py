"""Knowledge umbrella CLI (KB-01, KB-02, KB-03).

Never runs at app start or at request time: it groups the curator/CI tools
(``sources``, ``normalize`` and ``kg``; ``index`` arrives in a later plan)
behind one entry point. Each group delegates to its own module's ``main`` — one
implementation, so ``python -m wsi_ai.knowledge.cli sources validate …`` prints
the same JSON as ``python -m wsi_ai.knowledge.sources validate …``.

Exit codes (D-06): 0 ok; 2 usage, validation or refusal; 3 integrity; 4 runtime
unavailable; 5 internal error. Stdout carries exactly one JSON object.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Any

from wsi_ai.knowledge import kg as kg_mod
from wsi_ai.knowledge import sources
from wsi_ai.knowledge.normalizers import run as normalize_run


class _Parser(argparse.ArgumentParser):
    """An argparse parser whose usage errors are one stdout JSON object, exit 2."""

    def error(self, message: str) -> Any:
        payload = {
            "ok": False,
            "command": "cli",
            "error": {"code": "usage", "reason": None, "message": message},
            "paths": {},
        }
        sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    """The umbrella parser: the ``sources`` and ``normalize`` groups."""
    parser = _Parser(
        prog="python -m wsi_ai.knowledge.cli",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="group", required=True)
    src = sub.add_parser("sources", help="registry commands (validate, list)")
    src.add_argument(
        "sources_args",
        nargs=argparse.REMAINDER,
        help="arguments for wsi_ai.knowledge.sources",
    )
    nrm = sub.add_parser("normalize", help="normalise pinned raw sources (verify, parse, screen)")
    normalize_run.add_normalize_flags(nrm)
    kgp = sub.add_parser("kg", help="knowledge-graph commands (validate, find-quote)")
    kg_mod.add_kg_commands(kgp.add_subparsers(dest="command", required=True))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: delegate each group to its module's ``main``."""
    args = build_parser().parse_args(argv)
    if args.group == "sources":
        return sources.main(args.sources_args)
    if args.group == "normalize":
        from wsi_ai.knowledge.errors import run_cli as _run_cli

        return _run_cli("normalize", lambda: normalize_run.normalize_from_namespace(args))
    if args.group == "kg":
        return kg_mod.run_kg_command(args)
    raise AssertionError("unreachable")  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
