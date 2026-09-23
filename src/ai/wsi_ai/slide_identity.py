"""Opaque slide identity and file-version helpers.

Single implementation shared by the backend slide registry, the AI worker, and
experiment scripts, so every component derives the same ``slide_id`` and
``slide_version`` for the same file.

* ``slide_id`` = ``"slide_" + sha256(path relative to the data root)[:16]``.
  It never embeds an absolute path and is stable for an unchanged location.
* ``slide_version`` = ``"size:mtime_ns:inode"``. It changes when the file
  content is replaced, which invalidates derived artifacts (manifests,
  feature caches, inference results).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

SLIDE_ID_PATTERN = re.compile(r"^slide_[0-9a-f]{16}$")


def compute_slide_id(relative_path: str | Path) -> str:
    """Derive the opaque slide ID from a path relative to the data root."""
    rel = Path(relative_path)
    if rel.is_absolute():
        raise ValueError("compute_slide_id expects a path relative to the data root.")
    digest = hashlib.sha256(rel.as_posix().encode("utf-8")).hexdigest()[:16]
    return f"slide_{digest}"


def slide_file_version(path: str | Path) -> str:
    """Return the ``size:mtime_ns:inode`` version string of a slide file."""
    st = Path(path).stat()
    return f"{st.st_size}:{st.st_mtime_ns}:{st.st_ino}"


def is_valid_slide_id(slide_id: str) -> bool:
    return bool(SLIDE_ID_PATTERN.match(slide_id))
