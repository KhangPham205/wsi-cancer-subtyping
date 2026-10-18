"""Knowledge source registry CLI (KB-01, KB-02).

Never runs at app start or at request time: it is a curator/CI tool that validates
the git-tracked ``knowledge/`` tree and lists its sources. Heavy work (fetch, build)
runs only in the later sub-commands; this module stays light (stdlib plus the
API-safe ``errors``/``settings``/``registry`` helpers, and ``fetch`` for the
operator-only acquisition commands, which app code must never import).

Exit codes (D-06): 0 ok; 2 usage, validation or refusal (``registry_invalid``,
``config_invalid``/``path_relative``, ``usage``); 3 integrity; 4 runtime
unavailable; 5 internal error. Stdout carries exactly one JSON object
``{ok, command, error{code, reason, message} | null, paths{…absolute}, …}``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from wsi_ai.knowledge import errors, registry
from wsi_ai.knowledge import fetch as fetch_mod
from wsi_ai.knowledge._fsio import ensure_within
from wsi_ai.knowledge.errors import ConfigError, RawIntegrityError, RegistryError, RegistryIssue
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
    """The ``sources`` parser: ``validate``, ``list``, ``pin`` and ``verify``."""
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

    pin = sub.add_parser("pin", help="pin a staged fetch as an immutable raw version")
    pin.add_argument("--source-id", required=True, help="registry source_id to pin")
    pin.add_argument("--pinned-by", required=True, help="curator name recorded in the lock")
    pin.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD (D-05)",
    )
    pin.add_argument(
        "--allow-fixtures",
        action="store_true",
        help="allow fixture sources in the tree (R-32)",
    )
    # One mutex option today; Task 2 adds --manual and --from-repo beside it.
    pin_source = pin.add_mutually_exclusive_group(required=True)
    pin_source.add_argument(
        "--from-staging",
        metavar="TS",
        default=None,
        help="staging timestamp (staging/<source_id>/<TS>/) to promote",
    )

    verify = sub.add_parser("verify", help="re-hash pinned raw files against the lock")
    verify.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD (D-05)",
    )
    verify.add_argument(
        "--raw-dir",
        action="append",
        default=None,
        help="raw root to check (repeatable, first match wins; default knowledge_data_dir/raw)",
    )
    verify.add_argument(
        "--source-id",
        default=None,
        help="only verify this source_id",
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


#: Staging timestamps are UTC ``YYYY-MM-DDTHHMMSSZ`` (see ``Fetcher.stage``).
_STAGING_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{6}Z$")

_FETCH_JSON_NAME = "fetch.json"


def _read_staged_fetch(
    knowledge_data_dir: Path, source_id: str, ts: str
) -> fetch_mod.StagedFetch:
    """Read back one staged fetch (the ``pin --from-staging`` source).

    The ``TS`` names ``staging/<source_id>/<TS>/`` under the (absolute) data dir;
    the directory must hold exactly one payload file beside ``fetch.json``.
    """
    if _STAGING_TS_RE.fullmatch(ts) is None:
        raise ConfigError("staging timestamp must be YYYY-MM-DDTHHMMSSZ", reason="invalid_value")
    root = ensure_within(knowledge_data_dir, knowledge_data_dir / "staging")
    staging_dir = ensure_within(root, root / source_id / ts)
    record_path = staging_dir / _FETCH_JSON_NAME
    try:
        record = json.loads(record_path.read_bytes())
    except (OSError, ValueError):
        raise ConfigError("staged fetch is missing or unreadable", reason="invalid_value") from None
    if not isinstance(record, dict):
        raise ConfigError("staged fetch record is not an object", reason="invalid_value")
    payloads = sorted(
        p.name
        for p in staging_dir.iterdir()
        if p.is_file() and not p.is_symlink() and p.name != _FETCH_JSON_NAME
    )
    if len(payloads) != 1:
        raise ConfigError("staged fetch holds no single payload file", reason="invalid_value")
    return fetch_mod.StagedFetch(
        source_id=source_id,
        ts=ts,
        staging_dir=staging_dir,
        file_name=payloads[0],
        sha256=str(record.get("sha256")),
        bytes=int(record.get("bytes") or 0),
        fetch_json=record,
    )


def _cmd_pin(args: argparse.Namespace) -> dict[str, Any]:
    settings = KnowledgeSettings.from_env()
    if args.knowledge_dir is not None:
        knowledge_dir = resolve_dir_flag(args.knowledge_dir)
    else:
        knowledge_dir = settings.knowledge_dir
    raw_root = settings.knowledge_data_dir / "raw"
    allow_fixtures = bool(args.allow_fixtures)
    if args.from_staging is not None:
        staged = _read_staged_fetch(settings.knowledge_data_dir, args.source_id, args.from_staging)
        record = staged.fetch_json
        pin = fetch_mod.pin_file(
            knowledge_dir,
            args.source_id,
            staged.staging_dir / staged.file_name,
            method=str(record.get("method")),
            pinned_by=args.pinned_by,
            retrieved_at=str(record.get("retrieved_at")),
            raw_root=raw_root,
            staged_fetch=staged,
            allow_fixtures=allow_fixtures,
        )
        paths: dict[str, Path] = {
            "knowledge_dir": knowledge_dir,
            "raw_dir": raw_root,
            "staging_dir": staged.staging_dir,
        }
    else:  # pragma: no cover - Task 2 adds --manual and --from-repo
        raise ConfigError("pin needs --from-staging", reason="invalid_value")
    return {
        "paths": paths,
        "source_id": args.source_id,
        "pin": pin.model_dump(),
    }


def _cmd_verify(args: argparse.Namespace) -> dict[str, Any]:
    settings = KnowledgeSettings.from_env()
    if args.knowledge_dir is not None:
        knowledge_dir = resolve_dir_flag(args.knowledge_dir)
    else:
        knowledge_dir = settings.knowledge_dir
    if args.raw_dir:
        raw_dirs = [resolve_dir_flag(value) for value in args.raw_dir]
    else:
        raw_dirs = [settings.knowledge_data_dir / "raw"]
    checks = fetch_mod.verify_pins(knowledge_dir, raw_dirs, source_id=args.source_id)
    extra: dict[str, Any] = {
        "paths": {"knowledge_dir": knowledge_dir, "raw_dir": raw_dirs[0]},
        "raw_dirs": [str(path) for path in raw_dirs],
        "checks": [check._asdict() for check in checks],
    }
    failures = [check for check in checks if not check.ok]
    if failures:
        first = failures[0]
        exc = RawIntegrityError(
            f"{len(failures)} pinned raw file(s) failed verification",
            reason=first.reason or "raw_sha_mismatch",
        )
        exc.payload_extra = extra  # type: ignore[attr-defined]
        raise exc
    return extra


_COMMANDS = {"validate": _cmd_validate, "list": _cmd_list, "pin": _cmd_pin, "verify": _cmd_verify}


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: parse *argv* and run the sub-command through ``errors.run_cli``."""
    args = build_parser().parse_args(argv)
    command = f"sources {args.command}"
    return errors.run_cli(command, lambda: _COMMANDS[args.command](args))


if __name__ == "__main__":
    raise SystemExit(main())
