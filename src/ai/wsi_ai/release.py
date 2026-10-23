"""D-02/D-03 release freeze: the frozen-tree hash, the release manifest model and the check CLI.

Torch-free: the standard library plus PyYAML and the ``wsi_ai`` helpers :mod:`wsi_ai.privacy` and
:mod:`wsi_ai.runtime.paths`.  Nothing here reads a model, an index or an LLM; every external fact a later
check needs arrives through an injectable seam (Task 2), so the module is testable on a fixture repository.

The frozen tree (D-03, ``sha256-tree/1``) is the sha256 over the lines
``"<posix relpath>\\0<sha256 hex of the file bytes>\\n"`` sorted by relpath (UTF-8).  The candidate set is
``git ls-files -z`` intersected with the glob patterns, so an untracked or ignored file that happens to match
a pattern (an editor swap file, a stray output) never changes the hash, and the main checkout and a fresh
clone of the same commit hash identically.  Only regular, non-symlink files are hashed and nothing under
``__pycache__``.  Pattern syntax: ``*``, ``?`` and ``[...]`` stay inside one path segment, a ``**`` segment
matches any number of directories and a trailing ``**`` matches every file below the prefix
(``knowledge/**``).

Error messages never echo an absolute path; a repo-relative path may be named.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from wsi_ai.privacy import PrivacyLeakError, assert_committed_json_clean
from wsi_ai.runtime.paths import PathConfigError, repo_root

RELEASE_SCHEMA = "release/1"
FROZEN_TREE_ALGORITHM = "sha256-tree/1"

EXIT_OK = 0
EXIT_ISSUES = 1
EXIT_USAGE = 2

#: Seconds allowed for ``git ls-files`` (D-03).
GIT_TIMEOUT_SECONDS = 30

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_INDEX_ID = re.compile(r"^idx_[0-9a-f]{16}$")
_RCFG_ID = re.compile(r"^rcfg_[0-9a-f]{16}$")
_GCFG_ID = re.compile(r"^gcfg_[0-9a-f]{16}$")
_LLM_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_READ_CHUNK = 1024 * 1024

#: Top-level keys of ``release_v1.yaml`` in D-02 order (the dump order).
RELEASE_KEYS: tuple[str, ...] = (
    "schema_version",
    "release",
    "deployed_model_id",
    "baseline_model_id",
    "model_weights_sha256",
    "inference_pipeline_version",
    "llm",
    "embedder",
    "index_id",
    "kg_version",
    "rcfg_id",
    "gcfg_id",
    "cohort",
    "test_access_count",
    "frozen_tree",
    "demo",
)
_OPTIONAL_KEYS = frozenset({"demo"})
_FROZEN_TREE_KEYS = ("algorithm", "sha256", "patterns", "files", "history")
_DEMO_KEYS = frozenset({"roles", "slide_ids_sha256", "languages"})

#: A tracked-file lister: ``repo_root -> posix relative paths`` (the seam tests inject).
Lister = Callable[[Path], Sequence[str]]


class ReleaseError(Exception):
    """A release manifest or a repository the release library cannot work with (no path in the message)."""


# ---------------------------------------------------------------------------------- data model
@dataclass(frozen=True)
class FrozenTree:
    """The recomputed frozen tree: the digest and the sorted ``(relpath, sha256)`` listing."""

    sha256: str
    files: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class HistoryEntry:
    """One ``freeze --reason`` record (D-03)."""

    at: str
    reason: str


@dataclass(frozen=True)
class FrozenTreeRecord:
    """The ``frozen_tree`` block of the release manifest."""

    algorithm: str
    sha256: str
    patterns: tuple[str, ...]
    files: tuple[tuple[str, str], ...]
    history: tuple[HistoryEntry, ...] = ()


@dataclass(frozen=True)
class Release:
    """The ``release/1`` manifest (D-02): IDs, digests and sha256 values only."""

    schema_version: str
    release: str
    deployed_model_id: str
    baseline_model_id: str
    model_weights_sha256: Mapping[str, str]
    inference_pipeline_version: str
    llm: Mapping[str, str]
    embedder: Mapping[str, str]
    index_id: str
    kg_version: str
    rcfg_id: str
    gcfg_id: str
    cohort: Mapping[str, str]
    test_access_count: int
    frozen_tree: FrozenTreeRecord
    demo: Mapping[str, Any] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, Any]:
        """The manifest as plain data in D-02 key order (what :func:`dump_release` writes)."""
        tree = self.frozen_tree
        return {
            "schema_version": self.schema_version,
            "release": self.release,
            "deployed_model_id": self.deployed_model_id,
            "baseline_model_id": self.baseline_model_id,
            "model_weights_sha256": dict(self.model_weights_sha256),
            "inference_pipeline_version": self.inference_pipeline_version,
            "llm": dict(self.llm),
            "embedder": dict(self.embedder),
            "index_id": self.index_id,
            "kg_version": self.kg_version,
            "rcfg_id": self.rcfg_id,
            "gcfg_id": self.gcfg_id,
            "cohort": dict(self.cohort),
            "test_access_count": self.test_access_count,
            "frozen_tree": {
                "algorithm": tree.algorithm,
                "sha256": tree.sha256,
                "patterns": list(tree.patterns),
                "files": [{"path": path, "sha256": digest} for path, digest in tree.files],
                "history": [{"at": entry.at, "reason": entry.reason} for entry in tree.history],
            },
            "demo": _plain(self.demo),
        }


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


# ---------------------------------------------------------------------------------- glob patterns
def _segment_regex(segment: str) -> str:
    """One path segment of a pattern as a regex (no ``/`` ever matched)."""
    out: list[str] = []
    index = 0
    while index < len(segment):
        char = segment[index]
        if char == "*":
            while index + 1 < len(segment) and segment[index + 1] == "*":
                index += 1
            out.append("[^/]*")
        elif char == "?":
            out.append("[^/]")
        elif char == "[":
            close = segment.find("]", index + 2)
            if close == -1:
                out.append(re.escape(char))
            else:
                body = segment[index + 1 : close]
                negate = body.startswith(("!", "^"))
                body = body[1:] if negate else body
                body = body.replace("\\", "\\\\")
                out.append(f"[{'^' if negate else ''}{body}]")
                index = close
        else:
            out.append(re.escape(char))
        index += 1
    return "".join(out)


def compile_pattern(pattern: str) -> re.Pattern[str]:
    """Compile one repo-relative glob (see the module docstring); raise :class:`ReleaseError` on a bad one."""
    if not isinstance(pattern, str) or not pattern:
        raise ReleaseError("a frozen-tree pattern must be a non-empty string")
    if pattern.startswith(("/", "~")) or "\\" in pattern or "\x00" in pattern:
        raise ReleaseError("a frozen-tree pattern must be a repo-relative POSIX glob")
    segments = pattern.split("/")
    if any(seg in ("", ".", "..") for seg in segments):
        raise ReleaseError("a frozen-tree pattern must not contain empty, '.' or '..' segments")
    parts: list[str] = []
    last = len(segments) - 1
    for index, seg in enumerate(segments):
        if seg == "**":
            parts.append("[^/]+(?:/[^/]+)*" if index == last else "(?:[^/]+/)*")
        else:
            parts.append(_segment_regex(seg) + ("" if index == last else "/"))
    return re.compile("".join(parts))


# ---------------------------------------------------------------------------------- frozen tree
def _git_env() -> dict[str, str]:
    """The process environment without the git variables that would redirect ``git`` away from ``cwd``."""
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def git_ls_files(root: Path) -> list[str]:
    """``git ls-files -z`` in *root* (argv only, no shell, 30 s); raise :class:`ReleaseError` if it fails."""
    try:
        proc = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=root,
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
            env=_git_env(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReleaseError(f"git ls-files could not run ({type(exc).__name__})") from None
    if proc.returncode != 0:
        raise ReleaseError("the repository root is not a git work tree (git ls-files failed)")
    names: list[str] = []
    for raw in proc.stdout.split(b"\x00"):
        if not raw:
            continue
        try:
            names.append(raw.decode("utf-8"))
        except UnicodeDecodeError:
            raise ReleaseError("a tracked file name is not valid UTF-8") from None
    return names


def _tree_digest(files: Iterable[tuple[str, str]]) -> str:
    blob = "".join(f"{relpath}\x00{digest}\n" for relpath, digest in sorted(files)).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(_READ_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_frozen_tree(
    repo_root: Path,
    patterns: Sequence[str],
    *,
    lister: Lister | None = None,
) -> FrozenTree:
    """Hash every git-tracked, regular, non-symlink file matched by *patterns* (D-03).

    The candidate set is the lister output (default ``git ls-files -z`` in *repo_root*) intersected with the
    pattern matches; ``__pycache__`` content is excluded.  A tracked file missing from the working tree is a
    :class:`ReleaseError` naming its relpath.  The digest depends on the sorted ``(relpath, bytes)`` pairs only.
    """
    root = Path(repo_root)
    if not root.is_dir():
        raise ReleaseError("the repository root is not a directory")
    matchers = [compile_pattern(pattern) for pattern in patterns]
    tracked = (lister or git_ls_files)(root)
    matched = sorted(
        {
            rel
            for rel in tracked
            if "__pycache__" not in rel.split("/") and any(matcher.fullmatch(rel) for matcher in matchers)
        }
    )
    files: list[tuple[str, str]] = []
    for rel in matched:
        path = root / rel
        try:
            mode = os.lstat(path).st_mode
        except FileNotFoundError:
            raise ReleaseError(f"tracked file missing from the working tree: {rel}") from None
        if stat.S_ISLNK(mode) or not stat.S_ISREG(mode):
            continue
        files.append((rel, _file_sha256(path)))
    return FrozenTree(sha256=_tree_digest(files), files=tuple(files))


# ---------------------------------------------------------------------------------- load / dump
def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ReleaseError(message)


def _text(value: Any, name: str) -> str:
    _require(isinstance(value, str) and bool(value.strip()), f"{name} must be a non-empty string")
    return value


def _matching(value: Any, pattern: re.Pattern[str], name: str) -> str:
    _require(isinstance(value, str) and pattern.fullmatch(value) is not None, f"{name} is malformed")
    return value


def _block(data: Mapping[str, Any], key: str, allowed: Iterable[str]) -> Mapping[str, Any]:
    block = data.get(key)
    _require(isinstance(block, Mapping), f"{key} must be a mapping")
    _require(set(block) == set(allowed), f"{key} must have exactly the keys {sorted(allowed)}")
    return block


def _parse_frozen_tree(raw: Any) -> FrozenTreeRecord:
    _require(isinstance(raw, Mapping), "frozen_tree must be a mapping")
    _require(set(raw) == set(_FROZEN_TREE_KEYS), f"frozen_tree must have exactly the keys {list(_FROZEN_TREE_KEYS)}")
    _require(raw["algorithm"] == FROZEN_TREE_ALGORITHM, "frozen_tree.algorithm is not sha256-tree/1")
    patterns = raw["patterns"]
    _require(isinstance(patterns, list) and bool(patterns), "frozen_tree.patterns must be a non-empty list")
    for pattern in patterns:
        compile_pattern(pattern)
    listing = raw["files"]
    _require(isinstance(listing, list), "frozen_tree.files must be a list")
    files: list[tuple[str, str]] = []
    for item in listing:
        _require(
            isinstance(item, Mapping) and set(item) == {"path", "sha256"},
            "each frozen_tree.files entry must have exactly path and sha256",
        )
        path = _text(item["path"], "frozen_tree.files path")
        _require(
            not path.startswith(("/", "~")) and "\\" not in path and ".." not in path.split("/"),
            "frozen_tree.files path must be a repo-relative POSIX path",
        )
        files.append((path, _matching(item["sha256"], _HEX64, "frozen_tree.files sha256")))
    _require(len({path for path, _ in files}) == len(files), "frozen_tree.files lists a path twice")
    history_raw = raw["history"]
    _require(isinstance(history_raw, list), "frozen_tree.history must be a list")
    history: list[HistoryEntry] = []
    for item in history_raw:
        _require(
            isinstance(item, Mapping) and set(item) == {"at", "reason"},
            "each frozen_tree.history entry must have exactly at and reason",
        )
        history.append(HistoryEntry(at=_text(item["at"], "history at"), reason=_text(item["reason"], "history reason")))
    return FrozenTreeRecord(
        algorithm=FROZEN_TREE_ALGORITHM,
        sha256=_matching(raw["sha256"], _HEX64, "frozen_tree.sha256"),
        patterns=tuple(patterns),
        files=tuple(sorted(files)),
        history=tuple(history),
    )


def _parse_demo(raw: Any) -> dict[str, Any]:
    _require(isinstance(raw, Mapping), "demo must be a mapping")
    _require(
        set(raw) <= _DEMO_KEYS,
        "demo may hold only roles, slide_ids_sha256 and languages (never a slide id, user decision 6)",
    )
    return _plain(raw)


def parse_release(data: Any) -> Release:
    """Validate a loaded manifest mapping and return the :class:`Release` (see :func:`load_release`)."""
    _require(isinstance(data, Mapping), "the release file must hold a YAML mapping")
    _require(data.get("schema_version") == RELEASE_SCHEMA, f"schema_version must be {RELEASE_SCHEMA}")
    unknown = set(data) - set(RELEASE_KEYS)
    _require(not unknown, f"unknown release key(s): {sorted(map(str, unknown))}")
    missing = [key for key in RELEASE_KEYS if key not in data and key not in _OPTIONAL_KEYS]
    _require(not missing, f"missing release key(s): {missing}")
    try:
        assert_committed_json_clean(data)
    except PrivacyLeakError as exc:
        raise ReleaseError(f"the release file is not clean for a committed file: {exc}") from None

    weights_raw = data["model_weights_sha256"]
    _require(isinstance(weights_raw, Mapping) and bool(weights_raw), "model_weights_sha256 must be a non-empty mapping")
    weights: dict[str, str] = {}
    for model_id, digest in weights_raw.items():
        _matching(model_id, _MODEL_ID, "model_weights_sha256 model id")
        weights[model_id] = _matching(digest, _HEX64, "model_weights_sha256 value")
    deployed = _matching(data["deployed_model_id"], _MODEL_ID, "deployed_model_id")
    baseline = _matching(data["baseline_model_id"], _MODEL_ID, "baseline_model_id")
    _require(deployed in weights, "model_weights_sha256 must list the deployed model")

    llm = _block(data, "llm", ("tag", "digest"))
    embedder = _block(data, "embedder", ("tag", "digest"))
    cohort = _block(data, "cohort", ("gdc_release", "label_csv_sha256", "selection_sha256"))
    count = data["test_access_count"]
    _require(isinstance(count, int) and not isinstance(count, bool) and count >= 0, "test_access_count must be an integer >= 0")

    return Release(
        schema_version=RELEASE_SCHEMA,
        release=_text(data["release"], "release"),
        deployed_model_id=deployed,
        baseline_model_id=baseline,
        model_weights_sha256=weights,
        inference_pipeline_version=_text(data["inference_pipeline_version"], "inference_pipeline_version"),
        llm={"tag": _text(llm["tag"], "llm.tag"), "digest": _matching(llm["digest"], _LLM_DIGEST, "llm.digest")},
        embedder={"tag": _text(embedder["tag"], "embedder.tag"), "digest": _text(embedder["digest"], "embedder.digest")},
        index_id=_matching(data["index_id"], _INDEX_ID, "index_id"),
        kg_version=_text(data["kg_version"], "kg_version"),
        rcfg_id=_matching(data["rcfg_id"], _RCFG_ID, "rcfg_id"),
        gcfg_id=_matching(data["gcfg_id"], _GCFG_ID, "gcfg_id"),
        cohort={
            "gdc_release": _text(cohort["gdc_release"], "cohort.gdc_release"),
            "label_csv_sha256": _matching(cohort["label_csv_sha256"], _HEX64, "cohort.label_csv_sha256"),
            "selection_sha256": _matching(cohort["selection_sha256"], _HEX64, "cohort.selection_sha256"),
        },
        test_access_count=count,
        frozen_tree=_parse_frozen_tree(data["frozen_tree"]),
        demo=_parse_demo(data.get("demo", {})),
    )


def load_release(path: str | Path) -> Release:
    """Read and validate ``release_v1.yaml``.

    Rejects a wrong schema, a malformed ``idx_``/``rcfg_``/``gcfg_``/sha256 value, an unknown key, a demo block
    that could hold a slide id, and any absolute path or barcode (``assert_committed_json_clean`` over the
    loaded mapping).  The error text never echoes the path.
    """
    try:
        raw = Path(path).read_bytes()
    except OSError:
        raise ReleaseError("the release file could not be read") from None
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError:
        raise ReleaseError("the release file is not valid YAML") from None
    return parse_release(data)


def dump_release(path: str | Path, release: Release) -> Path:
    """Write *release* atomically (temporary file in the same directory, then ``os.replace``) in D-02 key order.

    The mapping is scanned with ``assert_committed_json_clean`` before anything touches the disk.
    """
    mapping = release.to_mapping()
    try:
        assert_committed_json_clean(mapping)
    except PrivacyLeakError as exc:
        raise ReleaseError(f"refusing to write a release file that is not clean for a committed file: {exc}") from None
    text = yaml.safe_dump(mapping, sort_keys=False, allow_unicode=True, default_flow_style=False, width=1000)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise
    return target


# ---------------------------------------------------------------------------------- the checks
def _check_frozen_tree(release: Release, tree: FrozenTree) -> list[str]:
    """Check 1 (D-03): the recomputed tree against ``release.frozen_tree``, naming every differing file."""
    recorded = dict(release.frozen_tree.files)
    current = dict(tree.files)
    issues = [f"frozen tree: removed {rel}" for rel in sorted(recorded.keys() - current.keys())]
    issues += [f"frozen tree: added {rel}" for rel in sorted(current.keys() - recorded.keys())]
    issues += [
        f"frozen tree: changed {rel}"
        for rel in sorted(recorded.keys() & current.keys())
        if recorded[rel] != current[rel]
    ]
    if not issues and tree.sha256 != release.frozen_tree.sha256:
        issues.append("frozen tree: sha256 differs from the recorded value although the file listing matches")
    return issues


def _collect(
    repo_root_path: Path,
    release: Release,
    probes: object | None,
    lister: Lister | None,
) -> tuple[list[str], FrozenTree]:
    del probes  # checks 2 and 3 arrive with the probe seam (Task 2)
    tree = compute_frozen_tree(repo_root_path, release.frozen_tree.patterns, lister=lister)
    return _check_frozen_tree(release, tree), tree


def check_release(
    repo_root: Path,
    release: Release,
    probes: object | None = None,
    *,
    lister: Lister | None = None,
) -> list[str]:
    """Run the D-03 checks; an empty list means the release holds.

    Item 1, the frozen-tree hash, names every added, removed or changed file.
    """
    return _collect(Path(repo_root), release, probes, lister)[0]


# ---------------------------------------------------------------------------------- CLI
class _UsageError(Exception):
    """Raised by the parser instead of ``SystemExit`` so usage errors become one JSON object."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise _UsageError(message)


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="python -m wsi_ai.release", description="Check the D-02/D-03 release manifest.")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    check = sub.add_parser("check", help="recompute the frozen tree and report every difference (exit 0 ok, 1 issues)")
    check.add_argument("--release", required=True, help="path to release_v1.yaml")
    check.add_argument("--repo-root", default=None, help="repository root (default: the wsi_ai repository root)")
    return parser


