"""One write path for every Phase 18 committed JSON (D-05, D-05a, user decision 2).

Torch-free: the standard library plus :mod:`wsi_ai.privacy` and :mod:`wsi_ai.runtime.paths`.
Every Phase 18 writer of a committed JSON calls :func:`write_committed_json`, which refuses a
payload without a string ``schema`` key (the dispatch key of the Phase 4 benchmark guard),
scans the payload with :func:`wsi_ai.privacy.assert_committed_json_clean` *before* anything
touches the disk, and publishes the file atomically (temporary file in the same directory,
then :func:`os.replace`).  A refused payload therefore leaves neither a file nor a temporary.

Approved deviation, user decision 2 (user-approved 2026-10-21): committed JSON and docs spell
host roots with the placeholders ``$REPO``, ``$CLONE``, ``$DATA_ROOT``, ``$TMP`` and ``$RUNS``
instead of D-05a's ``<repo>``/``<clone>``/``<data-root>`` spelling.  Same intent; the angle
bracket form is rejected by the committed-JSON scan (research F-1), the ``$`` form passes.
:func:`placeholderize` turns absolute roots into those placeholders, longest root first, and
raises when an absolute path is still left in the text.

Also here: :func:`resolve_pointer` (RFC 6901, the one allowed hand-roll), the honesty-label helpers
:func:`honesty_tokens` / :func:`normalize_honesty` over ``wsi_ai.evaluation.run_manifest.HONESTY_LEVELS``
(imported lazily so this module keeps its stdlib-plus-privacy-plus-paths dependency set), :func:`git_state`
(argv-only git calls) and the single test-double definition of Phase 18 (:data:`TEST_DOUBLE_SWITCHES`,
:func:`active_test_doubles`), so that a measurement taken with any double active can never be labelled
``REAL-VERIFIED`` (R-32, D-05).

Error messages never echo a path or any other payload text.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

from wsi_ai.privacy import assert_committed_json_clean
from wsi_ai.runtime.paths import is_absolute_path_string

#: The placeholder spellings of committed JSON and docs (user decision 2 replaces D-05a's ``<repo>`` forms).
PLACEHOLDERS = ("$REPO", "$CLONE", "$DATA_ROOT", "$TMP", "$RUNS")

#: The schema names every Phase 18 committed JSON carries as its top-level ``schema`` key (F-1).
PHASE18_SCHEMAS = frozenset(
    {
        "bottlenecks/1",
        "api-latency/1",
        "inference-e2e/1",
        "phase18-perf/1",
        "repro-run/1",
        "demo-smoke/1",
        "report-sources/1",
        "test-counts/1",
    }
)

#: ``*.perf.json`` is git-ignored (machine-specific timings); a committed writer must never target it.
_PERF_SUFFIX = ".perf.json"

#: Values of a boolean switch that count as "on" (case-insensitive).
_TRUTHY = frozenset({"1", "true", "yes", "on"})

#: Boolean test-double switches: the switch is a double when its value is truthy.
_BOOLEAN_DOUBLE_SWITCHES = ("WSI_ALLOW_SYNTHETIC_CORPUS", "WSI_ALLOW_SYNTHETIC_MODELS", "WSI_ALLOW_FAKE_LLM")

#: Value-selected test-double switches: ``switch -> value`` that selects the double (case-insensitive).
_VALUE_DOUBLE_SWITCHES = {
    "WSI_LLM_PROVIDER": "fake",
    "WSI_RETRIEVER": "fixture",
    "WSI_ASSISTANT_QUERY_EMBEDDER": "fake",
}

#: Every environment switch that turns a test double on; the one Phase 18 definition (R-32).
TEST_DOUBLE_SWITCHES = tuple(sorted((*_BOOLEAN_DOUBLE_SWITCHES, *_VALUE_DOUBLE_SWITCHES)))

#: Characters that end a path-like token when the leftover scan looks for absolute paths.
_TOKEN = re.compile(r"[^\s\"'=,;:()\[\]{}<>|`]+")


def _root_strings(roots: Mapping[str, Path]) -> list[tuple[str, str]]:
    """``(root string, placeholder)`` pairs, longest root first; validates the mapping."""
    pairs: dict[str, str] = {}
    for placeholder, root in roots.items():
        if placeholder not in PLACEHOLDERS:
            raise ValueError("unknown placeholder; expected one of " + ", ".join(PLACEHOLDERS))
        path = Path(root)
        if not path.is_absolute():
            raise ValueError(f"the root of {placeholder} must be an absolute path")
        for candidate in (path, path.resolve()):
            text = candidate.as_posix().rstrip("/")
            if not text:
                raise ValueError(f"the root of {placeholder} is the filesystem root; refused as too broad")
            pairs.setdefault(text, placeholder)
    return sorted(pairs.items(), key=lambda item: (-len(item[0]), item[0]))


def placeholderize(text: str, roots: Mapping[str, Path]) -> str:
    """Replace every absolute *roots* prefix in *text* by its placeholder, longest root first.

    *roots* maps a placeholder from :data:`PLACEHOLDERS` to an absolute directory.  A root only
    matches on a path boundary (``/a/b`` does not match ``/a/bc`` or ``/x/a/b``).  The replacement
    is one pass, so a placeholder is never rewritten again.  Raises :class:`ValueError` (without
    echoing the text) when an absolute path remains after the replacement.
    """
    pairs = _root_strings(roots)
    result = text
    if pairs:
        mapping = dict(pairs)
        alternatives = "|".join(re.escape(root) for root, _ in pairs)
        pattern = re.compile(rf"(?<![\w./\-])(?:{alternatives})(?![\w\-])")
        result = pattern.sub(lambda match: mapping[match.group(0)], result)
    leftover = [token for token in _TOKEN.findall(result) if is_absolute_path_string(token)]
    if leftover or is_absolute_path_string(result):
        raise ValueError(f"an absolute path remains after placeholderizing ({max(len(leftover), 1)} occurrence(s))")
    return result


def write_committed_json(path: str | Path, payload: Mapping[str, object]) -> Path:
    """Write *payload* as a committed JSON file at *path* and return the path.

    Refuses (before any byte is written): a payload without a string ``schema`` key (:class:`ValueError`),
    a file name ending in ``.perf.json`` (:class:`ValueError`, that suffix is git-ignored), and any payload
    the committed-JSON scan flags (:class:`wsi_ai.privacy.PrivacyLeakError`).  The file is UTF-8,
    ``ensure_ascii=False``, two-space indented, newline terminated, and appears atomically.
    """
    target = Path(path)
    if target.name.endswith(_PERF_SUFFIX):
        raise ValueError(f"refusing to write a committed JSON named *{_PERF_SUFFIX} (git-ignored)")
    if not isinstance(payload, Mapping) or not isinstance(payload.get("schema"), str):
        raise ValueError("a committed JSON payload must be a mapping with a string 'schema' key")
    assert_committed_json_clean(payload)
    text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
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


# --------------------------------------------------------------------------- JSON pointer (RFC 6901)
class PointerError(LookupError):
    """A JSON pointer is malformed or does not resolve; the argument is the pointer, never document content."""


_ARRAY_INDEX = re.compile(r"^(0|[1-9][0-9]*)$")


def _pointer_tokens(pointer: str) -> list[str]:
    if not isinstance(pointer, str):
        raise PointerError(str(pointer))
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise PointerError(pointer)
    tokens: list[str] = []
    for raw in pointer[1:].split("/"):
        if re.search(r"~(?![01])", raw):
            raise PointerError(pointer)
        tokens.append(raw.replace("~1", "/").replace("~0", "~"))
    return tokens


def resolve_pointer(doc: object, pointer: str) -> object:
    """Return the value *pointer* (RFC 6901, ``~0``/``~1`` unescaped) addresses inside *doc*.

    The empty pointer is the whole document.  Raises :class:`PointerError` for a malformed pointer, a
    missing object key, or a list index that is not a canonical non-negative integer inside the list
    (``-`` and leading zeros are refused).
    """
    current = doc
    for token in _pointer_tokens(pointer):
        if isinstance(current, Mapping):
            if token not in current:
                raise PointerError(pointer)
            current = current[token]
        elif isinstance(current, list):
            if not _ARRAY_INDEX.match(token) or int(token) >= len(current):
                raise PointerError(pointer)
            current = current[int(token)]
        else:
            raise PointerError(pointer)
    return current


# --------------------------------------------------------------------------- honesty vocabulary
def _honesty_levels() -> tuple[str, ...]:
    """The Phase 5 vocabulary, imported on first use so the module import stays minimal (18-03 decision)."""
    from wsi_ai.evaluation.run_manifest import HONESTY_LEVELS

    return tuple(HONESTY_LEVELS)


def honesty_tokens(value: str) -> list[str]:
    """Every ``HONESTY_LEVELS`` token in *value*, in order of appearance (research F-9).

    Real artefact strings are not always a bare token, e.g. ``"REAL-VERIFIED (retrieval mechanics ...)"`` or
    ``"SYNTHETIC-TESTED content (...); REAL-VERIFIED runtime"``.  More than one token means a mixed label;
    consumers treat a mixed label as its lowest level.  Raises :class:`ValueError` when no token is found.
    """
    levels = _honesty_levels()
    alternatives = "|".join(re.escape(level) for level in sorted(levels, key=len, reverse=True))
    pattern = re.compile(rf"(?<![A-Za-z0-9-])({alternatives})(?![A-Za-z0-9-])")
    tokens = pattern.findall(value) if isinstance(value, str) else []
    if not tokens:
        raise ValueError("no honesty level token found; expected one of " + ", ".join(levels))
    return tokens


def normalize_honesty(value: str) -> str:
    """The leading honesty token of *value* (see :func:`honesty_tokens`; mixed labels are reported there)."""
    return honesty_tokens(value)[0]


# --------------------------------------------------------------------------- git state
class GitState(NamedTuple):
    """``(commit, dirty)``; both ``None`` when git is unavailable or *repo_root* is not a work tree."""

    commit: str | None
    dirty: bool | None


def _git_text(argv: list[str], cwd: Path) -> str | None:
    try:
        result = subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def git_state(repo_root: str | Path) -> GitState:
    """The HEAD sha and whether the work tree has uncommitted changes (argv-only git, no shell, 30 s timeout)."""
    root = Path(repo_root)
    commit = _git_text(["git", "rev-parse", "HEAD"], root)
    if commit is None or not commit.strip():
        return GitState(None, None)
    status = _git_text(["git", "status", "--porcelain"], root)
    return GitState(commit.strip(), None if status is None else bool(status.strip()))


# --------------------------------------------------------------------------- test doubles (R-32)
def active_test_doubles(environ: Mapping[str, str]) -> list[str]:
    """Sorted names (never values) of the test-double switches that are on in *environ*.

    On: ``WSI_ALLOW_SYNTHETIC_CORPUS`` / ``WSI_ALLOW_SYNTHETIC_MODELS`` / ``WSI_ALLOW_FAKE_LLM`` with a truthy
    value (1/true/yes/on, any case), ``WSI_LLM_PROVIDER=fake``, ``WSI_RETRIEVER=fixture`` and
    ``WSI_ASSISTANT_QUERY_EMBEDDER=fake``.  A measurement taken while this is non-empty is never ``REAL-VERIFIED``.
    """
    active: list[str] = []
    for name in _BOOLEAN_DOUBLE_SWITCHES:
        if str(environ.get(name, "")).strip().lower() in _TRUTHY:
            active.append(name)
    for name, double in _VALUE_DOUBLE_SWITCHES.items():
        if str(environ.get(name, "")).strip().lower() == double:
            active.append(name)
    return sorted(active)
