"""Knowledge source registry CLI (KB-01, KB-02).

Never runs at app start or at request time: it is a curator/CI tool that validates
the git-tracked ``knowledge/`` tree and lists its sources. Heavy work (fetch, build)
runs only in the later sub-commands; this module stays light (stdlib plus the
API-safe ``errors``/``settings``/``registry`` helpers).

Exit codes (D-06): 0 ok; 2 usage, validation or refusal (``registry_invalid``,
``config_invalid``/``path_relative``, ``usage``); 3 integrity; 4 runtime
unavailable; 5 internal error. Stdout carries exactly one JSON object
``{ok, command, error{code, reason, message} | null, paths{…absolute}, …}``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from wsi_ai.knowledge import errors, registry
from wsi_ai.knowledge.errors import RegistryError
from wsi_ai.knowledge.settings import KnowledgeSettings, resolve_dir_flag

COMMAND = "sources validate"


class _Parser(argparse.ArgumentParser):
    """An argparse parser whose usage errors are one stdout JSON object, exit 2."""

    def error(self, message: str) -> Any:
        payload = {
            "ok": False,
            "command": "sources",
            "error": {"code": "usage", "reason": None, "message": message},
            "paths": {},
        }
        sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    """The ``sources`` parser: ``validate`` (``list`` arrives in Task 3)."""
    parser = _Parser(
        prog="python -m wsi_ai.knowledge.sources",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate", help="validate the knowledge tree (registry)")
    validate.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD (D-05)",
    )
    validate.add_argument(
        "--allow-fixtures",
        action="store_true",
        help="allow fixture sources in the tree (R-32)",
    )
    return parser


def _issue_dicts(issues: Sequence[registry.RegistryIssue]) -> list[dict[str, Any]]:
    return [
        {"code": i.code, "source_id": i.source_id, "detail": i.detail} for i in issues
    ]


def _counts_for(knowledge_dir: Path, *, allow_fixtures: bool) -> dict[str, int]:
    """Sources by status; ``{}`` when the tree does not load."""
    try:
        loaded = registry.load_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    except RegistryError:
        return {}
    return dict(sorted(Counter(e.status for e in loaded.entries).items()))


def _cmd_validate(args: argparse.Namespace) -> dict[str, Any]:
    if args.knowledge_dir is not None:
        knowledge_dir = resolve_dir_flag(args.knowledge_dir)
    else:
        knowledge_dir = KnowledgeSettings.from_env().knowledge_dir
    allow_fixtures = bool(args.allow_fixtures)
    issues = registry.validate_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    extra: dict[str, Any] = {
        "paths": {"knowledge_dir": knowledge_dir},
        "issues": _issue_dicts(issues),
        # Task 2 fills these; placeholders keep the D-17 summary shape stable.
        "guard_issues": [],
        "glossary": "absent",
        "kg": "not_available",
        "counts": _counts_for(knowledge_dir, allow_fixtures=allow_fixtures),
    }
    if issues:
        exc = RegistryError(issues)
        exc.payload_extra = extra  # type: ignore[attr-defined]
        raise exc
    return extra


_COMMANDS = {"validate": _cmd_validate}


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: parse *argv* and run the sub-command through ``errors.run_cli``."""
    args = build_parser().parse_args(argv)
    command = f"sources {args.command}"
    return errors.run_cli(command, lambda: _COMMANDS[args.command](args))


if __name__ == "__main__":
    raise SystemExit(main())