def _emit_usage_error(command: str | None, code: str, message: str) -> int:
    payload = {"ok": False, "command": command, "error": {"code": code, "message": message}}
    sys.stderr.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
    sys.stderr.flush()
    return EXIT_USAGE


def _run_check(args: argparse.Namespace) -> int:
    release = load_release(args.release)
    root = Path(args.repo_root) if args.repo_root else repo_root()
    issues, tree = _collect(root, release, None, None)
    payload = {"ok": not issues, "command": "check", "issues": issues, "frozen_tree_sha256": tree.sha256}
    sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return EXIT_OK if not issues else EXIT_ISSUES


def main(argv: Sequence[str] | None = None) -> int:
    """``python -m wsi_ai.release check --release PATH``: one JSON object on stdout, exit 0 ok, 1 issues, 2 usage.

    A usage error, an unreadable or invalid release file and a repository that is not a git work tree all
    exit 2 with one JSON object on stderr.
    """
    try:
        args = _build_parser().parse_args(argv)
    except _UsageError as exc:
        return _emit_usage_error(None, "usage", str(exc))
    try:
        return _run_check(args)
    except (ReleaseError, PathConfigError) as exc:
        return _emit_usage_error(args.command, "release_error", str(exc))


if __name__ == "__main__":
    sys.exit(main())
