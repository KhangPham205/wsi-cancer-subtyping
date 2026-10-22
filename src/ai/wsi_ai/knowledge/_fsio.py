"""Atomic writes and root confinement for knowledge files.

Same semantics as :mod:`wsi_ai.datasets.cohort_io` (``atomic_write_bytes``,
``ensure_within``), raising :class:`~wsi_ai.knowledge.errors.ConfigError`
(``unsafe_path``) instead.  stdlib only; messages never carry a path.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from wsi_ai.knowledge.errors import ConfigError


def _unsafe(message: str) -> ConfigError:
    return ConfigError(message, reason="unsafe_path")


def ensure_within(root: Path, target: Path) -> Path:
    """Return the resolved *target* if it lies inside *root* with no symlink below the root.

    *target* must be absolute (never resolved against the CWD) and may not contain a
    ``..`` component below the root.  Every existing component between the root and the
    target is checked, and a symlink anywhere below the root (including a dangling one
    or the final entry) is refused.
    """
    root_path = Path(root)
    target_path = Path(target)
    if not root_path.is_absolute() or not target_path.is_absolute():
        raise _unsafe("path must be absolute")
    root_resolved = root_path.resolve()
    parts: tuple[str, ...] | None = None
    for root_form in (Path(os.path.abspath(root_path)), root_resolved):
        if target_path.parts[: len(root_form.parts)] == root_form.parts:
            parts = target_path.parts[len(root_form.parts) :]
            break
    if parts is None:
        raise _unsafe("path escapes its root")
    if ".." in parts:
        raise _unsafe("path contains a parent-directory component")
    current = root_resolved
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise _unsafe("path has a symlinked component")
    resolved = target_path.resolve()
    if resolved != current or (resolved != root_resolved and root_resolved not in resolved.parents):
        raise _unsafe("path changed while it was being checked")
    return resolved


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write *data* to *path* through a sibling temp file, fsync and ``os.replace``.

    The directory fsync is best effort.  A failure removes the temp file and leaves
    any previous *path* untouched.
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
