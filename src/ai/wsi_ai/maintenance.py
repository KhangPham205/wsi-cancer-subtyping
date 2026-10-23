"""D-16 (H-5) data-root maintenance: the ``.tmp-*`` clean-up CLI (``prune-tmp``).

``python -m wsi_ai.maintenance prune-tmp --data-root DIR [--min-age-hours 24]`` lists the atomic-publish
leftovers an earlier phase can leave behind (feature-cache staging dirs, Phase 11 ``.tmp-idx_<16hex>-<8hex>``
staging dirs, patch-manifest and checkpoint temp files).  It is an operator tool: never run at app start,
never a job kind.  Torch-free: the standard library plus :mod:`wsi_ai.runtime.paths`.

Safety rules (T-18-05-01):

* A candidate matches exactly one of :data:`TMP_PATTERNS`; every other name is never touched.
* The walk uses ``os.scandir`` with ``follow_symlinks=False``: a symbolic link is never descended into and is
  never a candidate, whatever its name.
* A candidate is never descended into (it is one leftover, removed or kept as a whole).
* ``--data-root`` must be absolute (R-42); the default is :func:`wsi_ai.runtime.paths.data_root`, never the
  current directory (R-25).

Usage errors (a relative or missing ``--data-root``, a bad flag) exit 2 with one JSON object on stderr, like the
sibling ``wsi_ai.release`` CLI; a normal run prints one JSON object on stdout (absolute resolved paths, D-05a).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from wsi_ai.runtime.paths import data_root as default_data_root

EXIT_OK = 0
EXIT_USAGE = 2

DEFAULT_MIN_AGE_HOURS = 24.0

#: D-16: ``.tmp-<id>-<8hex>`` (feature caches, Phase 11 index staging) and ``.<name>.tmp-<8hex>`` (patch
#: manifests, checkpoints).  Matched with ``fullmatch`` on the entry name only.
TMP_PATTERNS: tuple[re.Pattern[str], re.Pattern[str]] = (
    re.compile(r"^\.tmp-.+-[0-9a-f]{8}$"),
    re.compile(r"^\..+\.tmp-[0-9a-f]{8}$"),
)

_KIND_PREFIX = "tmp_prefix"
_KIND_SUFFIX = "tmp_suffix"
_KINDS = (_KIND_PREFIX, _KIND_SUFFIX)

Action = Literal["remove", "skip_young", "skip_locked"]

_SECONDS_PER_HOUR = 3600.0


@dataclass(frozen=True)
class Candidate:
    """One tmp leftover found under the data root and what ``prune-tmp`` does with it."""

    relpath: str
    kind: str
    age_hours: float
    action: Action
    reason: str


def tmp_kind(name: str) -> str | None:
    """The :data:`TMP_PATTERNS` kind a *name* matches, or None when it is not a tmp name."""
    for kind, pattern in zip(_KINDS, TMP_PATTERNS, strict=True):
        if pattern.fullmatch(name):  # fullmatch: a trailing newline never slips past ``$``
            return kind
    return None


def _newest_mtime(path: str, st_mtime: float) -> float:
    """Newest mtime of *path* and, for a real directory, of its direct entries (never followed).

    A writer appending to ``features.h5`` inside a staging dir updates the file, not the directory, so the
    directory mtime alone could read as stale while a job is still writing.
    """
    newest = st_mtime
    try:
        with os.scandir(path) as it:
            for entry in it:
                try:
                    newest = max(newest, entry.stat(follow_symlinks=False).st_mtime)
                except OSError:
                    continue
    except OSError:
        pass  # a file, or an unreadable directory: the entry's own mtime stands
    return newest


def prune_candidates(
    data_root: Path | str,
    min_age_hours: float = DEFAULT_MIN_AGE_HOURS,
    now: float | None = None,
    *,
    unreadable: list[str] | None = None,
) -> list[Candidate]:
    """Every tmp-named entry under *data_root*, sorted by ``relpath``, each with its planned action.

    Walks with ``os.scandir`` and ``follow_symlinks=False``: symbolic links are skipped outright and a candidate
    is never descended into.  A directory that cannot be read is skipped and, when *unreadable* is given, its
    relpath is appended there.  Nothing is written.
    """
    root = Path(data_root)
    stamp = time.time() if now is None else float(now)
    found: list[Candidate] = []
    pending: list[str] = [""]
    while pending:
        rel_dir = pending.pop()
        directory = os.path.join(root, rel_dir) if rel_dir else os.fspath(root)
        try:
            with os.scandir(directory) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            if unreadable is not None:
                unreadable.append(rel_dir or ".")
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            rel = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
            kind = tmp_kind(entry.name)
            if kind is None:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(rel)
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            age_hours = max(0.0, (stamp - _newest_mtime(entry.path, st.st_mtime)) / _SECONDS_PER_HOUR)
            if age_hours < min_age_hours:
                found.append(Candidate(rel, kind, age_hours, "skip_young", "younger_than_min_age"))
            else:
                found.append(Candidate(rel, kind, age_hours, "remove", "stale"))
    found.sort(key=lambda c: c.relpath)
    return found


def _candidate_json(root: Path, candidate: Candidate) -> dict[str, Any]:
    return {
        "relpath": candidate.relpath,
        "path": str(root / candidate.relpath),
        "kind": candidate.kind,
        "age_hours": round(candidate.age_hours, 3),
        "action": candidate.action,
        "reason": candidate.reason,
    }


def prune_tmp(
    data_root: Path | str,
    *,
    min_age_hours: float = DEFAULT_MIN_AGE_HOURS,
    now: float | None = None,
) -> dict[str, Any]:
    """The ``prune-tmp`` payload for *data_root*: ``{ok, command, data_root, apply, candidates[], ...}``."""
    root = Path(data_root)
    unreadable: list[str] = []
    candidates = prune_candidates(root, min_age_hours, now, unreadable=unreadable)
    counts = {action: sum(1 for c in candidates if c.action == action) for action in ("remove", "skip_young", "skip_locked")}
    return {
        "ok": True,
        "command": "prune-tmp",
        "data_root": str(root),
        "apply": False,
        "min_age_hours": float(min_age_hours),
        "candidates": [_candidate_json(root, c) for c in candidates],
        "counts": counts,
        "unreadable": unreadable,
    }


# ---------------------------------------------------------------------------------- CLI
class _UsageError(Exception):
    """Raised by the parser instead of ``SystemExit`` so usage errors become one JSON object."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise _UsageError(message)


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="python -m wsi_ai.maintenance", description="Data-root maintenance (D-16, H-5).")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    prune = sub.add_parser("prune-tmp", help="list stale .tmp-* leftovers under the data root (dry run)")
    prune.add_argument("--data-root", default=None, help="absolute data root (default: the repository data/ directory)")
    prune.add_argument(
        "--min-age-hours",
        type=float,
        default=DEFAULT_MIN_AGE_HOURS,
        help=f"skip candidates younger than this many hours (default {DEFAULT_MIN_AGE_HOURS:g})",
    )
    return parser


