#!/usr/bin/env python
"""Check the provenance of every number in the final report (D-42, DOC-03).

    check_report_sources.py check REPORT [--repo-root DIR]

``check`` resolves every Appendix A row of REPORT against its git-tracked artefact (``wsi_ai.evaluation.report_sources``).
Output is one JSON object on stdout, ``{"ok", "command", "issues": [{"code", "sid", ...}]}``; an issue never echoes
report or artefact text.  Exit codes: 0 ok, 1 issues, 2 usage error (a JSON object on stderr).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

from wsi_ai.evaluation import report_sources as rs
from wsi_ai.runtime import paths

EXIT_OK = 0
EXIT_ISSUES = 1
EXIT_USAGE = 2


def _usage(message: str) -> NoReturn:
    print(json.dumps({"error": "UsageError", "message": message}), file=sys.stderr)
    raise SystemExit(EXIT_USAGE)


class _Parser(argparse.ArgumentParser):
    """An argparse parser whose usage errors are one JSON object on stderr and exit 2 (the shared exit table)."""

    def error(self, message: str) -> NoReturn:
        _usage(message)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="check the sources of every number")
    check.add_argument("report", help="the Markdown report (docs/v1-report.md)")
    check.add_argument("--repo-root", help="repository root (absolute); default the checkout this script lives in")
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


def _cmd_check(args: argparse.Namespace) -> int:
    root = _repo_root(args)
    report = Path(args.report)
    if not report.is_file():
        _usage("the report path is not a file")
    try:
        text = report.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        _usage("the report could not be read as UTF-8 text")
    issues = rs.check_sources(rs.parse_report(text), root)
    print(json.dumps({"ok": not issues, "command": "check", "issues": [issue.to_dict() for issue in issues]}))
    return EXIT_OK if not issues else EXIT_ISSUES


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return _cmd_check(args)


if __name__ == "__main__":
    sys.exit(main())
