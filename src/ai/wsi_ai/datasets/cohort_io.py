"""Guarded paths and canonical byte writers for the TCGA-NSCLC cohort (Phase 6, D-13a, D-33).

Stdlib only (D-01).  ``ensure_within`` is the single root-confinement check that every
download, prune, QC and ``add-failure`` step calls before it opens, writes, moves or renames
anything; ``atomic_write_bytes`` is the one way an output file is replaced.  The canonical
writers (JSON, CSV, JSONL, floats, digests) are added alongside in the same module so that every
hashed artifact has exactly one byte-level definition.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import secrets
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from wsi_ai.datasets.errors import UnsafePathError


def _prefix_parts(root: Path, candidate: Path) -> tuple[str, ...] | None:
    """Parts of *candidate* below *root* compared lexically, or ``None`` when it is not below it."""
    cand_parts = _absolute_parts(candidate)
    for root_form in (Path(os.path.abspath(root)), root.resolve()):
        root_parts = root_form.parts
        if cand_parts[: len(root_parts)] == root_parts:
            return cand_parts[len(root_parts) :]
    return None


def _absolute_parts(path: Path) -> tuple[str, ...]:
    """Parts of *path* made absolute without normalising ``..`` or following symlinks."""
    return (path if path.is_absolute() else Path.cwd() / path).parts


def ensure_within(root: Path, candidate: Path) -> Path:
    """Return the resolved *candidate* if it lies inside *root* with no symlinked component below it.

    Both paths are resolved; the candidate must equal ``root.resolve()`` or sit inside it.  Every
    existing component between the root and the candidate is then walked (``..`` is applied
    physically) and a symlink anywhere below the root -- including a dangling one or the final
    file -- is refused.  Raises :class:`UnsafePathError` (``E_UNSAFE_PATH``) before anything is
    opened; the message carries no path text (D-57).
    """
    root_resolved = Path(root).resolve()
    candidate = Path(candidate)
    resolved = candidate.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise UnsafePathError("path escapes its root")
    parts = _prefix_parts(Path(root), candidate)
    if parts is None:
        raise UnsafePathError("path does not lie below its root without a symlinked ancestor")
    current = root_resolved
    for part in parts:
        if part == "..":
            current = current.parent
            if current != root_resolved and root_resolved not in current.parents:
                raise UnsafePathError("path escapes its root")
            continue
        current = current / part
        if current.is_symlink():
            raise UnsafePathError("path has a symlinked component")
    if current != resolved:
        raise UnsafePathError("path changed while it was being checked")
    return resolved


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write *data* to *path* through a sibling temp file and ``os.replace`` (D-33).

    The temp file is ``<name>.tmp-<pid>-<hex>``, flushed and fsynced before the replace; the
    directory fsync is best effort and ignores ``OSError`` (ntfs3, RESEARCH Pitfall 14).  A failure
    removes the temp file and leaves any previous *path* untouched.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}")
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    try:
        fd = os.open(path.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


# --------------------------------------------------------------------------- canonical byte writers (D-33)
def canonical_json_bytes(obj: Any) -> bytes:
    """``json.dumps(sort_keys=True, ensure_ascii=False, separators=(",", ":"))`` + ``"\\n"`` in UTF-8.

    NaN and infinity are refused (``ValueError``): they have no canonical JSON form.
    """
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return (text + "\n").encode("utf-8")


def fmt_float(x: float) -> str:
    """``repr(round(x, 6) + 0.0)``: six decimals at most and never ``-0.0`` (RESEARCH Pitfall 13)."""
    value = float(x)
    if not math.isfinite(value):
        raise ValueError("non-finite floats have no canonical text form")
    return repr(round(value, 6) + 0.0)


def _csv_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return fmt_float(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value
    raise TypeError(f"unsupported CSV cell type: {type(value).__name__}")


def csv_bytes(header: Sequence[str], rows: Iterable[Sequence[object]]) -> bytes:
    """UTF-8 CSV (no BOM) with ``\\n`` line ends and minimal quoting.

    ``None`` becomes an empty cell, booleans ``true``/``false``, floats go through :func:`fmt_float`, ints
    through ``str``; any other non-string cell is a ``TypeError`` and a ragged row a ``ValueError``.
    """
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(list(header))
    for row in rows:
        if len(row) != len(header):
            raise ValueError("CSV row length differs from the header")
        writer.writerow([_csv_cell(cell) for cell in row])
    return buffer.getvalue().encode("utf-8")


def jsonl_bytes(records: Iterable[Mapping[str, Any]]) -> bytes:
    """One canonical JSON object per line (see :func:`canonical_json_bytes`); no records give ``b""``."""
    return b"".join(canonical_json_bytes(record) for record in records)


def sha256_hex(data: bytes) -> str:
    """Lowercase hex sha256 of *data*."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk_bytes: int = 8 * 2**20) -> str:
    """Lowercase hex sha256 of the file at *path*, read in *chunk_bytes* chunks."""
    if chunk_bytes < 1:
        raise ValueError("chunk_bytes must be positive")
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(chunk_bytes):
            digest.update(chunk)
    return digest.hexdigest()
