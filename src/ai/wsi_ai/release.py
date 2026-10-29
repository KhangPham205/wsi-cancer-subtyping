"""D-02/D-03 release freeze: the frozen-tree hash, the release manifest model and the check CLI.

Torch-free: the standard library plus PyYAML and the ``wsi_ai`` helpers :mod:`wsi_ai.privacy` and
:mod:`wsi_ai.runtime.paths`.  Nothing here reads a model, an index or an LLM at import time; every external fact
the checks need (the Phase 17 fingerprints, the pipeline version, the active index, the weights digests) arrives
through the injectable :class:`ReleaseProbes` seam, so the module is testable on a fixture repository.  The default
probes import the owning code lazily and report an unavailable artefact as an issue, never a guessed value (D-01).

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
import datetime
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from wsi_ai.privacy import PrivacyLeakError, assert_committed_json_clean
from wsi_ai.runtime.paths import (
    RUN_ID_PATTERN,
    PathConfigError,
    experiments_runs_dir,
    models_dir,
    rag_indexes_dir,
    repo_root,
)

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

_AI = "src/ai/wsi_ai"
_CONFIGS = "experiments/configs"

#: The frozen-tree patterns of D-03 (repo-relative globs, no absolute path).  Every file whose content feeds an
#: identity (``feature_id``, ``inference_id``, ``idx_``, ``rcfg_``/``gcfg_``) or an evaluated protocol is listed,
#: so a post-freeze edit to any of them needs a ``freeze --reason`` entry.  A pattern that matches no tracked file
#: (a Phase 17 artefact not written yet) is harmless: the candidate set is ``git ls-files``.
DEFAULT_FROZEN_PATTERNS: tuple[str, ...] = (
    # D-03 minimum list
    "knowledge/**",
    f"{_AI}/generation/prompts/**",
    f"{_AI}/generation/texts/**",
    f"{_AI}/inference/results.py",
    f"{_AI}/features/encoder_specs.py",
    f"{_CONFIGS}/eval_protocol.yaml",
    f"{_CONFIGS}/eval_rag_v1.yaml",
    f"{_CONFIGS}/tcga_nsclc_luad_lusc.yaml",
    f"{_CONFIGS}/ablation_table5.yaml",
    f"{_CONFIGS}/tcga_nsclc_shared_hparams.yaml",
    # evaluated protocols: the Phase 16 held-out protocol and the Phase 17 RAG protocol with its research ledger
    f"{_CONFIGS}/heldout_eval.yaml",
    f"{_CONFIGS}/eval_protocol_rag.yaml",
    f"{_CONFIGS}/eval_protocol_rag.frozen.json",
    # Phase 13: the generation modules and every file hashed by RULESET_SHA256 / the router (RULESET_FILES, ROUTER_FILES)
    f"{_AI}/generation/__init__.py",
    f"{_AI}/generation/llm_specs.py",
    f"{_AI}/generation/versions.py",
    f"{_AI}/generation/router.py",
    f"{_AI}/generation/router_patterns.py",
    f"{_AI}/generation/sanitize.py",
    f"{_AI}/generation/safety/__init__.py",
    f"{_AI}/generation/safety/normalize.py",
    f"{_AI}/generation/safety/rules_common.py",
    f"{_AI}/generation/safety/rules_en.py",
    f"{_AI}/generation/safety/rules_vi.py",
    f"{_AI}/generation/safety/ruleset.py",
    f"{_AI}/generation/safety/citations.py",
    f"{_AI}/generation/safety/engine.py",
    f"{_AI}/generation/safety/evidence_checks.py",
    f"{_AI}/generation/safety/repair.py",
    f"{_AI}/text/normalize.py",
    f"{_AI}/privacy.py",
    # identity-bearing modules (feature_id, patch manifest, inference_id, knowledge ids, retriever identity)
    f"{_AI}/features/feature_store.py",
    f"{_AI}/imaging/patch_manifest.py",
    f"{_AI}/knowledge/identity.py",
    f"{_AI}/retrieval/__init__.py",
    f"{_AI}/retrieval/config.py",
    f"{_AI}/retrieval/evidence_pack.py",
    # identity-adjacent knowledge/retrieval modules: every source pinned by tests/fixtures/knowledge/version_pins.json
    # (bytes pinned against CHUNKER_VERSION, KG_COMPILER_VERSION, NORMALIZER_VERSION, ...) plus the index builder,
    # the embedders, the JATS reader, the chunk payload schema and the selection rule
    f"{_AI}/knowledge/chunking.py",
    f"{_AI}/knowledge/kg.py",
    f"{_AI}/knowledge/dosage.py",
    f"{_AI}/knowledge/quarantine.py",
    f"{_AI}/knowledge/normalizers/*.py",
    f"{_AI}/knowledge/payload.py",
    f"{_AI}/knowledge/index_build.py",
    f"{_AI}/knowledge/embedders.py",
    f"{_AI}/knowledge/_jats.py",
    f"{_AI}/retrieval/selection.py",
)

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

    def to_mapping(self) -> dict[str, Any]:
        """The block as plain data in the D-02 order (what a freeze writes)."""
        return {
            "algorithm": self.algorithm,
            "sha256": self.sha256,
            "patterns": list(self.patterns),
            "files": [{"path": path, "sha256": digest} for path, digest in self.files],
            "history": [{"at": entry.at, "reason": entry.reason} for entry in self.history],
        }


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
            "frozen_tree": self.frozen_tree.to_mapping(),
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


_ROLE_LABEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}$")
_LANGUAGE = re.compile(r"^[a-z]{2,3}$")
DEMO_KEY_ORDER: tuple[str, ...] = ("roles", "slide_ids_sha256", "languages")


def _label_list(raw: Any, pattern: re.Pattern[str], name: str) -> list[str]:
    _require(isinstance(raw, (list, tuple)) and bool(raw), f"demo.{name} must be a non-empty list")
    items = list(raw)
    for item in items:
        _matching(item, pattern, f"demo.{name} entry")
    _require(len(set(items)) == len(items), f"demo.{name} lists an entry twice")
    return items


def _validated_demo(raw: Mapping[str, Any]) -> dict[str, Any]:
    """A complete demo block (D-44, user decision 6): role labels, the slide-id digest and languages only."""
    _require(set(raw) == set(DEMO_KEY_ORDER), f"demo must have exactly the keys {list(DEMO_KEY_ORDER)}")
    return {
        "roles": _label_list(raw["roles"], _ROLE_LABEL, "roles"),
        "slide_ids_sha256": _matching(raw["slide_ids_sha256"], _HEX64, "demo.slide_ids_sha256"),
        "languages": _label_list(raw["languages"], _LANGUAGE, "languages"),
    }


def _parse_demo(raw: Any) -> dict[str, Any]:
    _require(isinstance(raw, Mapping), "demo must be a mapping")
    _require(
        set(raw) <= set(DEMO_KEY_ORDER),
        "demo may hold only roles, slide_ids_sha256 and languages (never a slide id, user decision 6)",
    )
    return _validated_demo(raw) if raw else {}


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
    return _atomic_write_text(Path(path), _dump_yaml(mapping))


def _dump_yaml(mapping: Mapping[str, Any]) -> str:
    return yaml.safe_dump(mapping, sort_keys=False, allow_unicode=True, default_flow_style=False, width=1000)


def _atomic_write_text(target: Path, text: str) -> Path:
    """Write *text* to *target* through a temporary file in the same directory and ``os.replace``."""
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



# ---------------------------------------------------------------------------------- probes (checks 2 and 3)
class ProbeUnavailable(Exception):
    """An external fact a check needs does not exist (yet): *owner* names the plan that produces it."""

    def __init__(self, owner: str, detail: str) -> None:
        super().__init__(f"unavailable (owner {owner}): {detail}")
        self.owner = owner
        self.detail = detail


@dataclass(frozen=True)
class ReleaseProbes:
    """The external facts checks 2 and 3 compare against the release (the injectable seam, D-01/D-03).

    A probe either returns the fact or raises :class:`ProbeUnavailable`; it never returns a default.
    """

    #: ``{"rcfg_id": ..., "gcfg_id": ...}`` recomputed through Phase 17's own functions.
    fingerprints: Callable[[], Mapping[str, str]]
    #: ``INFERENCE_PIPELINE_VERSION`` of the code.
    inference_pipeline_version: Callable[[], str]
    #: the index id ``active.json`` points at.
    active_index_id: Callable[[], str | None]
    #: ``model_id -> weights sha256`` as recorded by the model registry.
    registry_weights_sha256: Callable[[str], str]
    #: ``model_id -> weights sha256`` of the model Phase 16 evaluated.
    evaluated_weights_sha256: Callable[[str], str]


#: The Phase 17 entry point the default fingerprint probe calls: a no-argument function of
#: ``wsi_ai.evaluation.rag_run`` returning ``{"rcfg": ..., "gcfg": ...}`` (or ``rcfg_id``/``gcfg_id``) computed
#: with ``records.config_fingerprint`` over the current configuration.  17-08 shipped only ``compute_fingerprints``;
#: 18-21 added the no-argument ``live_fingerprints`` (it returns ``rcfg``/``gcfg``, which the probe accepts).  Absent or
#: failing, the probe reports "unavailable"; it never defaults.
RAG_RUN_LIVE_FINGERPRINTS = "live_fingerprints"

_FINGERPRINT_OWNER = "17-05/17-08"
_INDEX_OWNER = "11-31"
_REGISTRY_OWNER = "09-02"
_EVALUATED_OWNER = "16-02"
_PIPELINE_OWNER = "09-02"


def _read_json_object(path: Path, owner: str, what: str) -> Mapping[str, Any]:
    try:
        data = json.loads(path.read_bytes())
    except (OSError, ValueError):
        raise ProbeUnavailable(owner, f"{what} is missing or not valid JSON") from None
    if not isinstance(data, Mapping):
        raise ProbeUnavailable(owner, f"{what} is not a JSON object")
    return data


def _hex_or_unavailable(value: Any, owner: str, what: str) -> str:
    if not (isinstance(value, str) and _HEX64.fullmatch(value)):
        raise ProbeUnavailable(owner, f"{what} holds no 64-hex weights sha256")
    return value


def _checked_model_id(model_id: str, owner: str) -> str:
    if not (isinstance(model_id, str) and _MODEL_ID.fullmatch(model_id)):
        raise ProbeUnavailable(owner, "the model id is malformed")
    return model_id


def default_probes(
    repo_root: Path | None = None,
    *,
    models_dir_path: Path | None = None,
    indexes_dir_path: Path | None = None,
    runs_dir_path: Path | None = None,
) -> ReleaseProbes:
    """The probes over the real artefacts; each reports ``unavailable (owner <plan>)`` instead of guessing.

    The data directories resolve through :mod:`wsi_ai.runtime.paths` (R-25) unless a keyword overrides them;
    *repo_root* is accepted for symmetry with :func:`check_release` and is not consulted.  Phase 17 and the
    inference/knowledge code are imported lazily inside each probe, so importing this module stays torch-free.
    """
    del repo_root

    def fingerprints() -> Mapping[str, str]:
        try:
            from wsi_ai.evaluation import rag_run  # Phase 17 (17-08), absent on a branch that has not executed it
        except ImportError:
            raise ProbeUnavailable(_FINGERPRINT_OWNER, "wsi_ai.evaluation.rag_run is not importable") from None
        live = getattr(rag_run, RAG_RUN_LIVE_FINGERPRINTS, None)
        if not callable(live):
            raise ProbeUnavailable(_FINGERPRINT_OWNER, f"rag_run exposes no {RAG_RUN_LIVE_FINGERPRINTS}()")
        try:
            result = live()
        except ProbeUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001 - a missing index/freeze file or an unreachable Ollama: unavailable, never a default
            code = getattr(exc, "error_code", type(exc).__name__)
            raise ProbeUnavailable(_FINGERPRINT_OWNER, f"rag_run.{RAG_RUN_LIVE_FINGERPRINTS}() could not be computed ({code})") from None
        if not isinstance(result, Mapping):
            raise ProbeUnavailable(_FINGERPRINT_OWNER, f"rag_run.{RAG_RUN_LIVE_FINGERPRINTS}() returned no mapping")
        rcfg = result.get("rcfg_id", result.get("rcfg"))
        gcfg = result.get("gcfg_id", result.get("gcfg"))
        if not (isinstance(rcfg, str) and isinstance(gcfg, str)):
            raise ProbeUnavailable(_FINGERPRINT_OWNER, f"rag_run.{RAG_RUN_LIVE_FINGERPRINTS}() returned no rcfg/gcfg")
        return {"rcfg_id": rcfg, "gcfg_id": gcfg}

    def pipeline_version() -> str:
        try:
            from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION
        except ImportError:
            raise ProbeUnavailable(_PIPELINE_OWNER, "wsi_ai.inference.results is not importable") from None
        return INFERENCE_PIPELINE_VERSION

    def active_index() -> str | None:
        try:
            from wsi_ai.knowledge.index_files import read_active_index
        except ImportError:
            raise ProbeUnavailable(_INDEX_OWNER, "wsi_ai.knowledge.index_files is not importable") from None
        try:
            index_id = read_active_index(indexes_dir_path or rag_indexes_dir())
        except Exception as exc:
            reason = getattr(exc, "reason", type(exc).__name__)
            raise ProbeUnavailable(_INDEX_OWNER, f"the activation pointer is unreadable ({reason})") from None
        if index_id is None:
            raise ProbeUnavailable(_INDEX_OWNER, "no index is activated (active.json absent)")
        return index_id

    def registry_sha(model_id: str) -> str:
        _checked_model_id(model_id, _REGISTRY_OWNER)
        contract = _read_json_object(
            (models_dir_path or models_dir()) / model_id / "checkpoint.json", _REGISTRY_OWNER, f"the checkpoint of {model_id}"
        )
        return _hex_or_unavailable(contract.get("weights_sha256"), _REGISTRY_OWNER, f"the checkpoint of {model_id}")

    def evaluated_sha(model_id: str) -> str:
        _checked_model_id(model_id, _EVALUATED_OWNER)
        registered = _read_json_object(
            (models_dir_path or models_dir()) / model_id / "model_card.json", _EVALUATED_OWNER, f"the model card of {model_id}"
        )
        held_out = registered.get("held_out_test")
        if not (isinstance(held_out, Mapping) and held_out.get("status") == "evaluated"):
            raise ProbeUnavailable(_EVALUATED_OWNER, f"the model card of {model_id} is not evaluated")
        run_id = held_out.get("test_run_id")
        if not (isinstance(run_id, str) and RUN_ID_PATTERN.fullmatch(run_id)):
            raise ProbeUnavailable(_EVALUATED_OWNER, f"the model card of {model_id} names no held-out run")
        after = _read_json_object(
            (runs_dir_path or experiments_runs_dir()) / run_id / "model_cards" / f"{model_id}.after.json",
            _EVALUATED_OWNER,
            f"the evaluated card of {model_id}",
        )
        model = after.get("model")
        return _hex_or_unavailable(
            model.get("weights_sha256") if isinstance(model, Mapping) else None,
            _EVALUATED_OWNER,
            f"the evaluated card of {model_id}",
        )

    return ReleaseProbes(
        fingerprints=fingerprints,
        inference_pipeline_version=pipeline_version,
        active_index_id=active_index,
        registry_weights_sha256=registry_sha,
        evaluated_weights_sha256=evaluated_sha,
    )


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


def _ask(label: str, probe: Callable[..., Any], *args: Any) -> tuple[Any, str | None]:
    """Run one probe: ``(value, None)`` or ``(None, issue)``; an unavailable fact is an issue, never a default."""
    try:
        return probe(*args), None
    except ProbeUnavailable as exc:
        return None, f"{label}: {exc}"
    except Exception as exc:  # a broken probe is reported, never swallowed into a pass
        return None, f"{label}: probe failed ({type(exc).__name__})"


def _short(digest: object) -> str:
    return str(digest)[:12]


def _check_fingerprints(release: Release, probes: ReleaseProbes) -> list[str]:
    """Check 2 (D-03): rcfg_/gcfg_ recomputed through Phase 17 equal the release values."""
    live, issue = _ask("rcfg/gcfg", probes.fingerprints)
    if issue:
        return [issue]
    issues: list[str] = []
    for key, expected in (("rcfg_id", release.rcfg_id), ("gcfg_id", release.gcfg_id)):
        actual = live.get(key) if isinstance(live, Mapping) else None
        if actual != expected:
            issues.append(f"{key}: release {expected} != recomputed {actual}")
    return issues


def _check_identities(release: Release, probes: ReleaseProbes) -> list[str]:
    """Check 3 (D-03, R-29): pipeline version, active index and, per model, registry == Phase 16 evaluated == release."""
    issues: list[str] = []
    version, issue = _ask("inference_pipeline_version", probes.inference_pipeline_version)
    if issue:
        issues.append(issue)
    elif version != release.inference_pipeline_version:
        issues.append(f"inference_pipeline_version: release {release.inference_pipeline_version} != code {version}")

    index_id, issue = _ask("index_id", probes.active_index_id)
    if issue:
        issues.append(issue)
    elif index_id != release.index_id:
        issues.append(f"index_id: release {release.index_id} != active {index_id}")

    for model_id in sorted(release.model_weights_sha256):
        recorded = release.model_weights_sha256[model_id]
        for label, probe in (
            ("registry", probes.registry_weights_sha256),
            ("Phase 16 evaluated", probes.evaluated_weights_sha256),
        ):
            digest, issue = _ask(f"weights {model_id}", probe, model_id)
            if issue:
                issues.append(issue)
            elif digest != recorded:
                issues.append(
                    f"weights {model_id}: {label} sha256 {_short(digest)} != release {_short(recorded)}"
                )
    return issues


def _collect(
    repo_root_path: Path,
    release: Release,
    probes: ReleaseProbes | None,
    lister: Lister | None,
) -> tuple[list[str], FrozenTree]:
    tree = compute_frozen_tree(repo_root_path, release.frozen_tree.patterns, lister=lister)
    live = probes if probes is not None else default_probes(repo_root_path)
    issues = _check_frozen_tree(release, tree)
    issues += _check_fingerprints(release, live)
    issues += _check_identities(release, live)
    return issues, tree


def check_release(
    repo_root: Path,
    release: Release,
    probes: ReleaseProbes | None = None,
    *,
    lister: Lister | None = None,
) -> list[str]:
    """Run the three D-03 checks; an empty list means the release holds.

    1. the frozen-tree hash, naming every added, removed or changed file;
    2. ``rcfg_``/``gcfg_`` recomputed through Phase 17 equal the release values;
    3. ``INFERENCE_PIPELINE_VERSION``, the active ``index_id`` and, per model, registry weights sha256 ==
       Phase 16 evaluated sha256 == the release value (R-29).

    *probes* supplies the external facts of checks 2 and 3 (default: :func:`default_probes`, whose unavailable
    artefacts are issues, never guesses).
    """
    return _collect(Path(repo_root), release, probes, lister)[0]


# ---------------------------------------------------------------------------------- freeze and demo block
_TOP_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*\s*:")


def _read_text(path: str | Path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise ReleaseError("the release file could not be read") from None


def _load_text(text: str) -> Release:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        raise ReleaseError("the release file is not valid YAML") from None
    return parse_release(data)


def _replace_top_level_block(text: str, key: str, block: str) -> str:
    """Replace the top-level *key* block of *text* with *block* (or append it), leaving every other byte alone.

    The block runs from the ``key:`` line to the line before the next top-level key; blank and comment lines
    that trail it stay with what follows.
    """
    lines = text.splitlines(keepends=True)
    starts = [index for index, line in enumerate(lines) if _TOP_KEY.match(line)]
    start = next((index for index in starts if lines[index].split(":", 1)[0].strip() == key), None)
    if start is None:
        head = text if (not text or text.endswith("\n")) else text + "\n"
        return head + block
    end = next((index for index in starts if index > start), len(lines))
    while end - 1 > start and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
        end -= 1
    return "".join(lines[:start]) + block + "".join(lines[end:])


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def freeze_release(
    path: str | Path,
    repo_root: Path,
    reason: str,
    *,
    lister: Lister | None = None,
    now: Callable[[], str] | None = None,
) -> FrozenTreeRecord:
    """Re-freeze: recompute the frozen tree and append ``{at, reason}`` to ``frozen_tree.history`` (D-03).

    Only the ``frozen_tree`` block of the file is rewritten (``sha256``, ``files``, ``history``; the patterns
    stay); every other byte of ``release_v1.yaml`` is unchanged.  *reason* must be non-empty.  The new file is
    validated (schema, privacy scan) before the atomic replace.
    """
    why = reason.strip() if isinstance(reason, str) else ""
    if not why:
        raise ReleaseError("freeze needs a non-empty reason")
    text = _read_text(path)
    release = _load_text(text)
    tree = compute_frozen_tree(Path(repo_root), release.frozen_tree.patterns, lister=lister)
    entry = HistoryEntry(at=(now or _utc_now)(), reason=why)
    record = replace(
        release.frozen_tree,
        sha256=tree.sha256,
        files=tree.files,
        history=(*release.frozen_tree.history, entry),
    )
    new_text = _replace_top_level_block(text, "frozen_tree", _dump_yaml({"frozen_tree": record.to_mapping()}))
    if _load_text(new_text) != replace(release, frozen_tree=record):
        raise ReleaseError("the re-frozen release file would not round-trip; nothing was written")
    _atomic_write_text(Path(path), new_text)
    return record


def slide_ids_sha256(ids: Iterable[str]) -> str:
    """sha256 of the sorted slide ids joined by newlines (user decision 6): the demo block never lists an id."""
    values = list(ids)
    if not values or not all(isinstance(value, str) and value for value in values):
        raise ReleaseError("slide_ids_sha256 needs a non-empty collection of non-empty ids")
    if len(set(values)) != len(values):
        raise ReleaseError("slide_ids_sha256 was given a slide id twice")
    return hashlib.sha256("\n".join(sorted(values)).encode("utf-8")).hexdigest()


def write_demo_block(
    path: str | Path,
    roles: Sequence[str],
    slide_ids_sha256: str,
    languages: Sequence[str] = ("en", "vi"),
) -> Path:
    """Write the ``demo`` block: role labels, the slide-id digest and languages only (D-02, D-44, user decision 6).

    Only the ``demo`` block of the file changes (appended when absent).  A slide id, a barcode or an absolute
    path in a role label is refused by the committed-file privacy scan.
    """
    if isinstance(roles, str) or isinstance(languages, str):
        raise ReleaseError("roles and languages must be lists, not strings")
    demo = _validated_demo({"roles": list(roles), "slide_ids_sha256": slide_ids_sha256, "languages": list(languages)})
    try:
        assert_committed_json_clean(demo)
    except PrivacyLeakError as exc:
        raise ReleaseError(f"refusing a demo block that is not clean for a committed file: {exc}") from None
    text = _read_text(path)
    release = _load_text(text)
    new_text = _replace_top_level_block(text, "demo", _dump_yaml({"demo": demo}))
    if _load_text(new_text) != replace(release, demo=demo):
        raise ReleaseError("the release file with the new demo block would not round-trip; nothing was written")
    return _atomic_write_text(Path(path), new_text)


# ---------------------------------------------------------------------------------- CLI
class _UsageError(Exception):
    """Raised by the parser instead of ``SystemExit`` so usage errors become one JSON object."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise _UsageError(message)


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="python -m wsi_ai.release", description="Check or re-freeze the D-02/D-03 release manifest.")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    check = sub.add_parser("check", help="run the three D-03 checks and report every difference (exit 0 ok, 1 issues)")
    check.add_argument("--release", required=True, help="path to release_v1.yaml")
    check.add_argument("--repo-root", default=None, help="repository root (default: the wsi_ai repository root)")
    freeze = sub.add_parser("freeze", help="recompute the frozen tree and append a history entry (rewrites frozen_tree only)")
    freeze.add_argument("--release", required=True, help="path to release_v1.yaml")
    freeze.add_argument("--reason", required=True, help="why the frozen files changed (recorded in frozen_tree.history)")
    freeze.add_argument("--repo-root", default=None, help="repository root (default: the wsi_ai repository root)")
    return parser


