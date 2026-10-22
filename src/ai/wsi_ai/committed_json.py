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

Error messages never echo a path or any other payload text.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from pathlib import Path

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
