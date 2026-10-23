"""D-16 (H-5) data-root maintenance: the ``prune-tmp`` clean-up and the ``du`` disk report.

``python -m wsi_ai.maintenance prune-tmp --data-root DIR [--min-age-hours 24] [--apply]`` lists, and with
``--apply`` removes, the atomic-publish leftovers an earlier phase can leave behind (feature-cache staging dirs,
Phase 11 ``.tmp-idx_<16hex>-<8hex>`` staging dirs, patch-manifest and checkpoint temp files).
``python -m wsi_ai.maintenance du --data-root DIR [--json PATH]`` reports bytes per data class.  Both are
operator tools: never run at app start, never a job kind.  Torch-free: the standard library plus
:mod:`wsi_ai.runtime.paths` and :mod:`wsi_ai.runtime.filelock`.

Safety rules (T-18-05-01, T-18-05-02):

* A candidate matches exactly one of :data:`TMP_PATTERNS`; every other name is never touched.
* The walk uses ``os.scandir`` with ``follow_symlinks=False``: a symbolic link is never descended into and is
  never a candidate, whatever its name.  ``du`` never follows a link either.
* A candidate is never descended into by the scan (it is one leftover, removed or kept as a whole).
* ``prune-tmp`` is a dry run unless ``--apply`` is given.  A candidate younger than ``--min-age-hours`` or whose
  sibling ``.lock-<id>`` is held is skipped; both are checked again immediately before each removal.
* Before every removal the candidate is re-resolved: it must still be a non-symlink real directory or file, its
  parent chain must resolve to exactly ``<resolved data root>/<relpath parents>``, and its name must still match
  the allowlist.  Anything else is refused and reported.
* ``--data-root`` must be absolute (R-42); the default is :func:`wsi_ai.runtime.paths.data_root`, never the
  current directory (R-25).

Usage errors (a relative or missing ``--data-root``, a bad flag) exit 2 with one JSON object on stderr, like the
sibling ``wsi_ai.release`` CLI; a failed removal or report write exits 1 with one JSON object on stderr (or, for a
partial ``--apply``, the stdout object with ``ok: false``); a normal run prints one JSON object on stdout (absolute
resolved paths, D-05a).  The ``du --json`` file carries ``$DATA_ROOT``-relative paths only (T-18-05-03).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import stat
import sys
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from wsi_ai.runtime.filelock import FileLock
from wsi_ai.runtime.paths import data_root as default_data_root

EXIT_OK = 0
EXIT_FAILED = 1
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

#: ``.tmp-<id>-<8hex>`` -> ``<id>``, the lock id of the sibling ``.lock-<id>`` (feature caches, Phase 11 staging).
_PREFIX_ID = re.compile(r"^\.tmp-(?P<id>.+)-[0-9a-f]{8}$")

Action = Literal["remove", "skip_young", "skip_locked"]
_ACTIONS: tuple[Action, ...] = ("remove", "skip_young", "skip_locked")

_SECONDS_PER_HOUR = 3600.0

#: The byte classes ``du`` reports (D-16).  ``other`` holds everything that is none of the named classes (splits,
#: eval locks, knowledge staging and normalized data, ...) so the classes always add up to ``total_bytes``.
DU_CLASSES: tuple[str, ...] = (
    "raw_slides",
    "manifests",
    "feature_caches",
    "inference_results",
    "assistant",
    "indexes",
    "encoders",
    "checkpoints",
    "job_logs",
    "knowledge_raw",
    "tmp_leftovers",
    "other",
)

_UNKNOWN_ENCODER = "unknown"
_MAX_FEATURE_MANIFEST_BYTES = 1 << 20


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


def lock_id(name: str, kind: str) -> str | None:
    """The id of the sibling ``.lock-<id>`` of a ``.tmp-<id>-<8hex>`` candidate; None for other kinds.

    ``.<name>.tmp-<8hex>`` manifest and checkpoint temp files take no lock, so they are age-gated only.
    """
    if kind != _KIND_PREFIX:
        return None
    match = _PREFIX_ID.fullmatch(name)
    return match.group("id") if match else None


def _lock_is_held(lock_path: str) -> bool:
    """Non-blocking probe of an EXISTING lock file: True when held (or when the probe cannot tell).

    ``FileLock.try_acquire`` creates a missing lock file and its parents, which would make a dry run write to
    disk; a missing file is therefore free without probing (on POSIX the lock file persists after release, so a
    held lock always has a file).  A non-regular entry or a probe error counts as held: skipping is the safe side.
    """
    try:
        st = os.lstat(lock_path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if not stat.S_ISREG(st.st_mode):
        return True
    probe = FileLock(Path(lock_path))
    try:
        acquired = probe.try_acquire()
    except OSError:
        return True
    if acquired:
        probe.release()
        return False
    return True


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


def _plan(
    directory: str,
    name: str,
    kind: str,
    entry_path: str,
    st_mtime: float,
    min_age_hours: float,
    stamp: float,
) -> tuple[float, Action, str]:
    """Age in hours, action and reason for one tmp entry: young first, then the sibling lock, else remove."""
    age_hours = max(0.0, (stamp - _newest_mtime(entry_path, st_mtime)) / _SECONDS_PER_HOUR)
    if age_hours < min_age_hours:
        return age_hours, "skip_young", "younger_than_min_age"
    sibling = lock_id(name, kind)
    if sibling is not None and _lock_is_held(os.path.join(directory, f".lock-{sibling}")):
        return age_hours, "skip_locked", "lock_held"
    return age_hours, "remove", "stale"


def prune_candidates(
    data_root: Path | str,
    min_age_hours: float = DEFAULT_MIN_AGE_HOURS,
    now: float | None = None,
    *,
    unreadable: list[str] | None = None,
) -> list[Candidate]:
    """Every tmp-named entry under *data_root*, sorted by ``relpath``, each with its planned action.

    Walks with ``os.scandir`` and ``follow_symlinks=False``: symbolic links are skipped outright and a candidate
    is never descended into.  A candidate younger than *min_age_hours* is ``skip_young``; a stale one whose
    sibling ``.lock-<id>`` is held is ``skip_locked``; any other is ``remove``.  A directory that cannot be read
    is skipped and, when *unreadable* is given, its relpath is appended there.  Nothing is written.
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
            age_hours, action, reason = _plan(
                directory, entry.name, kind, entry.path, st.st_mtime, min_age_hours, stamp
            )
            found.append(Candidate(rel, kind, age_hours, action, reason))
    found.sort(key=lambda c: c.relpath)
    return found


