"""Server-side slide discovery and stable, opaque slide IDs.

Design notes
------------
* The API never accepts a filesystem path — only an opaque ``slide_id``. Path
  traversal is therefore impossible at the API boundary; ``resolve`` still
  re-checks that the mapped path stays inside the data directory (defense in
  depth, e.g. a symlink retargeted after discovery).
* ``slide_id`` is derived from the slide's path relative to the data directory,
  so it is stable across restarts for an unchanged file location. Content
  changes are tracked separately by ``file_version`` (size + mtime + inode) for
  cache invalidation — see ``slide_manager``.
* Discovery is stat-only (no OpenSlide open) so listing stays cheap.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from app.errors import SlideNotFoundError
from app.schemas.slides import SlideStatus, SlideSummary
from wsi_ai.slide_identity import compute_slide_id, public_display_name

logger = logging.getLogger(__name__)

# Primary acceptance target is Aperio .svs. .tif/.tiff are also accepted because
# OpenSlide opens generic pyramidal TIFFs — this enables synthetic test fixtures
# and non-Aperio slides without a separate code path.
SUPPORTED_EXTENSIONS = frozenset({".svs", ".tif", ".tiff"})


@dataclass(frozen=True, slots=True)
class SlideRecord:
    slide_id: str
    display_name: str
    abs_path: Path
    file_size_bytes: int


@dataclass(frozen=True, slots=True)
class FileVersion:
    """Identity of a file's current content for cache invalidation."""

    size: int
    mtime_ns: int
    inode: int

    def __str__(self) -> str:
        return f"{self.size}:{self.mtime_ns}:{self.inode}"


class SlideRegistry:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir: Path = data_dir.resolve()
        self._cache: tuple[int, list[SlideRecord]] | None = None

    # --------------------------------------------------------------- discovery
    def discover(self) -> list[SlideRecord]:
        """List supported slides under the data directory (stat-only)."""
        try:
            dir_stat = self.data_dir.stat()
        except OSError:
            self._cache = None
            return []

        if self._cache is not None and self._cache[0] == dir_stat.st_mtime_ns:
            return self._cache[1]

        records: list[SlideRecord] = []
        if not self.data_dir.is_dir():
            self._cache = (dir_stat.st_mtime_ns, records)
            return records

        for root, _dirs, files in os.walk(self.data_dir, followlinks=False):
            for name in files:
                ext = Path(name).suffix.lower()
                if ext not in SUPPORTED_EXTENSIONS:
                    continue
                path = Path(root) / name
                try:
                    records.append(self._make_record(path))
                except _SkipFile:
                    continue
                except OSError as exc:
                    logger.warning("Cannot stat a slide file (%s)", type(exc).__name__)
                    continue

        records.sort(key=lambda r: r.display_name.lower())
        self._cache = (dir_stat.st_mtime_ns, records)
        return records

    def list_summaries(self) -> list[SlideSummary]:
        return [self._summary(r) for r in self.discover()]

    def resolve(self, slide_id: str) -> SlideRecord:
        """Map an opaque slide_id to its record, verifying the file still exists
        and still lives inside the data directory."""
        for rec in self.discover():
            if rec.slide_id == slide_id:
                if not rec.abs_path.exists():
                    raise SlideNotFoundError(f"Slide '{slide_id}' no longer exists on disk.")
                if not self._is_within_data_dir(rec.abs_path):
                    # Symlink retargeted outside the data dir after discovery.
                    raise SlideNotFoundError(f"Slide '{slide_id}' is not accessible.")
                return rec
        raise SlideNotFoundError(f"Unknown slide id '{slide_id}'.")

    def file_version(self, path: Path) -> FileVersion:
        st = path.stat()
        return FileVersion(st.st_size, st.st_mtime_ns, st.st_ino)

    # --------------------------------------------------------------- internals
    def _make_record(self, path: Path) -> SlideRecord:
        # Reject symlinks that escape the data directory (resolve follows links).
        if not self._is_within_data_dir(path):
            raise _SkipFile
        st = path.stat()  # follows symlink; raises OSError upstream if broken
        rel = path.resolve().relative_to(self.data_dir)
        slide_id = self._compute_slide_id(rel)
        return SlideRecord(
            slide_id=slide_id,
            display_name=public_display_name(rel, slide_id),
            abs_path=path.resolve(),
            file_size_bytes=st.st_size,
        )

    def _compute_slide_id(self, rel_path: Path) -> str:
        return compute_slide_id(rel_path)

    def _is_within_data_dir(self, path: Path) -> bool:
        try:
            resolved = path.resolve()
            resolved.relative_to(self.data_dir)
            return True
        except ValueError:
            return False

    def _summary(self, rec: SlideRecord) -> SlideSummary:
        status = SlideStatus.READY if rec.abs_path.exists() else SlideStatus.MISSING
        return SlideSummary(
            slide_id=rec.slide_id,
            display_name=rec.display_name,
            file_size_bytes=rec.file_size_bytes,
            status=status,
        )


class _SkipFile(Exception):
    """Internal control-flow signal for files that must be skipped."""