def _emit_usage_error(command: str | None, code: str, message: str) -> int:
    payload = {"ok": False, "command": command, "error": {"code": code, "message": message}}
    sys.stderr.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
    sys.stderr.flush()
    return EXIT_USAGE


def _emit(payload: Mapping[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _root_of(args: argparse.Namespace) -> Path:
    return Path(args.repo_root) if args.repo_root else repo_root()


def _run_check(args: argparse.Namespace, probes: ReleaseProbes | None, lister: Lister | None) -> int:
    release = load_release(args.release)
    issues, tree = _collect(_root_of(args), release, probes, lister)
    _emit({"ok": not issues, "command": "check", "issues": issues, "frozen_tree_sha256": tree.sha256})
    return EXIT_OK if not issues else EXIT_ISSUES


def _run_freeze(args: argparse.Namespace, lister: Lister | None) -> int:
    record = freeze_release(args.release, _root_of(args), args.reason, lister=lister)
    _emit(
        {
            "ok": True,
            "command": "freeze",
            "frozen_tree_sha256": record.sha256,
            "files": len(record.files),
            "history_entries": len(record.history),
        }
    )
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    *,
    probes: ReleaseProbes | None = None,
    lister: Lister | None = None,
) -> int:
    """``python -m wsi_ai.release {check,freeze} --release PATH``: one JSON object on stdout.

    ``check`` exits 0 when every check holds and 1 when it ran and found issues; ``freeze`` exits 0 after
    rewriting ``frozen_tree``.  A usage error, an unreadable or invalid release file, an empty ``--reason`` and a
    repository that is not a git work tree all exit 2 with one JSON object on stderr.  *probes* and *lister* are
    the test seams (default: the real artefacts and ``git ls-files``).
    """
    try:
        args = _build_parser().parse_args(argv)
    except _UsageError as exc:
        return _emit_usage_error(None, "usage", str(exc))
    try:
        if args.command == "freeze":
            return _run_freeze(args, lister)
        return _run_check(args, probes, lister)
    except (ReleaseError, PathConfigError) as exc:
        return _emit_usage_error(args.command, "release_error", str(exc))


if __name__ == "__main__":
    sys.exit(main())