def _remove_candidate(
    root: Path, candidate: Candidate, min_age_hours: float, now: float | None
) -> tuple[Literal["removed", "skipped", "failed"], str]:
    """Remove one ``remove`` candidate after re-checking everything; returns (status, reason or error)."""
    parts = candidate.relpath.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return "failed", "unsafe_relpath"
    name = parts[-1]
    kind = tmp_kind(name)
    if kind is None or kind != candidate.kind:
        return "failed", "not_a_tmp_name"
    real_root = root.resolve()
    expected_parent = real_root.joinpath(*parts[:-1])
    try:
        real_parent = Path(os.path.realpath(root.joinpath(*parts[:-1])))
    except OSError as exc:
        return "failed", f"resolve_failed:{type(exc).__name__}"
    # Strict equality: a symlinked intermediate directory (even one resolving inside the root) is refused.
    if real_parent != expected_parent or not real_parent.is_relative_to(real_root):
        return "failed", "outside_data_root"
    target = real_parent / name
    try:
        st = os.lstat(target)
    except FileNotFoundError:
        return "skipped", "already_gone"
    except OSError as exc:
        return "failed", f"stat_failed:{type(exc).__name__}"
    if stat.S_ISLNK(st.st_mode):
        return "failed", "symlink"
    is_dir = stat.S_ISDIR(st.st_mode)
    if not is_dir and not stat.S_ISREG(st.st_mode):
        return "failed", "unsupported_file_type"
    stamp = time.time() if now is None else float(now)
    _age, action, reason = _plan(
        os.fspath(real_parent), name, kind, os.fspath(target), st.st_mtime, min_age_hours, stamp
    )
    if action != "remove":
        return "skipped", f"changed_before_removal:{reason}"
    try:
        if is_dir:
            shutil.rmtree(target)  # never follows a symlink: links inside are unlinked, not their targets
        else:
            os.unlink(target)
    except OSError as exc:
        return "failed", f"remove_failed:{type(exc).__name__}"
    return "removed", "removed"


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
    apply: bool = False,
) -> dict[str, Any]:
    """The ``prune-tmp`` payload for *data_root*: ``{ok, command, data_root, apply, candidates[], ...}``.

    A dry run (the default) writes nothing.  With *apply*, only ``remove`` candidates are removed, each after
    a fresh containment, symlink, age and lock check; ``removed``, ``skipped_on_recheck`` and ``failed`` list
    the outcome, and ``ok`` is False when any removal failed.
    """
    root = Path(data_root)
    unreadable: list[str] = []
    candidates = prune_candidates(root, min_age_hours, now, unreadable=unreadable)
    counts: dict[str, int] = {action: sum(1 for c in candidates if c.action == action) for action in _ACTIONS}
    removed: list[str] = []
    rechecked: list[dict[str, str]] = []
    failed: list[dict[str, str]] = []
    if apply:
        for candidate in candidates:
            if candidate.action != "remove":
                continue
            status, detail = _remove_candidate(root, candidate, min_age_hours, now)
            if status == "removed":
                removed.append(candidate.relpath)
            elif status == "skipped":
                rechecked.append({"relpath": candidate.relpath, "reason": detail})
            else:
                failed.append({"relpath": candidate.relpath, "error": detail})
        counts.update({"removed": len(removed), "skipped_on_recheck": len(rechecked), "failed": len(failed)})
    return {
        "ok": not failed,
        "command": "prune-tmp",
        "data_root": str(root),
        "apply": bool(apply),
        "min_age_hours": float(min_age_hours),
        "candidates": [_candidate_json(root, c) for c in candidates],
        "counts": counts,
        "removed": removed,
        "skipped_on_recheck": rechecked,
        "failed": failed,
        "unreadable": unreadable,
    }


