"""Guarded paths and canonical byte writers for the TCGA-NSCLC cohort (Phase 6, D-13a, D-33).

Stdlib only (D-01).  ``ensure_within`` is the single root-confinement check that every
download, prune, QC and ``add-failure`` step calls before it opens, writes, moves or renames
anything; ``atomic_write_bytes`` is the one way an output file is replaced.  The canonical
writers (JSON, CSV, JSONL, floats, digests) are added alongside in the same module so that every
hashed artifact has exactly one byte-level definition.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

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
