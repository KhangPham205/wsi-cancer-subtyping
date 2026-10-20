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
import difflib
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx

from wsi_ai.knowledge import errors, registry
from wsi_ai.knowledge import fetch as fetch_mod
from wsi_ai.knowledge._fsio import ensure_within
from wsi_ai.knowledge.errors import (
    ConfigError,
    FetchError,
    KnowledgeError,
    RawIntegrityError,
    RegistryError,
    RegistryIssue,
)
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
    """The ``sources`` parser: ``validate``, ``list``, ``fetch``, ``pin``, ``check`` and ``verify``."""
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
    # Pin source: exactly one of staging promotion, a manual file, or a repo file.
    pin_source = pin.add_mutually_exclusive_group(required=True)
    pin_source.add_argument(
        "--from-staging",
        metavar="TS",
        default=None,
        help="staging timestamp (staging/<source_id>/<TS>/) to promote",
    )
    pin_source.add_argument(
        "--manual",
        action="store_true",
        help="pin a curator file (needs --file, --acquired-by, --retrieved-at)",
    )
    pin_source.add_argument(
        "--from-repo",
        action="store_true",
        help="pin the entry's repo_file (first-party entries only)",
    )
    pin.add_argument(
        "--file",
        default=None,
        help="curator file for --manual; the only CWD-relative flag, printed absolute",
    )
    pin.add_argument(
        "--acquired-by",
        default=None,
        help="curator name for --manual (recorded in the lock)",
    )
    pin.add_argument(
        "--retrieved-at",
        default=None,
        metavar="YYYY-MM-DD",
        help="acquisition date for --manual (stored as <date>T00:00:00Z)",
    )
    pin.add_argument(
        "--acquired-from-url",
        default=None,
        help="source URL for --manual (VN aggregator hosts are refused)",
    )
    pin.add_argument(
        "--original-file",
        default=None,
        help="pre-conversion file for --manual, hashed into original_sha256",
    )

    fetch = sub.add_parser("fetch", help="stage http/efetch/api sources (network)")
    fetch.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD (D-05)",
    )
    fetch.add_argument(
        "--allow-fixtures",
        action="store_true",
        help="allow fixture sources in the tree (R-32)",
    )
    fetch_source = fetch.add_mutually_exclusive_group(required=True)
    fetch_source.add_argument(
        "--source-id",
        default=None,
        help="fetch one source_id",
    )
    fetch_source.add_argument(
        "--all-auto",
        action="store_true",
        help="fetch every http/efetch/api source",
    )

    verify = sub.add_parser("verify", help="re-hash pinned raw files against the lock")
    verify.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD (D-05)",
    )
    verify.add_argument(
        "--allow-fixtures",
        action="store_true",
        help="allow fixture sources in the tree (R-32)",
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

    check = sub.add_parser(
        "check",
        help="report upstream changes/retractions without touching pins (network)",
    )
    check.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD (D-05)",
    )
    check.add_argument(
        "--allow-fixtures",
        action="store_true",
        help="allow fixture sources in the tree (R-32)",
    )
    check_scope = check.add_mutually_exclusive_group(required=False)
    check_scope.add_argument(
        "--source-id",
        default=None,
        help="check one source_id",
    )
    check_scope.add_argument(
        "--all",
        action="store_true",
        help="check every pinned, non-excluded source (default when --source-id is absent)",
    )
    check.add_argument(
        "--write-staging",
        action="store_true",
        help="stage fresh bytes for a changed http/efetch/api source (raw/, lock and registry stay untouched)",
    )

    diff = sub.add_parser(
        "diff",
        help="compare the pinned raw against staging/raw bytes via in-memory normalisation",
    )
    diff.add_argument("--source-id", required=True, help="registry source_id to compare")
    diff.add_argument(
        "--to",
        default=None,
        metavar="staging:<ts> | raw:<version>",
        help="right side: a staging ts or a raw version (default: latest staging)",
    )
    diff.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD (D-05)",
    )
    diff.add_argument(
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


def _call_pin_file(*args: Any, **kwargs: Any) -> Any:
    """Call :func:`fetch.pin_file`, attaching lock issues to the CLI payload.

    A V12 refusal carries ``lock_invalid``/``lock_host_mismatch`` issues; like
    ``validate`` (11-05), the pin command reports them structurally instead of
    hiding them in the message.
    """
    try:
        return fetch_mod.pin_file(*args, **kwargs)
    except RegistryError as exc:
        if getattr(exc, "payload_extra", None) is None:
            exc.payload_extra = {"issues": _issue_dicts(exc.issues)}  # type: ignore[attr-defined]
        raise


def _cmd_pin(args: argparse.Namespace) -> dict[str, Any]:
    settings = KnowledgeSettings.from_env()
    if args.knowledge_dir is not None:
        knowledge_dir = resolve_dir_flag(args.knowledge_dir)
    else:
        knowledge_dir = settings.knowledge_dir
    raw_root = settings.knowledge_data_dir / "raw"
    allow_fixtures = bool(args.allow_fixtures)
    if not args.manual and any(
        getattr(args, name) is not None
        for name in ("file", "acquired_by", "retrieved_at", "acquired_from_url", "original_file")
    ):
        raise ConfigError(
            "pin --file/--acquired-by/--retrieved-at/--acquired-from-url/--original-file need --manual",
            reason="invalid_value",
        )
    paths: dict[str, Path] = {"knowledge_dir": knowledge_dir, "raw_dir": raw_root}
    if args.from_staging is not None:
        staged = _read_staged_fetch(settings.knowledge_data_dir, args.source_id, args.from_staging)
        record = staged.fetch_json
        pin = _call_pin_file(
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
        paths["staging_dir"] = staged.staging_dir
    elif args.manual:
        for name in ("file", "acquired_by", "retrieved_at"):
            if getattr(args, name) is None:
                raise ConfigError(f"pin --manual needs --{name.replace('_', '-')}", reason="invalid_value")
        # Only --file is CWD-relative (D-17); --original-file resolves like a dir
        # flag against the repo root, so exactly one flag depends on the CWD.
        user_file = Path(args.file).expanduser()
        if not user_file.is_absolute():
            user_file = Path.cwd() / user_file
        original = (
            resolve_dir_flag(args.original_file) if args.original_file is not None else None
        )
        pin = _call_pin_file(
            knowledge_dir,
            args.source_id,
            user_file,
            method="manual",
            pinned_by=args.pinned_by,
            retrieved_at=args.retrieved_at,
            raw_root=raw_root,
            acquired_by=args.acquired_by,
            acquired_from_url=args.acquired_from_url,
            original_file=original,
            allow_fixtures=allow_fixtures,
        )
        paths["file"] = user_file
    elif args.from_repo:
        loaded = registry.load_registry(knowledge_dir, allow_fixtures=allow_fixtures)
        entry = loaded.get(args.source_id)
        if entry is None:
            raise RegistryError(
                [RegistryIssue("lock_invalid", None, f"/pins/{args.source_id}")]
            )
        if not entry.first_party or entry.repo_file is None:
            raise ConfigError(
                "pin --from-repo is for first-party repo_file entries only",
                reason="invalid_value",
            )
        repo_file = ensure_within(knowledge_dir, knowledge_dir / entry.repo_file)
        # Same-package time helper: the repo pin's retrieved_at is the pin moment.
        retrieved_iso = fetch_mod._pinned_at_iso(None)
        pin = _call_pin_file(
            knowledge_dir,
            args.source_id,
            repo_file,
            method="repo",
            pinned_by=args.pinned_by,
            retrieved_at=retrieved_iso,
            raw_root=raw_root,
            allow_fixtures=allow_fixtures,
        )
        paths["file"] = repo_file
    else:  # pragma: no cover - argparse requires one mutex option
        raise ConfigError("pin needs a source option", reason="invalid_value")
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
    checks = fetch_mod.verify_pins(
        knowledge_dir,
        raw_dirs,
        source_id=args.source_id,
        allow_fixtures=bool(args.allow_fixtures),
    )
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


def _jats_licence_url(staged: fetch_mod.StagedFetch) -> str | None:
    """The first licence URL of a staged JATS file, else None (best effort).

    ``_jats`` imports lxml lazily, but the ``rag-build`` extra may still be
    missing on a curator machine; any failure falls back to the registry URL.
    """
    try:
        from wsi_ai.knowledge import _jats

        body = (staged.staging_dir / staged.file_name).read_bytes()
        urls = _jats.jats_licence_urls(_jats.parse_jats_article(body))
    except Exception:  # noqa: BLE001 - enrichment only; the staged bytes stand
        return None
    return urls[0] if urls else None


def _bot_check(acquisition: str | None, ok: bool, reason: str | None) -> str:
    """The Q5 bot-check result for a fetch row (11-01 row Q5 = ``q5-keep``).

    ``pass`` means the HTML marker/title checks ran in ``fetch_http``;
    ``efetch``/``api`` have their own acceptance (JATS licence, bundle shape),
    so the bot check does not apply to them.
    """
    if ok:
        return "pass" if acquisition == "http" else "not_applicable"
    if reason == "unexpected_content":
        return "fail"
    return "not_checked"


def _fetch_row(
    entry: registry.SourceEntry,
    staged: fetch_mod.StagedFetch | None,
    *,
    error: dict[str, Any] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """One per-source fetch summary row (D-17 ``fetch`` output)."""
    licence_url = entry.licence.url
    if staged is not None and entry.acquisition == "efetch":
        licence_url = _jats_licence_url(staged) or licence_url
    return {
        "source_id": entry.source_id,
        "ok": staged is not None,
        "staging_ts": staged.ts if staged is not None else None,
        "sha256": staged.sha256 if staged is not None else None,
        "bytes": staged.bytes if staged is not None else None,
        "licence_url": licence_url,
        "licence_quote": entry.licence.verified_quote,
        "headers": dict(staged.fetch_json.get("headers") or {}) if staged is not None else None,
        "bot_check": _bot_check(entry.acquisition, staged is not None, reason),
        "error": error,
    }


#: A recorded per-source failure mapped back to an exception (highest exit wins).
_ERROR_BY_CODE: dict[str, type[KnowledgeError]] = {
    "fetch_failed": FetchError,
    "config_invalid": ConfigError,
}


def _outcome_error(outcome: fetch_mod.FetchOutcome) -> Exception:
    """The exception for a failed :class:`FetchOutcome`."""
    cls = _ERROR_BY_CODE.get(outcome.error_code or "")
    if cls is not None and (outcome.reason is None or outcome.reason in cls.REASONS):
        return cls(f"source {outcome.source_id} failed to fetch", reason=outcome.reason)
    return RuntimeError(f"source {outcome.source_id} failed to fetch")


def _cmd_fetch(
    args: argparse.Namespace, *, _transport: httpx.BaseTransport | None = None
) -> dict[str, Any]:
    """Stage sources over the network (the only online ``sources`` command).

    ``fetch --source-id X`` stages one source (a failure propagates with its own
    exit code); ``fetch --all-auto`` stages every ``http``/``efetch``/``api``
    source, still stages the rest when one fails, and exits with the highest
    failure code (4 for :class:`FetchError`) while listing every outcome.
    """
    settings = KnowledgeSettings.from_env()
    if args.knowledge_dir is not None:
        knowledge_dir = resolve_dir_flag(args.knowledge_dir)
    else:
        knowledge_dir = settings.knowledge_dir
    allow_fixtures = bool(args.allow_fixtures)
    loaded = registry.load_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    single = args.source_id is not None
    if single:
        entry = loaded.get(args.source_id)
        if entry is None:
            raise RegistryError([RegistryIssue("lock_invalid", None, f"/pins/{args.source_id}")])
        if entry.status == "excluded":
            raise ConfigError("entry is excluded", reason="invalid_value")
    fetcher = fetch_mod.Fetcher(settings, transport=_transport)
    try:
        if single:
            assert entry is not None  # narrowed above; keeps the flow explicit
            rows = [_fetch_row(entry, fetcher.fetch_source(entry))]
        else:
            outcomes = fetch_mod.fetch_all_auto(loaded, fetcher=fetcher)
            by_id = {item.source_id: item for item in loaded.entries}
            rows = []
            for outcome in outcomes:
                if outcome.ok and outcome.staged is not None:
                    rows.append(_fetch_row(by_id[outcome.source_id], outcome.staged))
                else:
                    rows.append(
                        _fetch_row(
                            by_id[outcome.source_id],
                            None,
                            error={"code": outcome.error_code, "reason": outcome.reason},
                            reason=outcome.reason,
                        )
                    )
    finally:
        fetcher.close()
    extra: dict[str, Any] = {
        "paths": {
            "knowledge_dir": knowledge_dir,
            "knowledge_data_dir": settings.knowledge_data_dir,
        },
        "sources": rows,
        "staged": sum(1 for row in rows if row["ok"]),
        "failed": sum(1 for row in rows if not row["ok"]),
    }
    if any(not row["ok"] for row in rows):
        assert not single  # single-source failures propagate with their own code
        worst = max(
            (_outcome_error(outcome) for outcome in outcomes if not outcome.ok),
            key=errors.exit_code_for,
        )
        worst.payload_extra = extra  # type: ignore[attr-defined]
        raise worst
    return extra


#: What "changed" means (RESEARCH Pitfall 5): documented in every check summary so
#: a curator never reads a re-review order into raw-byte churn.
CHANGED_NOTE = (
    "changed means different raw bytes upstream, not necessarily different content "
    "(e.g. cancer.gov Last-Modified churn); run `sources diff` to decide whether a "
    "re-review is needed."
)


def _cmd_check(
    args: argparse.Namespace, *, _transport: httpx.BaseTransport | None = None
) -> dict[str, Any]:
    """Report upstream states without modifying raw/, the lock or the registry (D-20).

    ``--source-id X`` checks one source; ``--all`` (or neither flag) checks every
    pinned, non-excluded source in ``source_id`` order.  Unpinned sources are
    listed under ``skipped_unpinned``, never checked.  With ``--write-staging`` a
    changed ``http``/``efetch``/``api`` source is staged like ``fetch``.
    """
    settings = KnowledgeSettings.from_env()
    if args.knowledge_dir is not None:
        knowledge_dir = resolve_dir_flag(args.knowledge_dir)
    else:
        knowledge_dir = settings.knowledge_dir
    allow_fixtures = bool(args.allow_fixtures)
    loaded = registry.load_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    if args.source_id is not None:
        wanted = [args.source_id]
    else:
        wanted = sorted(
            entry.source_id for entry in loaded.entries if entry.status != "excluded"
        )
    skipped = sorted(sid for sid in wanted if loaded.pin(sid) is None)
    ids = [sid for sid in wanted if loaded.pin(sid) is not None]
    if args.source_id is not None and not ids:
        raise RegistryError([RegistryIssue("lock_invalid", None, f"/pins/{args.source_id}")])
    fetcher = fetch_mod.Fetcher(settings, transport=_transport)
    try:
        results: dict[str, str] = {}
        details: dict[str, str] = {}
        staged: dict[str, str] = {}
        for sid in ids:
            outcome = fetch_mod.check_source(
                fetcher, loaded, sid, write_staging=bool(args.write_staging)
            )
            results[sid] = outcome.state
            details[sid] = outcome.detail
            if outcome.staged is not None:
                staged[sid] = outcome.staged.ts
    finally:
        fetcher.close()
    return {
        "paths": {
            "knowledge_dir": knowledge_dir,
            "knowledge_data_dir": settings.knowledge_data_dir,
        },
        "results": results,
        "details": details,
        "staged": staged,
        "skipped_unpinned": skipped,
        "note": CHANGED_NOTE,
    }


_COMMANDS = {"validate": _cmd_validate, "list": _cmd_list, "pin": _cmd_pin, "verify": _cmd_verify}


def _section_texts(doc: Any) -> dict[str, str]:
    """Kept block texts grouped by joined section path (the ratio basis)."""
    from wsi_ai.knowledge.normalizers.sections import PATH_JOINER

    if doc is None:  # dry-run side with nothing kept: no kept text anywhere
        return {}
    groups: dict[str, list[str]] = {}
    for block in doc.blocks:
        key = PATH_JOINER.join(block.section_path)
        groups.setdefault(key, []).append(block.text)
    return {key: "\n\n".join(texts) for key, texts in groups.items()}


def _normalize_side(
    entry: registry.SourceEntry, raw: bytes, *, source_sha256: str
) -> tuple[Any, set[str], list[str]]:
    """Normalise one diff side in memory; return ``(result, licence_urls, headings)``.

    Licence URLs come from the raw bytes (fail-closed JATS parse).  When a JATS
    side's set no longer contains the registry URL — the licence swap ``diff``
    exists to surface — the side is normalised against an in-memory entry copy
    pointed at its own first URL, so the report shows what the change would do.
    Anything still mismatching (e.g. an extra CC licence) raises as usual, and
    nothing is ever written.
    """
    from wsi_ai.knowledge import _jats
    from wsi_ai.knowledge.normalizers import run as run_mod
    from wsi_ai.knowledge.normalizers.sections import PATH_JOINER

    licence_urls: set[str] = set()
    use_entry = entry
    if entry.format == "jats_xml":
        try:
            licence_urls = set(_jats.jats_licence_urls(_jats.parse_jats_article(raw)))
        except fetch_mod.FetchError:
            licence_urls = set()
        reviewed = (
            str(entry.licence.url).rstrip("/").replace("http://", "https://")
            if entry.licence.url is not None
            else None
        )
        if licence_urls and (reviewed is None or reviewed not in licence_urls):
            adjusted = entry.licence.model_copy(update={"url": sorted(licence_urls)[0]})
            use_entry = entry.model_copy(update={"licence": adjusted})
    result = run_mod.normalize_raw_bytes(use_entry, raw, source_sha256=source_sha256)
    parser = run_mod.PARSERS.get(entry.format or "")
    assert parser is not None  # normalize_raw_bytes just ran it successfully
    if entry.format == "markdown":
        parsed = parser(raw)
    else:
        parsed = parser(raw, use_entry)
    headings = [
        PATH_JOINER.join(block.section_path)
        for block in parsed.blocks
        if block.block_type == "heading"
    ]
    return result, licence_urls, headings


def _diff_docs(
    left: Any,
    right: Any,
    *,
    left_headings: list[str],
    right_headings: list[str],
    left_licence_urls: set[str],
    right_licence_urls: set[str],
) -> dict[str, Any]:
    """The pure ``diff`` comparison over two in-memory normalisations (D-20).

    Headings come from the parsed sides (an unruled new heading never reaches
    the kept doc, but it is still added); the dosage count is the layer-2
    ``dosage_pattern`` + ``drug_list`` drops on each side; per-section ratios
    are ``1 - SequenceMatcher.ratio`` over the kept section texts (``0.0`` when
    identical, ``1.0`` when one side has no kept text there).
    """
    from wsi_ai.knowledge.normalizers.sections import PATH_JOINER

    left_set, right_set = set(left_headings), set(right_headings)

    def dosage(counts: Any) -> int:
        return int(counts.get("block:dosage_pattern", 0)) + int(
            counts.get("block:drug_list", 0)
        )

    left_counts = left.exclusions.get("counts", {})
    right_counts = right.exclusions.get("counts", {})
    left_texts = _section_texts(left.doc)
    right_texts = _section_texts(right.doc)
    ratios = {}
    for key in sorted(set(left_texts) | set(right_texts)):
        first, second = left_texts.get(key, ""), right_texts.get(key, "")
        ratios[key] = (
            0.0
            if first == second
            else round(1.0 - difflib.SequenceMatcher(None, first, second).ratio(), 4)
        )
    unknown = sorted(
        {
            PATH_JOINER.join(node["section_path"])
            for outcome in (left, right)
            for node in outcome.heading_tree
            if node["decision"] == "unknown"
        }
    )
    return {
        "headings_added": sorted(right_set - left_set),
        "headings_removed": sorted(left_set - right_set),
        "unknown_headings": unknown,
        "licence_changed": set(left_licence_urls) != set(right_licence_urls),
        "dosage_scan_delta": dosage(right_counts) - dosage(left_counts),
        "block_delta": (len(right.doc.blocks) if right.doc is not None else 0)
        - (len(left.doc.blocks) if left.doc is not None else 0),
        "section_change_ratio": ratios,
    }


def _read_raw_version(raw_root: Path, source_id: str, version: str) -> bytes:
    """The single content file of ``raw/<source_id>/<version>/`` (read-only)."""
    version_dir = ensure_within(raw_root, raw_root / source_id / version)
    if not version_dir.is_dir():
        raise RawIntegrityError(
            f"pinned raw for {source_id} is missing", reason="raw_missing", detail=source_id
        )
    payloads = sorted(
        p.name
        for p in version_dir.iterdir()
        if p.is_file() and not p.is_symlink() and p.name != "fetch.json"
    )
    if len(payloads) != 1:
        raise ConfigError(
            "raw version holds no single payload file", reason="invalid_value"
        )
    try:
        return (version_dir / payloads[0]).read_bytes()
    except OSError:
        raise RawIntegrityError(
            f"pinned raw for {source_id} is missing", reason="raw_missing", detail=source_id
        ) from None


def _cmd_diff(args: argparse.Namespace) -> dict[str, Any]:
    """Compare the pinned raw against staging/raw bytes without writing anything (D-20).

    The left side is the pinned raw (sha-verified); ``--to staging:<ts>`` reads
    that staged payload, ``--to raw:<version>`` reads that raw version, and a
    missing ``--to`` uses the latest staging.  Both sides are normalised in
    memory with :func:`normalize_raw_bytes`; the report tells the curator
    whether a ``check``-reported change needs a re-review.
    """
    from wsi_ai.knowledge.canonical import sha256_hex

    settings = KnowledgeSettings.from_env()
    if args.knowledge_dir is not None:
        knowledge_dir = resolve_dir_flag(args.knowledge_dir)
    else:
        knowledge_dir = settings.knowledge_dir
    allow_fixtures = bool(args.allow_fixtures)
    loaded = registry.load_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    entry = loaded.get(args.source_id)
    if entry is None:
        raise RegistryError([RegistryIssue("lock_invalid", None, f"/pins/{args.source_id}")])
    pin = loaded.pin(args.source_id)
    if pin is None:
        raise RegistryError(
            [RegistryIssue("lock_invalid", args.source_id, f"/pins/{args.source_id}")]
        )
    raw_root = settings.knowledge_data_dir / "raw"
    left_path = ensure_within(raw_root, raw_root / args.source_id / pin.source_version / pin.raw_file)
    try:
        left_bytes = left_path.read_bytes()
    except OSError:
        raise RawIntegrityError(
            f"pinned raw for {args.source_id} is missing",
            reason="raw_missing",
            detail=args.source_id,
        ) from None
    if sha256_hex(left_bytes) != pin.sha256:
        raise RawIntegrityError(
            f"pinned raw for {args.source_id} changed",
            reason="raw_sha_mismatch",
            detail=args.source_id,
        )
    data_root = settings.knowledge_data_dir
    to = args.to
    if to is None:
        staging_root = ensure_within(data_root, data_root / "staging" / args.source_id)
        candidates = (
            sorted(
                p.name
                for p in staging_root.iterdir()
                if p.is_dir() and _STAGING_TS_RE.fullmatch(p.name)
            )
            if staging_root.is_dir()
            else []
        )
        if not candidates:
            raise ConfigError(
                "nothing to diff against: no staging for this source (pass --to)",
                reason="invalid_value",
            )
        to = f"staging:{candidates[-1]}"
    if to.startswith("staging:"):
        staged = _read_staged_fetch(data_root, args.source_id, to.split(":", 1)[1])
        right_bytes = (staged.staging_dir / staged.file_name).read_bytes()
        to_ref = {"kind": "staging", "ref": staged.ts}
    elif to.startswith("raw:"):
        version = to.split(":", 1)[1]
        right_bytes = (
            left_bytes
            if version == pin.source_version
            else _read_raw_version(raw_root, args.source_id, version)
        )
        to_ref = {"kind": "raw", "ref": version}
    else:
        raise ConfigError(
            "--to must be staging:<ts> or raw:<version>", reason="invalid_value"
        )
    right_sha = sha256_hex(right_bytes)
    left_res, left_urls, left_headings = _normalize_side(
        entry, left_bytes, source_sha256=pin.sha256
    )
    right_res, right_urls, right_headings = _normalize_side(
        entry, right_bytes, source_sha256=right_sha
    )
    report = _diff_docs(
        left_res,
        right_res,
        left_headings=left_headings,
        right_headings=right_headings,
        left_licence_urls=left_urls,
        right_licence_urls=right_urls,
    )
    return {
        "paths": {
            "knowledge_dir": knowledge_dir,
            "knowledge_data_dir": settings.knowledge_data_dir,
        },
        "source_id": args.source_id,
        "from": {"version": pin.source_version, "sha256": pin.sha256},
        "to": {**to_ref, "sha256": right_sha},
        **report,
    }


_COMMANDS["diff"] = _cmd_diff


def main(
    argv: Sequence[str] | None = None, *, _transport: httpx.BaseTransport | None = None
) -> int:
    """Entry point: parse *argv* and run the sub-command through ``errors.run_cli``.

    ``_transport`` is a test seam for the ``fetch`` sub-command only (an httpx
    transport such as ``MockTransport``); it is never read from the environment,
    so offline tests stay offline.
    """
    args = build_parser().parse_args(argv)
    command = f"sources {args.command}"
    if args.command == "fetch":
        return errors.run_cli(command, lambda: _cmd_fetch(args, _transport=_transport))
    if args.command == "check":
        return errors.run_cli(command, lambda: _cmd_check(args, _transport=_transport))
    return errors.run_cli(command, lambda: _COMMANDS[args.command](args))


if __name__ == "__main__":
    raise SystemExit(main())
