#!/usr/bin/env python
"""Check the provenance of every number in the final report, or snapshot its git-ignored sources (D-42, DOC-03).

    check_report_sources.py check    REPORT [--requirements PATH] [--repo-root DIR] [--verify-origins] [--only PART ...]
    check_report_sources.py snapshot REPORT [--repo-root DIR] [--snapshot-out PATH] [--verify-origins]

``check`` runs the parts ``sources`` (Appendix A against tracked artefacts), ``requirements`` (Appendix B against
``REQUIREMENTS.md``), ``forbidden`` (privacy patterns, user paths, the Phase 17 published-report guard) and
``acknowledgement`` (the TCGA and GDC texts in the closing section); ``--only`` narrows the parts and the output
names the parts that ran.  ``--verify-origins`` re-resolves the committed snapshot of git-ignored sources against
the files on this machine by sha256 (approved deviation, user decision 3).  ``snapshot`` writes the committed
``experiments/benchmarks/v1_report_sources.json`` (schema ``report-sources/1``) from the Appendix A rows whose note
says ``origin=<logical_name>#<pointer>``.

Output is one JSON object on stdout, ``{"ok", "command", "checks", "issues": [{"code", "sid" | "req", ...}]}``; an
issue never echoes report or artefact text.  Exit codes: 0 ok, 1 issues, 2 usage error (a JSON object on stderr).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NoReturn

from wsi_ai.evaluation import report_sources as rs
from wsi_ai.privacy import PrivacyLeakError
from wsi_ai.runtime import paths

EXIT_OK = 0
EXIT_ISSUES = 1
EXIT_USAGE = 2

PARTS = ("sources", "requirements", "forbidden", "acknowledgement")
DEFAULT_REQUIREMENTS = ".planning/REQUIREMENTS.md"


class _Parser(argparse.ArgumentParser):
    """An argparse parser whose usage errors are one JSON object on stderr and exit 2 (the shared exit table)."""

    def error(self, message: str) -> NoReturn:
        _usage(message)


def _usage(message: str) -> NoReturn:
    print(json.dumps({"error": "UsageError", "message": message}), file=sys.stderr)
    raise SystemExit(EXIT_USAGE)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("report", help="the Markdown report (docs/v1-report.md)")
    common.add_argument("--repo-root", help="repository root (absolute); default the checkout this script lives in")
    common.add_argument(
        "--requirements",
        help=f"REQUIREMENTS.md for Appendix B; default <repo-root>/{DEFAULT_REQUIREMENTS}",
    )
    common.add_argument(
        "--verify-origins",
        action="store_true",
        help="re-resolve the snapshot of git-ignored sources against their origins by sha256 (this machine only)",
    )
    common.add_argument("--snapshot-out", help="where `snapshot` writes (default <repo-root>/" + rs.SNAPSHOT_RELPATH + ")")

    parser = _Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", parents=[common], help="check sources, requirements, forbidden content, acknowledgement")
    check.add_argument(
        "--only",
        action="append",
        choices=PARTS,
        help="run only this part (repeatable); the output names the parts that ran",
    )
    sub.add_parser("snapshot", parents=[common], help="write the committed snapshot of git-ignored sources")
    return parser


def _repo_root(args: argparse.Namespace) -> Path:
    if args.repo_root:
        root = Path(args.repo_root)
        if not root.is_absolute() or not root.is_dir():
            _usage("--repo-root must be an existing absolute directory")
        return root
    try:
        return paths.repo_root()
    except paths.PathConfigError:
        _usage("the repository root could not be resolved; pass --repo-root")


def _read_report(args: argparse.Namespace) -> str:
    report = Path(args.report)
    if not report.is_file():
        _usage("the report path is not a file")
    try:
        return report.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        _usage("the report could not be read as UTF-8 text")


def _emit(command: str, issues: Sequence[rs.Issue], **extra: Any) -> int:
    payload: dict[str, Any] = {"ok": not issues, "command": command, **extra}
    payload["issues"] = [issue.to_dict() for issue in issues]
    print(json.dumps(payload, ensure_ascii=True))
    return EXIT_OK if not issues else EXIT_ISSUES


def _snapshot_issues(root: Path) -> list[rs.Issue]:
    path = root / rs.SNAPSHOT_RELPATH
    if not path.is_file():
        return [rs.Issue("snapshot_missing")]
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [rs.Issue("snapshot_invalid")]
    return rs.verify_origins(document)


def _cmd_check(args: argparse.Namespace) -> int:
    root = _repo_root(args)
    text = _read_report(args)
    parts = tuple(part for part in PARTS if not args.only or part in args.only)
    requirements_path: Path | None = None
    if "requirements" in parts:
        if args.requirements:
            requirements_path = Path(args.requirements)
            if not requirements_path.is_file():
                _usage("the requirements path is not a file")
        else:
            requirements_path = root / DEFAULT_REQUIREMENTS

    parsed = rs.parse_report(text)
    issues: list[rs.Issue] = []
    if "sources" in parts:
        issues += rs.check_sources(parsed, root)
    if "requirements" in parts:
        assert requirements_path is not None
        if requirements_path.is_file():
            issues += rs.check_requirements(parsed, requirements_path)
        else:
            issues.append(rs.Issue("requirements_file_missing"))
    if "forbidden" in parts:
        issues += rs.check_forbidden_content(parsed, repo_root=root)
    if "acknowledgement" in parts:
        issues += rs.check_acknowledgement(parsed)
    if args.verify_origins:
        issues += _snapshot_issues(root)
    return _emit("check", issues, checks=list(parts) + (["verify_origins"] if args.verify_origins else []))


def _cmd_snapshot(args: argparse.Namespace) -> int:
    root = _repo_root(args)
    parsed = rs.parse_report(_read_report(args))
    out = Path(args.snapshot_out) if args.snapshot_out else None
    if out is not None and not out.is_absolute():
        _usage("--snapshot-out must be an absolute path")
    try:
        document, _ = rs.snapshot(parsed, root, out=out)
    except rs.SnapshotError as err:
        return _emit("snapshot", [err.to_issue()], rows=0)
    except PrivacyLeakError:
        return _emit("snapshot", [rs.Issue("snapshot_privacy_refused")], rows=0)
    issues = rs.verify_origins(document) if args.verify_origins else []
    return _emit("snapshot", issues, rows=len(document["rows"]))


_COMMANDS = {"check": _cmd_check, "snapshot": _cmd_snapshot}


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return _COMMANDS[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
