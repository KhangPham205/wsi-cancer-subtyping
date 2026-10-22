"""Opaque slide identity and file-version helpers.

Single implementation shared by the backend slide registry, the AI worker, and
experiment scripts, so every component derives the same ``slide_id`` and
``slide_version`` for the same file.

* ``slide_id`` = ``"slide_" + sha256(path relative to the data root)[:16]``.
  It never embeds an absolute path and is stable for an unchanged location.
* ``slide_version`` = ``"size:mtime_ns:inode"``. It changes when the file
  content is replaced, which invalidates derived artifacts (manifests,
  feature caches, inference results).
* ``public_display_name`` = the only name an API may show for a slide: a TCGA
  barcode or GDC UUID in the path is replaced by a short opaque label (DATA-06).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path, PurePosixPath

from wsi_ai import privacy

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


def public_display_name(relative_path: str | PurePosixPath, slide_id: str) -> str:
    """The display name an API may show for the slide at *relative_path* (D-49).

    A path part holding a TCGA barcode gives ``"TCGA slide <8 hex>"``; else a part
    holding a GDC UUID gives ``"Slide <8 hex>"``; else the plain file stem. The
    8 hex digits come from the opaque ``slide_id``, never from the file name.
    """
    normalised = str(relative_path).replace("\\", "/")
    parts = PurePosixPath(normalised).parts
    if any(privacy.TCGA_BARCODE.search(part) for part in parts):
        return f"TCGA slide {slide_id[6:14]}"
    if any(privacy.GDC_UUID.search(part) for part in parts):
        return f"Slide {slide_id[6:14]}"
    return PurePosixPath(normalised).stem