# ---------------------------------------------------------------------------------- du
def _feature_encoder(root: Path, slide: str, feature_id: str, memo: dict[tuple[str, str], str]) -> str:
    """``identity.encoder_id`` from a cache's ``feature_manifest.json`` (JSON only, never the arrays)."""
    key = (slide, feature_id)
    if key in memo:
        return memo[key]
    encoder = _UNKNOWN_ENCODER
    manifest = root / "processed" / slide / "features" / feature_id / "feature_manifest.json"
    try:
        st = os.lstat(manifest)
        if stat.S_ISREG(st.st_mode) and st.st_size <= _MAX_FEATURE_MANIFEST_BYTES:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            candidate = data.get("identity", {}).get("encoder_id") if isinstance(data, dict) else None
            if isinstance(candidate, str) and candidate:
                encoder = candidate
    except (OSError, ValueError, AttributeError):
        pass
    memo[key] = encoder
    return encoder


def _classify(parts: tuple[str, ...]) -> tuple[str, tuple[str, str] | None]:
    """The ``DU_CLASSES`` class of a file at *parts* (relative to the root) and, for a feature cache, (slide, id)."""
    top = parts[0]
    if top == "raw":
        return "raw_slides", None
    if top == "processed":
        if len(parts) >= 5 and parts[2] == "features" and not parts[3].startswith("."):
            return "feature_caches", (parts[1], parts[3])
        if len(parts) >= 4 and parts[2] == "inference":
            return "inference_results", None
        if len(parts) >= 3 and parts[2] != "features":
            return "manifests", None
        return "other", None
    if top == "assistant":
        return "assistant", None
    if top == "indexes":
        return "indexes", None
    if top == "models" and len(parts) >= 3:
        if parts[1] == "encoders":
            return "encoders", None
        if parts[1] == "checkpoints":
            return "checkpoints", None
    if top == "jobs" and len(parts) >= 3 and parts[1] == "logs":
        return "job_logs", None
    if top == "knowledge" and len(parts) >= 3 and parts[1] == "raw":
        return "knowledge_raw", None
    return "other", None


def du(data_root: Path | str) -> dict[str, Any]:
    """Bytes per :data:`DU_CLASSES` class under *data_root* (apparent file sizes; links counted, never followed).

    Everything on a tmp-named path (a tmp entry or anything inside a tmp directory) counts as ``tmp_leftovers``
    only.  Feature caches are also grouped by ``encoder_id`` read from each cache's ``feature_manifest.json``.
    Nothing is written.
    """
    root = Path(data_root)
    classes: dict[str, int] = dict.fromkeys(DU_CLASSES, 0)
    by_encoder: dict[str, int] = {}
    memo: dict[tuple[str, str], str] = {}
    unreadable: list[str] = []
    pending: list[tuple[tuple[str, ...], bool]] = [((), False)]
    while pending:
        parts, in_tmp = pending.pop()
        directory = os.path.join(root, *parts) if parts else os.fspath(root)
        try:
            with os.scandir(directory) as it:
                entries = list(it)
        except OSError:
            unreadable.append("/".join(parts) or ".")
            continue
        for entry in entries:
            child = (*parts, entry.name)
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            tmp_here = in_tmp or tmp_kind(entry.name) is not None
            if stat.S_ISDIR(st.st_mode):
                pending.append((child, tmp_here))
                continue
            size = int(st.st_size)
            if tmp_here:
                classes["tmp_leftovers"] += size
                continue
            cls, cache = _classify(child)
            classes[cls] += size
            if cache is not None:
                encoder = _feature_encoder(root, cache[0], cache[1], memo)
                by_encoder[encoder] = by_encoder.get(encoder, 0) + size
    return {
        "ok": True,
        "command": "du",
        "data_root": str(root),
        "total_bytes": sum(classes.values()),
        "classes": classes,
        "feature_caches_by_encoder": dict(sorted(by_encoder.items())),
        "unreadable": sorted(unreadable),
    }