def _emit_usage_error(command: str | None, code: str, message: str) -> int:
    payload = {"ok": False, "command": command, "error": {"code": code, "message": message}}
    sys.stderr.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
    sys.stderr.flush()
    return EXIT_USAGE


def _emit(payload: Mapping[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _resolve_root(value: str | None) -> Path:
    """The resolved absolute data root: *value* must be absolute (R-42) and an existing directory."""
    if value is None:
        return default_data_root().resolve()
    if value == "":
        raise _UsageError("--data-root must not be empty.")
    try:
        expanded = Path(value).expanduser()
    except RuntimeError:
        raise _UsageError("--data-root could not be expanded; pass an absolute path.") from None
    if not expanded.is_absolute():
        raise _UsageError("--data-root must be an absolute path (a relative path is refused).")
    if not expanded.is_dir():
        raise _UsageError("--data-root is not an existing directory.")
    return expanded.resolve()


def main(argv: Sequence[str] | None = None) -> int:
    """``python -m wsi_ai.maintenance prune-tmp --data-root DIR``: one JSON object on stdout, exit 0.

    A usage error (relative or missing ``--data-root``, ``--min-age-hours`` below 0, unknown flag) exits 2 with
    one JSON object on stderr and nothing on stdout.
    """
    try:
        args = _build_parser().parse_args(argv)
        if not math.isfinite(args.min_age_hours) or args.min_age_hours < 0:
            raise _UsageError("--min-age-hours must be a finite number, 0 or more.")
        root = _resolve_root(args.data_root)
    except _UsageError as exc:
        return _emit_usage_error(None, "usage", str(exc))
    _emit(prune_tmp(root, min_age_hours=args.min_age_hours))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
