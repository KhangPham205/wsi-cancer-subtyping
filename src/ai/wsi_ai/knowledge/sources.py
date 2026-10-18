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
from wsi_ai.knowledge.errors import RegistryError, RegistryIssue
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
    """The ``sources`` parser: ``validate`` and ``list``."""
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

    listing = sub.add_parser("list", help="list registry sources sorted by source_id")
    listing.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD (D-05)",
    )
    listing.add_argument(
        "--status",
        default=None,
        choices=list(registry.STATUSES),
        help="only sources with this status",
    )
    listing.add_argument(
        "--allow-fixtures",
        action="store_true",
        help="allow fixture sources in the tree (R-32)",
    )
    return parser


def _issue_dicts(issues: Sequence[RegistryIssue]) -> list[dict[str, Any]]:
    return [
        {"code": i.code, "source_id": i.source_id, "detail": i.detail} for i in issues
    ]


def _guard_dicts(issues: Sequence[Any]) -> list[dict[str, Any]]:
    return [
        {"code": i.code, "relpath": i.relpath, "key_path": i.key_path, "length": i.length}
        for i in issues
    ]


def _counts_for(knowledge_dir: Path, *, allow_fixtures: bool) -> dict[str, int]:
    """Sources by status; ``{}`` when the tree does not load."""
    try:
        loaded = registry.load_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    except RegistryError:
        return {}
    return dict(sorted(Counter(e.status for e in loaded.entries).items()))


def _firstparty_files_for(knowledge_dir: Path, *, allow_fixtures: bool) -> frozenset[str]:
    """The ``repo_file`` values of first-party entries; empty when unloadable."""
    try:
        loaded = registry.load_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    except RegistryError:
        return frozenset()
    return frozenset(
        e.repo_file for e in loaded.entries if e.first_party and e.repo_file
    )


def _glossary_summary(
    knowledge_dir: Path,
) -> tuple[Any, list[RegistryIssue]]:
    """The ``glossary`` summary field and its issues (``"absent"`` when missing)."""
    from wsi_ai.knowledge import glossary as glossary_mod

    target = knowledge_dir / "glossary" / "nsclc_terms.en-vi.yaml"
    if not target.is_file():
        return "absent", []
    try:
        glossary_mod.load_glossary_file(target)
    except RegistryError as exc:
        return _issue_dicts(exc.issues), list(exc.issues)
    return "ok", []


def _kg_summary(
    knowledge_dir: Path, *, allow_fixtures: bool
) -> tuple[Any, list[RegistryIssue]]:
    """The ``kg`` summary field via a lazy ``wsi_ai.knowledge.kg`` lookup (D-17).

    Returns ``"not_available"`` when the module is absent or exposes no
    ``validate_kg_tree`` (11-19 adds KG validation without editing this module).
    """
    import importlib
    import importlib.util

    if importlib.util.find_spec("wsi_ai.knowledge.kg") is None:
        return "not_available", []
    try:
        module = importlib.import_module("wsi_ai.knowledge.kg")
    except ImportError:
        return "not_available", []
    validate = getattr(module, "validate_kg_tree", None)
    if validate is None:
        return "not_available", []
    try:
        loaded = registry.load_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    except RegistryError:
        return "not_available", []
    try:
        kg_issues = list(validate(knowledge_dir, loaded))
    except RegistryError as exc:
        return _issue_dicts(exc.issues), list(exc.issues)
    if kg_issues:
        return _issue_dicts(kg_issues), list(kg_issues)
    return "ok", []


def _cmd_validate(args: argparse.Namespace) -> dict[str, Any]:
    if args.knowledge_dir is not None:
        knowledge_dir = resolve_dir_flag(args.knowledge_dir)
    else:
        knowledge_dir = KnowledgeSettings.from_env().knowledge_dir
    allow_fixtures = bool(args.allow_fixtures)
    issues = registry.validate_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    from wsi_ai.knowledge import guards as guards_mod

    guard_issues = guards_mod.scan_knowledge_tree(
        knowledge_dir,
        firstparty_files=_firstparty_files_for(knowledge_dir, allow_fixtures=allow_fixtures),
    )
    glossary_summary, glossary_issues = _glossary_summary(knowledge_dir)
    kg_summary, kg_issues = _kg_summary(knowledge_dir, allow_fixtures=allow_fixtures)
    extra: dict[str, Any] = {
        "paths": {"knowledge_dir": knowledge_dir},
        "issues": _issue_dicts(issues),
        "guard_issues": _guard_dicts(guard_issues),
        "glossary": glossary_summary,
        "kg": kg_summary,
        "counts": _counts_for(knowledge_dir, allow_fixtures=allow_fixtures),
    }
    if issues or guard_issues or glossary_issues or kg_issues:
        exc = RegistryError(issues)
        exc.payload_extra = extra  # type: ignore[attr-defined]
        raise exc
    return extra


def _cmd_list(args: argparse.Namespace) -> dict[str, Any]:
    if args.knowledge_dir is not None:
        knowledge_dir = resolve_dir_flag(args.knowledge_dir)
    else:
        knowledge_dir = KnowledgeSettings.from_env().knowledge_dir
    allow_fixtures = bool(args.allow_fixtures)
    loaded = registry.load_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    entries = []
    for entry in sorted(loaded.entries, key=lambda e: e.source_id):
        if args.status is not None and entry.status != args.status:
            continue
        entries.append(
            {
                "source_id": entry.source_id,
                "status": entry.status,
                "format": entry.format,
                "acquisition": entry.acquisition,
                "licence_id": entry.licence.id,
                "language": entry.language,
            }
        )
    return {"paths": {"knowledge_dir": knowledge_dir}, "entries": entries}


_COMMANDS = {"validate": _cmd_validate, "list": _cmd_list}


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: parse *argv* and run the sub-command through ``errors.run_cli``."""
    args = build_parser().parse_args(argv)
    command = f"sources {args.command}"
    return errors.run_cli(command, lambda: _COMMANDS[args.command](args))


if __name__ == "__main__":
    raise SystemExit(main())