def _write_du_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Write the report with ``$DATA_ROOT`` in place of the absolute root (temp file, then ``os.replace``)."""
    document = dict(payload)
    document["data_root"] = "$DATA_ROOT"
    text = json.dumps(document, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
    tmp = path.with_name(f".{path.name}.tmp-{uuid.uuid4().hex[:8]}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------------- CLI
class _UsageError(Exception):
    """Raised by the parser instead of ``SystemExit`` so usage errors become one JSON object."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise _UsageError(message)


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="python -m wsi_ai.maintenance", description="Data-root maintenance (D-16, H-5).")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    root_help = "absolute data root (default: the repository data/ directory)"
    prune = sub.add_parser("prune-tmp", help="list (or with --apply remove) stale .tmp-* leftovers under the data root")
    prune.add_argument("--data-root", default=None, help=root_help)
    prune.add_argument(
        "--min-age-hours",
        type=float,
        default=DEFAULT_MIN_AGE_HOURS,
        help=f"skip candidates younger than this many hours (default {DEFAULT_MIN_AGE_HOURS:g})",
    )
    prune.add_argument("--apply", action="store_true", help="remove the stale, unlocked candidates (default: dry run)")
    disk = sub.add_parser("du", help="report bytes per data class under the data root")
    disk.add_argument("--data-root", default=None, help=root_help)
    disk.add_argument("--json", default=None, metavar="PATH", help="also write the report here ($DATA_ROOT-relative paths)")
    return parser


def _emit_error(command: str | None, code: str, message: str, exit_code: int) -> int:
    payload = {"ok": False, "command": command, "error": {"code": code, "message": message}}
    sys.stderr.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
    sys.stderr.flush()
    return exit_code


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


def _resolve_json_target(value: str, root: Path) -> Path:
    """The ``--json`` target: absolute, in an existing directory, and never inside the data root."""
    if value == "":
        raise _UsageError("--json must not be empty.")
    try:
        expanded = Path(value).expanduser()
    except RuntimeError:
        raise _UsageError("--json could not be expanded; pass an absolute path.") from None
    if not expanded.is_absolute():
        raise _UsageError("--json must be an absolute path (a relative path is refused).")
    target = expanded.parent.resolve() / expanded.name
    if not target.parent.is_dir():
        raise _UsageError("--json parent is not an existing directory.")
    if target.is_dir():
        raise _UsageError("--json names a directory.")
    if target == root or target.is_relative_to(root):
        raise _UsageError("--json must be outside the data root (du never writes into it).")
    return target


def main(argv: Sequence[str] | None = None) -> int:
    """``python -m wsi_ai.maintenance {prune-tmp|du} --data-root DIR``: one JSON object on stdout, exit 0.

    A usage error (relative or missing ``--data-root``, ``--min-age-hours`` below 0, unknown flag) exits 2 with
    one JSON object on stderr and nothing on stdout.  A ``--apply`` run where a removal failed prints its object
    with ``ok: false`` and exits 1.
    """
    try:
        args = _build_parser().parse_args(argv)
        command = args.command
        if command == "prune-tmp" and (not math.isfinite(args.min_age_hours) or args.min_age_hours < 0):
            raise _UsageError("--min-age-hours must be a finite number, 0 or more.")
        root = _resolve_root(args.data_root)
        json_target = _resolve_json_target(args.json, root) if command == "du" and args.json is not None else None
    except _UsageError as exc:
        return _emit_error(None, "usage", str(exc), EXIT_USAGE)
    if command == "du":
        payload = du(root)
        if json_target is not None:
            try:
                _write_du_json(json_target, payload)
            except OSError as exc:
                return _emit_error("du", "write_failed", f"could not write --json: {type(exc).__name__}", EXIT_FAILED)
            payload = {**payload, "json": str(json_target)}
        _emit(payload)
        return EXIT_OK
    payload = prune_tmp(root, min_age_hours=args.min_age_hours, apply=args.apply)
    _emit(payload)
    return EXIT_OK if payload["ok"] else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
